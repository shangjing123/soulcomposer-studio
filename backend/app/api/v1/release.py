from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request

from app.schemas.blueprint import ExportResult, PersonaBlueprint
from app.schemas.requests import ExportRequest
from app.services.jobs import owned_media, media_url
from app.services.lyric_editor import project_timeline, timing_review_is_current, guide_view
from app.services.recording_state import current_human
from app.services.release_bundler import BundleFiles, build_bundle, render_release_text, ReleaseValidationError
from .studio import project_for

router = APIRouter(prefix="/release", tags=["release"])


@router.post("/export-bundle", response_model=ExportResult)
def export_bundle(body: ExportRequest, request: Request):
    p = project_for(request, body.project_id)
    if p.get("active_task"): raise HTTPException(409, "请等待当前生成任务结束后再导出")
    assets = p.get("full_assets")
    if not assets: raise HTTPException(409, "请先扩展完整歌曲")
    revision = p.get("editor_revision",0)
    if body.expected_revision is not None and body.expected_revision!=revision:
        raise HTTPException(409,"作品已更新，请重新载入后导出")
    human = current_human(p) if body.use_human_vocal_master else None
    if human and (body.expected_revision is None or body.selected_cover_url!=(p.get('selected_cover_url') or assets['cover_candidates'][0])):
        raise HTTPException(409,"录唱发行需要当前作品版本号和已选封面，请重新载入")
    if body.selected_cover_url not in assets["cover_candidates"]:
        raise HTTPException(400, "请选择当前项目生成的专辑封面")
    settings = request.app.state.settings
    snapshot = {k:p.get(k) for k in ('blueprint','lyric_timings','lyric_timing_source','lyric_timing_confirmed','lyric_timing_reviewed_master_url','selected_cover_url',
                                      'guide_timing','human_recording','human_master_url','human_instrumental_url','recording_backing')}
    timing = p if human else guide_view(p)
    target = settings.media_dir/body.project_id/('release_'+uuid4().hex+'.zip')
    url = media_url(target, settings)
    try:
        master = owned_media(human['master_url'] if human else assets["full_mix_url"], body.project_id, settings)
        instrumental = owned_media(human['instrumental_url'] if human else assets["instrumental_url"], body.project_id, settings)
        cover = owned_media(body.selected_cover_url, body.project_id, settings)
        with TemporaryDirectory(dir=settings.data_dir, prefix='release_') as tmp:
            directory=Path(tmp)
            lyrics, guide, notes = render_release_text(directory, body, PersonaBlueprint.model_validate(p["blueprint"]),
                assets["duration_sec"], p["mock_mode"], timeline=project_timeline(timing), human=human, music_engine=p.get("music_engine"),
                timing_source=timing.get('lyric_timing_source','estimated'), confirmed=timing_review_is_current(timing, human['master_url'] if human else assets['full_mix_url']))
            archive = build_bundle(BundleFiles(master, instrumental, lyrics, cover, guide, notes), body.final_song_title, directory/"release.zip")
            if not request.app.state.store.publish_bundle(body.project_id, assets, url, expected_revision=revision,
                                                          snapshot=snapshot, publish=lambda: archive.rename(target)):
                raise HTTPException(409, "打包期间歌曲版本已更新，请在当前版本重新导出")
    except (ValueError, ReleaseValidationError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return ExportResult(bundle_download_url=url, file_size_mb=round(target.stat().st_size / 1024**2, 2), checklist_verified=True)
