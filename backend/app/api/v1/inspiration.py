import json
import hashlib
from uuid import uuid4
import soundfile as sf
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import ValidationError
from app.schemas.blueprint import PersonaBlueprint, ReferenceOptions
from app.schemas.requests import HummingMetadata, InspirationInput, ReferenceQuery, MelodyPlayback
from app.services.music_direction import reference_options
from app.services.providers import get_providers
from app.services.humming_analysis import analyze_humming
from app.services.vocal_match import apply_vocal_match

router = APIRouter(prefix="/inspiration", tags=["inspiration"])


@router.post("/decode-audio", response_class=Response)
def decode_audio(request: Request, audio: UploadFile = File(...)):
    from app.services.mobile_audio import decode_mobile_audio
    limit = request.app.state.settings.max_upload_bytes
    raw = audio.file.read(limit + 1)
    if len(raw) > limit:
        raise HTTPException(413, "录音超过 20MB，请先裁剪。")
    try:
        wav = decode_mobile_audio(raw)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return Response(wav, media_type="audio/wav", headers={"Cache-Control":"no-store"})


def read_humming(upload: UploadFile, request: Request):
    raw = upload.file.read(request.app.state.settings.max_upload_bytes + 1)
    if len(raw) > request.app.state.settings.max_upload_bytes:
        raise HTTPException(413, "哼唱文件不能超过 20MB")
    try:
        return analyze_humming(raw)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/analyze-humming", response_model=HummingMetadata)
def analyze(request: Request, humming_audio: UploadFile = File(...)):
    metadata, _, _ = read_humming(humming_audio, request)
    return metadata


@router.post("/play-melody", response_class=Response, responses={200:{"content":{"audio/wav":{}}}})
def play_melody(score: MelodyPlayback):
    from app.services.melody_playback import melody_wav
    try:
        audio = melody_wav(score)
    except (OSError, RuntimeError, ValueError, IndexError) as exc:
        raise HTTPException(503, "乐器采样暂不可用，请重试或切换乐器。") from exc
    return Response(audio, media_type="audio/wav", headers={"Cache-Control":"no-store"})


@router.post("/reference-options", response_model=ReferenceOptions)
def references(source: ReferenceQuery, request: Request, focus: str = Query("", max_length=80)):
    try:
        return reference_options(source, index_path=request.app.state.settings.melody_index_path, focus=focus)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/synthesize", response_model=PersonaBlueprint)
def synthesize(request: Request, expression_artist: str = Form(""), timbre_artist: str = Form(""),
               genre: str = Form(""), reference_title: str = Form(""), moods: str = Form("[]"), text_fragments: str = Form(""),
               band: str | None = Form(None, max_length=1500),
               humming_audio: UploadFile | None = File(None), request_id: str | None = Form(None, pattern=r"^[a-f0-9]{32}$")):
    settings = request.app.state.settings
    providers = get_providers(settings)
    pid = "proj_" + (request_id or uuid4().hex)
    metadata = None
    try:
        if humming_audio:
            metadata, samples, sample_rate = read_humming(humming_audio, request)
            metadata.audio_url = f"/media/{pid}/humming.wav"
        source = InspirationInput(expression_artist=expression_artist, timbre_artist=timbre_artist,
                                  genre=genre, moods=json.loads(moods), text_fragments=text_fragments,
                                  humming_metadata=metadata, reference_title=reference_title,
                                  band=json.loads(band) if band is not None else None)
        # Always recompute from the actual upload, never accept a client's comparison result.
        check = reference_options(source, index_path=settings.melody_index_path)
        if check.comparison == "possible_match":
            raise HTTPException(409, check.reason)
        if check.comparison == "unavailable":
            raise HTTPException(503, "旋律比对库暂不可用，请检查配置后重试。")
        if source.reference_title and source.reference_title not in {o.title for o in check.options}:
            raise HTTPException(400, '参考作品与歌手不符，请重新选择。')
    except (ValueError, RuntimeError, ValidationError, TypeError) as exc:
        raise HTTPException(400, f"灵感输入无效：{str(exc)[:400]}") from exc
    fingerprint = hashlib.sha256(source.model_dump_json().encode() + (samples.tobytes() if metadata else b"")).hexdigest()
    store = request.app.state.store
    claim = store.claim_synthesis(pid, fingerprint)
    if isinstance(claim, dict):
        get_providers(settings, claim)
        return PersonaBlueprint.model_validate(claim["blueprint"])
    try:
        bp = providers.llm.synthesize(source, pid)
        apply_vocal_match(bp, source)
        if metadata is not None:
            directory = settings.media_dir / pid
            directory.mkdir(parents=True, exist_ok=True)
            sf.write(directory / "humming.wav", samples, sample_rate, subtype="PCM_24")
        store.finish_synthesis(pid, claim, dict(project_id=pid, inspiration=source.model_dump(), blueprint=bp.model_dump(),
            hook_versions=[], full_assets=None, human_master_url=None, active_task=None, mock_mode=settings.mock_mode,
            music_engine=settings.music_engine, input_fingerprint=fingerprint))
        return bp
    except Exception:
        store.abandon_synthesis(pid, claim)
        raise
