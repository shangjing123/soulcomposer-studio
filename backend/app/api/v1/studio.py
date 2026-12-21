from fastapi import APIRouter, HTTPException, Request
from app.schemas.blueprint import TaskReceipt
from app.schemas.requests import HookRequest, ExpandRequest
from app.services.providers import get_providers

router = APIRouter(prefix="/studio", tags=["studio"])


def project_for(request: Request, pid: str):
    try: return request.app.state.store.get_project(pid)
    except KeyError: raise HTTPException(404, "未找到项目")


@router.post("/generate-hook-demos", response_model=TaskReceipt, status_code=202)
def hooks(body: HookRequest, request: Request):
    p = project_for(request, body.project_id)
    get_providers(request.app.state.settings, p)
    bp = p["blueprint"]
    if body.music_generation_prompt is not None and body.music_generation_prompt != bp["music_generation_prompt"]:
        raise HTTPException(400, "请使用该项目经声学转译的生成提示词")
    expected_lyrics = [line["text"] for sec in bp["lyrics_structured"] if sec["section_type"] == "Chorus" for line in sec["lines"]]
    if body.chorus_lyrics is not None and body.chorus_lyrics != expected_lyrics[:len(body.chorus_lyrics)]:
        raise HTTPException(400, "请使用该项目蓝图中的副歌歌词")
    if body.humming_audio_url and body.humming_audio_url != (p["inspiration"].get("humming_metadata") or {}).get("audio_url"):
        raise HTTPException(400, "哼唱文件不属于当前项目")
    return TaskReceipt(task_id=request.app.state.runtime.start(body.project_id, "hooks", body.model_dump()))


@router.post("/expand-full-song", response_model=TaskReceipt, status_code=202)
def expand(body: ExpandRequest, request: Request):
    p = project_for(request, body.project_id)
    get_providers(request.app.state.settings, p)
    if body.selected_version_id not in {v["version_id"] for v in p["hook_versions"]}:
        raise HTTPException(409, "请先生成并选择一个 30 秒副歌版本")
    bp = p["blueprint"]
    if body.album_visual_prompt is not None and body.album_visual_prompt != bp["album_visual_prompt"]:
        raise HTTPException(400, "请使用当前项目的无文字封面提示词")
    if body.lyrics_structured is not None and [s.model_dump() for s in body.lyrics_structured] != bp["lyrics_structured"]:
        raise HTTPException(409, "歌词与当前蓝图不同，请重新载入作品")
    return TaskReceipt(task_id=request.app.state.runtime.start(body.project_id, "expand", body.model_dump()))
