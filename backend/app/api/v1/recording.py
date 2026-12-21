import hashlib
import json
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from app.schemas.blueprint import TaskReceipt
from app.schemas.project import ProjectDetail
from app.schemas.recording import LyricTimingRequest, MixVocalConflict, PrepareRecordingRequest, SuggestTimingRequest, SuggestedTiming
from app.services.providers import get_providers
from app.schemas.requests import CalibrationSource, MixVocalOptions, RecordMode, ReverbPreset
from app.services.lyric_editor import project_detail
from app.services.project_store import ProjectBusy, capture_path
from app.services.recording_jobs import validate_bed, validate_wav
from app.services.recording_state import check_context, current_backing, windows

router = APIRouter(prefix='/studio',tags=['recording'])
MAX_UPLOAD = 64*1024*1024


class RecordingBodyLimit:
    """Bound the entire multipart stream before FastAPI spools oversized file parts."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type']!='http' or scope['path'].rstrip('/')!='/api/v1/studio/mix-vocal':
            return await self.app(scope, receive, send)
        from starlette.responses import JSONResponse
        limit = MAX_UPLOAD+64*1024  # multipart headers and scalar options
        headers=dict(scope['headers'])
        length=headers.get(b'content-length',b'')
        if length.isdigit() and int(length)>limit:
            return await JSONResponse({'detail':'录音文件不能超过 64 MiB'},413)(scope,receive,send)
        seen=0
        async def bounded():
            nonlocal seen
            message=await receive()
            seen+=len(message.get('body',b''))
            if seen>limit:
                raise HTTPException(413,'录音文件不能超过 64 MiB')
            return message
        return await self.app(scope,bounded,send)


def reserve(request, pid, kind, payload, identity=None):
    settings=request.app.state.settings
    def enrich(project,p):
        assets=project.get('full_assets')
        if not assets: raise ProjectBusy('请先生成完整歌曲伴奏')
        p['source_instrumental_url']=assets['instrumental_url']
        p['recording_backing']=current_backing(project)
        if kind=='prepare_recording':
            p['version_id']=assets['version_id']
        else:
            p['window']=windows(project)[p['record_mode']]
        check_context(project,p,kind)
        try:
            validate_bed(assets['instrumental_url'],pid,settings,assets['duration_sec'])
            if kind=='mix_vocal':
                validate_bed(p['recording_backing']['instrumental_url'],pid,settings,assets['duration_sec'])
                validate_wav(capture_path(settings,p['input_token']),p['window']['duration_sec'],p['latency_offset_ms'])
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc
    try:
        return request.app.state.store.reserve_task(pid,kind,payload,identity=identity,enrich=enrich)
    except KeyError:
        raise HTTPException(404,'未找到项目')


@router.post('/prepare-recording',status_code=202,response_model=TaskReceipt)
def prepare(body: PrepareRecordingRequest, request: Request):
    tid,_=reserve(request,body.project_id,'prepare_recording',body.model_dump())
    return TaskReceipt(task_id=request.app.state.runtime.dispatch(tid))


@router.post('/mix-vocal',status_code=202,response_model=TaskReceipt,responses={409:{'model':MixVocalConflict}})
def mix(request: Request, project_id: str=Form(...,pattern=r'^proj_[0-9a-f]{32}$'),
        version_id: Literal['ver_a','ver_b']=Form(...), expected_revision: int=Form(...,ge=0),
        request_id: UUID=Form(...), raw_vocal_audio: UploadFile=File(...),
        record_mode: RecordMode=Form('full_song'), latency_offset_ms: int=Form(0,ge=-5000,le=5000),
        is_bluetooth_warning_bypassed: bool=Form(False), pitch_correction_strength: float=Form(.35,ge=0,le=.8),
        reverb_preset: ReverbPreset=Form('intimate_room'), pitch_semitones: int=Form(0,ge=-6,le=6),
        calibration_source: CalibrationSource=Form('uncalibrated'), calibration_offset_ms: int=Form(0,ge=-5000,le=5000)):
    options=MixVocalOptions(record_mode=record_mode,latency_offset_ms=latency_offset_ms,
        is_bluetooth_warning_bypassed=is_bluetooth_warning_bypassed,pitch_correction_strength=pitch_correction_strength,
        reverb_preset=reverb_preset,pitch_semitones=pitch_semitones,calibration_source=calibration_source,
        calibration_offset_ms=calibration_offset_ms)
    if raw_vocal_audio.size and raw_vocal_audio.size>MAX_UPLOAD: raise HTTPException(413,'录音文件不能超过 64 MiB')
    token=uuid4().hex
    path=capture_path(request.app.state.settings,token)
    path.parent.mkdir(exist_ok=True)
    keep=False
    try:
        digest=hashlib.sha256()
        size=0
        with path.open('xb') as output:
            while chunk:=raw_vocal_audio.file.read(1024*1024):
                size+=len(chunk)
                if size>MAX_UPLOAD: raise HTTPException(413,'录音文件不能超过 64 MiB')
                digest.update(chunk)
                output.write(chunk)
        payload=dict(project_id=project_id,version_id=version_id,expected_revision=expected_revision,
                     audio_sha256=digest.hexdigest(),**options.model_dump())
        fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
        tid,new=reserve(request,project_id,'mix_vocal',{**payload,'input_token':token},(str(request_id),fingerprint))
        if new:
            request.app.state.runtime.dispatch(tid)
            keep=True
        return TaskReceipt(task_id=tid)
    finally:
        if not keep: path.unlink(missing_ok=True)


@router.post('/suggest-timing',response_model=SuggestedTiming)
def suggest_timing(body: SuggestTimingRequest, request: Request):
    from app.services.jobs import owned_media
    from .studio import project_for
    settings=request.app.state.settings
    def read_current():
        project=project_for(request, body.project_id)
        if (not project.get('full_assets') or (body.track=='human' and not project.get('human_recording')) or project.get('active_task')
                or project.get('editor_revision',0)!=body.expected_revision):
            raise ProjectBusy('作品或校时音轨已变化，请重新载入')
        return project
    project=read_current()
    provider=get_providers(settings,project).timing
    if provider is None:
        raise HTTPException(409,'演示模式使用本地时间轴，请手动校时')
    assets=project['full_assets']
    url=project['human_recording']['processed_vocal_url'] if body.track=='human' else assets['guide_vocal_url']
    lines=[line for sec in project['blueprint']['lyrics_structured'] for line in sec['lines']]
    try:
        path=owned_media(url,body.project_id,settings)
        timings=provider.suggest(path,lines,assets['duration_sec'])
    except (ValueError,OSError,RuntimeError) as exc:
        from app.services.providers import ProviderUnavailable
        if isinstance(exc, ProviderUnavailable):
            raise
        raise HTTPException(422,'无法读取待校时音轨') from None
    read_current()
    return SuggestedTiming(timings=timings)


@router.post('/lyric-timing',response_model=ProjectDetail)
def lyric_timing(body: LyricTimingRequest, request: Request):
    def change(project):
        assets=project.get('full_assets')
        if not assets: raise ProjectBusy('请先生成完整歌曲')
        lines=[line['line_id'] for sec in project['blueprint']['lyrics_structured'] for line in sec['lines']]
        ids=[t.line_id for t in body.timings]
        if not ids or len(ids)!=len(set(ids)) or ids!=lines:
            raise HTTPException(422,'请按当前顺序为每句歌词提交唯一时间戳')
        prev=-1
        for t in body.timings:
            if t.start_sec>=assets['duration_sec']:
                raise HTTPException(422,'歌词起点必须位于歌曲时长内')
            ms=round(t.start_sec*1000)
            if ms>=assets['duration_sec']*1000 or ms<=prev:
                raise HTTPException(422,'毫秒时间戳必须严格递增且位于歌曲时长内')
            prev=ms
        has_human = bool(project.get('human_recording'))
        track = body.track or ('human' if has_human else 'guide')
        if track=='human' and not has_human:
            raise ProjectBusy('所选真人母带已变化，请重新载入')
        review_target = project['human_master_url'] if track=='human' else assets['full_mix_url']
        timing = dict(lyric_timing_reviewed_master_url=review_target if body.confirmed else None,
                       lyric_timings=[dict(line_id=t.line_id,start_sec=round(t.start_sec*1000)/1000) for t in body.timings],
                       lyric_timing_confirmed=body.confirmed,lyric_timing_source='manual')
        if track=='guide':
            project['guide_timing'] = timing if has_human else None
        if track=='human' or not has_human:
            project.update(timing)
    try:
        return project_detail(request.app.state.store.edit_project(body.project_id,body.expected_revision,change))
    except KeyError:
        raise HTTPException(404,'未找到项目')
