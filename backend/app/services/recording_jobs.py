"""Execute local DSP in a private directory and publish under the task's live lease."""
from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import rmtree

import soundfile as sf

from app.schemas.recording import Recording
from . import vocal_dsp
from .project_store import capture_path
from .jobs import media_url, owned_media
from .lyric_editor import timing_review_is_current
from .recording_state import CLEAR_TAKES, UNCONFIRMED_TIMING, backing_for, check_context, current_backing
from .share_card import write_share_card


def validate_wav(path, duration, latency_offset_ms):
    try:
        info = sf.info(path)
    except (OSError, RuntimeError) as exc:
        raise ValueError('无法读取录音，请上传有效的 WAV 文件') from exc
    if (info.format not in ('WAV','WAVEX') or not 8000<=info.samplerate<=192000 or info.channels not in (1,2)
        or info.frames*info.channels>vocal_dsp.MAX_DECODED_SAMPLES
        or not 0 < info.duration <= min(duration+6,vocal_dsp.MAX_CAPTURE_SEC)):
        raise ValueError('录音需要有效 WAV、1–2 声道及与所选片段一致的时长（最多 6 秒延迟和停录余量）')
    rate = vocal_dsp.SR
    vocal_dsp.validate_capture_coverage(info.frames, info.samplerate, round(duration * rate),
                                        round(latency_offset_ms * rate / 1000))


def validate_bed(url, pid, settings, duration):
    path = owned_media(url,pid,settings)
    try:
        info = sf.info(path)
    except (OSError, RuntimeError) as exc:
        raise ValueError('无法读取作品伴奏') from exc
    if ((info.format,info.samplerate,info.channels)!=('WAV',44100,2)
            or info.frames!=round(duration*44100) or not 1<=duration<=210):
        raise ValueError('作品伴奏格式或时长不匹配')
    return path


def process_recording(settings, store, project, task):
    pid,tid,p = task['project_id'],task['task_id'],task['payload']
    target = settings.media_dir/pid/tid
    raw = capture_path(settings,p['input_token']) if task['kind']=='mix_vocal' else None
    moved = False
    try:
        check_context(project,p,task['kind'])
        duration = project['full_assets']['duration_sec']
        native = validate_bed(p['source_instrumental_url'],pid,settings,duration)
        with TemporaryDirectory(dir=settings.data_dir,prefix='dsp_') as tmp:
            stage=Path(tmp)/'outputs'
            stage.mkdir()
            def url(name):
                return media_url(target/name,settings)
            def publish():
                nonlocal moved
                stage.rename(target)
                moved=True
            changes=dict(editor_revision=p['expected_revision']+1,bundle_download_url=None)
            if task['kind']=='prepare_recording':
                semitones=p['pitch_semitones']
                previous=current_backing(project)
                if semitones==0:
                    backing=backing_for(project)
                elif previous==backing_for(project,semitones,previous['instrumental_url']):
                    validate_bed(previous['instrumental_url'],pid,settings,duration)
                    backing=previous
                else:
                    name='recording_backing.wav'
                    vocal_dsp.prepare_recording_backing(native,stage/name,semitones)
                    backing=backing_for(project,semitones,url(name))
                if previous!=backing:
                    changes.update(CLEAR_TAKES)
                    if not timing_review_is_current(project, project['full_assets']['full_mix_url']):
                        changes.update(UNCONFIRMED_TIMING)
                result={'recording_backing':backing}
                changes.update(result)
            else:
                backing=p['recording_backing']
                bed=validate_bed(backing['instrumental_url'],pid,settings,duration)
                mode=p['record_mode']
                window=p['window']
                validate_wav(raw,window['duration_sec'],p['latency_offset_ms'])
                kwargs={k:p[k] for k in ('latency_offset_ms','pitch_correction_strength','reverb_preset')}
                out=vocal_dsp.mix_vocal_take(raw,bed,stage,key=backing['key'],mode=mode,**window,**kwargs)
                master,inst,stem=[Path(out[k]) for k in ('master_path','instrumental_path','processed_vocal_path')]
                for path in (master,inst,stem):
                    if path.resolve().parent!=stage.resolve() or not path.is_file(): raise ValueError('混音输出文件无效')
                record=Recording(**{**backing,'backing_url':backing['instrumental_url'],'instrumental_url':url(inst.name)},
                    master_url=url(master.name),processed_vocal_url=url(stem.name),record_mode=mode,
                    metrics=out['metrics'],processing=out['processing'],**window,**kwargs,
                    **{k:p[k] for k in ('calibration_source','calibration_offset_ms','is_bluetooth_warning_bypassed')}).model_dump()
                result=dict(master_wav_url=record['master_url'],processed_vocal_url=record['processed_vocal_url'])
                if mode=='full_song':
                    if not project.get('human_recording') and project.get('guide_timing') is None:
                        changes['guide_timing'] = {k:project[k] for k in (
                            'lyric_timings','lyric_timing_source','lyric_timing_confirmed','lyric_timing_reviewed_master_url'
                        ) if k in project}
                    changes.update(UNCONFIRMED_TIMING, human_master_url=record['master_url'],human_instrumental_url=record['instrumental_url'],human_recording=record)
                    result['human_recording']=record
                else:
                    cover_url=project.get('selected_cover_url') or project['full_assets']['cover_candidates'][0]
                    if cover_url not in project['full_assets']['cover_candidates']: raise ValueError('封面不属于当前专辑')
                    cover=owned_media(cover_url,pid,settings)
                    write_share_card(stage/'share.html',master,cover,project,window)
                    share=url('share.html')
                    result.update(chorus_recording=record,share_card_url=share,share_card_payload=dict(
                        share_card_url=share,cover_url=cover_url,master_wav_url=record['master_url'],snapshot_revision=p['expected_revision']))
                    changes.update(chorus_recording=record,share_card_url=share)
            store.finish_task(tid,status='COMPLETED',result=result,changes=changes,publish=publish if any(stage.iterdir()) else None)
    except BaseException:
        if moved: rmtree(target,ignore_errors=True)
        raise
    finally:
        if raw: raw.unlink(missing_ok=True)
