from contextlib import asynccontextmanager
from math import isfinite
import mimetypes
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.config import Settings
from app.schemas.blueprint import DemoPreview
from app.schemas.recording import MixVocalConflict
from app.api.v1 import inspiration, studio, release, tasks, editor, recording
from app.services.project_store import ProjectStore, ProjectBusy, UnreservedSupersededRevision
from app.services.jobs import TaskRuntime
from app.services.providers import ProviderUnavailable


def create_app(settings: Settings | None = None, *, arranger=None) -> FastAPI:
    settings = settings or Settings()
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    store = ProjectStore(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.task_backend == "local": store.recover_local_tasks()
        app.state.runtime = TaskRuntime(settings, store)
        yield
        app.state.runtime.close()
        if arranger is not None:
            if hasattr(app.state, "research"):
                app.state.research.pool.shutdown(wait=True)
                app.state.lyrics.pool.shutdown(wait=True)
            arranger.pool.shutdown(wait=True)
            if hasattr(app.state,"finish"):
                app.state.finish.temp.cleanup()

    app = FastAPI(title="声律工坊 SoulComposer Studio", version="0.5.0", lifespan=lifespan,
                  description="本地演示或 Gemini 创作、录唱混音与发行包。")
    app.state.settings, app.state.store = settings, store
    if settings.melody_review_only:
        # Rehearsal has no access to the project store. Arrangement requires explicit injection.
        allowed = {"/api/v1/health", *(f"/api/v1/inspiration/{path}" for path in
                    ("decode-audio", "analyze-humming", "reference-options", "play-melody"))}

        if settings.songwriting_enabled:
            from app.api.v1.songwriting import router as songwriting_router
            app.include_router(songwriting_router,prefix="/api/v1")
            allowed.update(f"/api/v1/inspiration/{path}" for path in
                           ("writer-status","write-song","play-song","check-line"))

        if settings.songwriting_enabled and arranger is not None:
            from app.api.v1.phone_arrangement import router as arrangement_router
            from app.api.v1.vocal_studio import router as vocal_router
            from app.services.vocal_studio import VocalStudio
            from app.services.local_finish import LocalFinish
            from app.services.reference_research import ResearchLibrary
            from app.services.lyric_jobs import LyricJobs
            from app.services.claude_lyrics import ClaudeLyricist
            app.state.lyrics = LyricJobs(settings, ClaudeLyricist(arranger.credential))
            app.state.research = ResearchLibrary(arranger.root.parent/'research', arranger.writer)
            app.state.songs = VocalStudio(arranger)
            app.state.finish = LocalFinish(app.state.songs)
            app.include_router(vocal_router)
            allowed.update(("/api/v1/inspiration/vocal-research","/api/v1/inspiration/vocal-lyrics","/api/v1/inspiration/vocal-song"))
            allowed.update("/api/v1/inspiration/vocal-"+s for s in ("library","line","master","account","draft"))
            app.state.arranger = arranger
            app.include_router(arrangement_router)
            allowed.update(("/api/v1/inspiration/arrangement","/api/v1/inspiration/arrangement/change"))

        @app.middleware("http")
        async def analysis_only(request: Request, call_next):
            if request.url.path not in allowed:
                return JSONResponse(status_code=403, content={"detail":"当前仅开放旋律分析。"})
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            return response
    if not settings.mock_mode:
        @app.middleware("http")
        async def check_origin(request: Request, call_next):
            origin = request.headers.get("origin")
            if request.method == "POST" and origin and origin not in settings.cors_origins:
                return JSONResponse(status_code=403, content={"detail": "请从已配置的工作台地址发起创作"})
            return await call_next(request)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST"], allow_headers=["Content-Type", "Range"])
    app.add_middleware(recording.RecordingBodyLimit)
    # The preview encoder wraps AAC in ISO BMFF. macOS can otherwise
    # describe .m4a as the LATM streaming format instead of an MP4 file.
    mimetypes.add_type("audio/mp4", ".m4a")
    app.mount("/media", StaticFiles(directory=settings.media_dir), name="media")
    for router in [inspiration.router, studio.router, release.router, tasks.router, editor.router, recording.router]:
        app.include_router(router, prefix="/api/v1")

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        # Pydantic includes the rejected input in its errors. JSON numeric
        # overflow can yield infinity, which JSONResponse cannot serialize.
        errors = jsonable_encoder(exc.errors(), custom_encoder={
            float: lambda value: value if isfinite(value) else str(value),
        })
        return JSONResponse(status_code=422, content={"detail": errors})

    @app.exception_handler(ProviderUnavailable)
    async def provider_error(request: Request, exc: ProviderUnavailable):
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.exception_handler(ProjectBusy)
    async def project_busy(request: Request, exc: ProjectBusy):
        if isinstance(exc, UnreservedSupersededRevision):
            error = MixVocalConflict(detail=str(exc), code='unreserved_superseded_revision')
            return JSONResponse(status_code=409, content=error.model_dump())
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.get("/api/v1/health")
    def health():
        enabled = not settings.melody_review_only and not settings.mock_mode and settings.gemini_configured
        return {"status": "ok", "phase": 5, "mock_mode": settings.mock_mode, "task_backend": settings.task_backend,
                "creation_mode": "acestep" if settings.music_engine == "acestep" else
                                 "mock" if settings.mock_mode else "gemini" if enabled else "missing_key",
                "capabilities": {"band_settings": True, "performance_settings": True, "mock_media": settings.mock_mode,
                                 "cloud_arrangement": enabled, "human_vocal_mix": not settings.melody_review_only,
                                 "melody_review_only":settings.melody_review_only, "real_providers": enabled,
                                 "songwriting":settings.melody_review_only and settings.songwriting_enabled}}

    @app.get("/api/v1/demo", response_model=DemoPreview)
    def demo():
        project = store.latest_demo()
        if not project: return DemoPreview(available=False)
        selected = next((v for v in project["hook_versions"] if v["version_id"] == project["full_assets"]["version_id"]), None)
        if selected is None: return DemoPreview(available=False)
        return DemoPreview(available=True, audio_url=selected["hook_audio_url"],
            cover_url=project["full_assets"]["cover_candidates"][0], bundle_url=project.get("bundle_download_url"))

    return app


app = create_app()
