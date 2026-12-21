"""The rehearsal server exposes only the ledger-free songwriting endpoints."""
import secrets
from threading import BoundedSemaphore

from fastapi import APIRouter, HTTPException, Request, Response

from app.services.songwriting import (
    ChangeRequest, CheckedText, ListenRequest, SongRequest, SongSketch,
    check_line, listen_plan, write_song,
)
from app.services.songwriting_score import render_plan


router = APIRouter(prefix="/inspiration",tags=["songwriting"])
_writer_lock = BoundedSemaphore(1)


def _session(request):
    state=request.app.state
    ticket=getattr(state,"writer_pass","")
    supplied=request.headers.get("x-studio-pass","")
    if ticket and supplied.isascii() and secrets.compare_digest(supplied,ticket):
        return getattr(state,"songwriter",None)
    return None


@router.get("/writer-status")
def writer_status(request: Request):
    return {"gemini": _session(request) is not None}


@router.post("/write-song",response_model=SongSketch)
def compose_song(body: SongRequest, request: Request):
    if body.engine=="local":
        return write_song(body,request.app.state.settings)
    if body.engine in ("claude", "deepseek"):
        arranger=getattr(request.app.state,"arranger",None)
        if not arranger:
            raise HTTPException(403,"请从手机编曲链接打开。")
        arranger.authorize(request)
        client=request.app.state.lyrics.writer
    else:
        client=_session(request)
    if client is None:
        raise HTTPException(403,"本页没有连接 Gemini，请使用最新的私人验收链接。")
    if not _writer_lock.acquire(blocking=False):
        raise HTTPException(429,"上一首还在写，请等它完成。")
    try:
        return write_song(body,request.app.state.settings,client)
    finally:
        _writer_lock.release()


@router.post("/check-line",response_model=CheckedText)
def check(body: ChangeRequest):
    return check_line(body)


@router.post("/play-song",response_class=Response,responses={200:{"content":{"audio/wav":{}}}})
def perform(body: ListenRequest, request: Request):
    plan=listen_plan(body,request.app.state.settings)
    try:
        wav=render_plan(plan,body.instrument)
    except (OSError,RuntimeError,ValueError,IndexError) as exc:
        raise HTTPException(503,"手稿试听暂时不可用，请重试。") from exc
    return Response(wav,media_type="audio/wav",headers={"Cache-Control":"no-store"})
