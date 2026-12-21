from fastapi import APIRouter, HTTPException, Request
from app.schemas.editor import LyricRequest, ReplaceLyricRequest, LyricAlternativesResponse, SelectCoverRequest, RedrawCoverRequest
from app.schemas.blueprint import TaskReceipt
from app.schemas.project import ProjectDetail
from app.services.lyric_editor import tone_profile, validate_replacement, alternatives_for, project_detail
from app.services.providers import get_providers
from app.services.jobs import owned_media
from PIL import Image

router = APIRouter(prefix='/studio', tags=['editor'])


@router.post('/redraw-cover', response_model=TaskReceipt, status_code=202)
def redraw(body: RedrawCoverRequest, request: Request):
    try: project = request.app.state.store.get_project(body.project_id)
    except KeyError: raise HTTPException(404, '未找到项目')
    if not project.get('full_assets'): raise HTTPException(409, '请先展开完整歌曲')
    get_providers(request.app.state.settings, project)
    return TaskReceipt(task_id=request.app.state.runtime.start(body.project_id, 'covers', body.model_dump()))


def find_line(project, body):
    if project.get('editor_revision',0) != body.expected_revision:
        raise HTTPException(409, '作品已更新，请重新载入后再编辑')
    if not project.get('full_assets'): raise HTTPException(409, '请先展开完整歌曲')
    for section in project['blueprint']['lyrics_structured']:
        for line in section['lines']:
            if line['line_id'] == body.line_id:
                if line['text'] != body.expected_text: raise HTTPException(409, '这句歌词已变化，请重新选择')
                return line
    raise HTTPException(404, '未找到这句歌词')


@router.post('/lyric-alternatives', response_model=LyricAlternativesResponse)
def suggest(body: LyricRequest, request: Request):
    try: project = request.app.state.store.get_project(body.project_id)
    except KeyError: raise HTTPException(404, '未找到项目')
    line = find_line(project, body)
    bp = project['blueprint']
    choices = alternatives_for(get_providers(request.app.state.settings, project).llm, line['text'], bp['anchored_imagery'], bp['rhyme_scheme_note'])
    return LyricAlternativesResponse(line_id=body.line_id, editor_revision=body.expected_revision, expected_text=line['text'],
        source_profile=tone_profile(line['text']), alternatives=choices,
        note='词典声调校验通过；仍需结合旋律听唱确认。' if choices else '暂时没有足够可靠的替选句。可保留原句，或输入自定义句子交由同一规则校验。')


@router.post('/replace-lyric', response_model=ProjectDetail)
def replace(body: ReplaceLyricRequest, request: Request):
    def change(project):
        line = find_line(project, body)
        check = validate_replacement(line['text'], body.replacement_text)
        if not check.valid: raise HTTPException(422, check.reason)
        line.update(text=body.replacement_text, ending_tone_contour=check.profile.ending_tone_contour,
            is_user_imagery=any(a in body.replacement_text for a in project['blueprint']['anchored_imagery']))
        from app.services.recording_state import CLEAR_TAKES, RESET_TIMING
        project.update(CLEAR_TAKES, **RESET_TIMING)
    try: result = request.app.state.store.edit_project(body.project_id, body.expected_revision, change)
    except KeyError: raise HTTPException(404, '未找到项目')
    return project_detail(result)


@router.post('/select-cover', response_model=ProjectDetail)
def select_cover(body: SelectCoverRequest, request: Request):
    def change(project):
        if body.selected_cover_url not in (project.get('full_assets') or {}).get('cover_candidates',[]):
            raise HTTPException(422, '封面必须来自当前作品的候选图')
        try:
            path=owned_media(body.selected_cover_url, body.project_id, request.app.state.settings)
            with Image.open(path) as cover:
                if cover.size != (3000,3000) or cover.mode != 'RGB' or cover.format != 'JPEG': raise ValueError('封面格式不合格')
                cover.load()
        except (ValueError, OSError): raise HTTPException(422, '封面文件无效，请选择其他候选图')
        project['selected_cover_url'] = body.selected_cover_url
    try: result = request.app.state.store.edit_project(body.project_id, body.expected_revision, change)
    except KeyError: raise HTTPException(404, '未找到项目')
    return project_detail(result)
