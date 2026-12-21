import hashlib
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from app.config import Settings
from app.schemas.blueprint import FullTrackAssets, HookDemoVersion, PersonaBlueprint
from .project_store import ProjectStore
from .preview_audio import save_preview
from .phrase_score import compose_hook
from .providers import get_providers, ProviderUnavailable
import soundfile as sf

logger = logging.getLogger(__name__)


def media_url(path: Path, settings: Settings) -> str:
    return "/media/" + path.relative_to(settings.media_dir).as_posix()


def owned_media(url: str, project_id: str, settings: Settings) -> Path:
    prefix = f"/media/{project_id}/"
    if not url.startswith(prefix): raise ValueError("只能访问当前项目的媒体文件")
    path = (settings.media_dir / url.removeprefix("/media/")).resolve()
    if not path.is_relative_to((settings.media_dir / project_id).resolve()):
        raise ValueError("非法媒体路径")
    if not path.is_file(): raise ValueError("媒体文件不存在")
    return path


def _preview_checksum(path, settings, pid, tid, variant):
    expected = settings.media_dir.resolve() / pid / tid / f"hook_{variant}.wav"
    if (path.resolve() != expected or path.is_symlink()
            or not path.is_file()):
        raise ValueError("副歌文件路径不属于当前任务")
    info = sf.info(path)
    if (info.format, info.subtype, info.samplerate, info.channels, info.frames) != ("WAV", "PCM_24", 44100, 2, 1323000):
        raise ValueError("副歌文件不完整")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _reuse_preview(store, project, task_id, directory, fingerprint):
    pid = project["project_id"]
    previous = store.previous_hook_task(pid, task_id)
    if not previous or previous.get("preview_fingerprint") != fingerprint:
        return None
    prior = previous["task_id"]
    if not re.fullmatch(r"task_[a-f0-9]{32}", prior):
        return None
    try:
        version, = previous["result"]["hook_versions"]
        if version.get("instrumental") is not True:
            return None
        variant = version["version_id"]
        if variant not in ("ver_a", "ver_b") or version["duration_sec"] != 30:
            return None
        filename = f"hook_{variant}.wav"
        url = f"/media/{pid}/{prior}/{filename}"
        if version["hook_audio_url"] != url:
            return None
        source = owned_media(url, pid, store.settings)
        if (source != store.settings.media_dir.resolve()/pid/prior/filename
                or source.stat().st_size > 9*1024*1024):
            return None
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != previous["preview_checksum"]:
            return None
        if version.get("arrangement_source") == "ace-step":
            for role in ("melody", "backing"):
                stem = source.with_name(f"{role}_{variant}.wav")
                if not stem.is_file() or stem.is_symlink() or stem.stat().st_size > 9*1024*1024:
                    return None
                (directory/stem.name).write_bytes(stem.read_bytes())
        target = directory/filename
        with target.open("xb") as dst:
            dst.write(data)
        return variant, target
    except (OSError, ValueError, RuntimeError, IndexError, KeyError, TypeError):
        # A stale cache entry cannot prevent a fresh generation.
        return None


def _instrumental_versions(store, project, task_id, music, directory, bp):
    """Publish whichever score is ready first. Only commit a complete pair."""
    pid = project["project_id"]
    if bp.project_id != pid or project.get("active_task") != task_id:
        raise ProviderUnavailable("作品状态已更新，请刷新后重试。")
    variants = ("ver_a", "ver_b")
    engine = project.get("music_engine")
    arranger = getattr(music, "arrangement_source", "sample")
    snapshot = ["arranged-instrumental-v3", pid, engine, arranger, project["inspiration"], project["blueprint"]]
    fingerprint = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    labels = {"ver_a": "循着哼唱" if bp.direction and bp.direction.from_humming else "主旋律",
              "ver_b": "旋律变奏"}
    if engine != "acestep" and bp.direction and bp.direction.band:
        for variant, take in zip(variants, (bp.direction.band.a, bp.direction.band.b)):
            labels[variant] = "版本 " + variant[-1].upper() + (" · 轻奏" if take.playing == "intimate" else " · 现场律动")
    if arranger != "sample":
        from .locked_score import locked_score
        shared = locked_score(bp, project)
        if engine == "acestep":
            labels = {"ver_a": "原调叙事", "ver_b": "乐队铺陈"}
    else:
        shared = None
    progressive = engine in ("acestep", "lyria")
    versions = {}

    def accept(variant, path):
        checksum = _preview_checksum(path, store.settings, pid, task_id, variant)
        save_preview(path)
        score = shared or compose_hook(bp, variant)
        version = HookDemoVersion(version_id=variant, label=labels[variant], instrumental=True, lyric_cues=score.lyric_cues(),
                                  chords=score.chord_names(bp.persona_diagnosis.recommended_key),
                                  hook_audio_url=media_url(path, store.settings), duration_sec=30, arrangement_source=arranger).model_dump()
        if progressive and not versions:
            if not store.publish_hook_preview(task_id, project, version, fingerprint, checksum):
                raise ProviderUnavailable("试听任务已更新，请重新打开作品。")
        versions[variant] = version

    cached = _reuse_preview(store, project, task_id, directory, fingerprint) if progressive else None
    if cached:
        accept(*cached)
    failure = None
    # ACE and the vocal detector share unified memory on the local Mac.
    # Cloud requests stay concurrent and can be published in either order.
    with ThreadPoolExecutor(max_workers=1 if arranger == "ace-step" else 2) as pool:
        futures = {pool.submit(music.generate_hook, directory, v, bp.persona_diagnosis.recommended_bpm,
                               blueprint=bp): v for v in variants if v not in versions}
        for future in as_completed(futures):
            try:
                accept(futures[future], future.result())
            except Exception as exc:
                # Let a healthy sibling finish for a checksum-verified retry.
                failure = exc
    if failure:
        raise failure
    return [versions[v] for v in variants]


def run_job(settings: Settings, task_id: str) -> None:
    store = ProjectStore(settings)
    task = store.claim_task(task_id)
    if task is None: return
    pid = task["project_id"]
    try:
        project = store.get_project(pid)
        if task['kind'] in ('mix_vocal','prepare_recording'):
            from .recording_jobs import process_recording
            process_recording(settings,store,project,task)
            return
        bp = PersonaBlueprint.model_validate(project["blueprint"])
        providers = get_providers(settings, project)
        directory = settings.media_dir / pid / task_id
        directory.mkdir(parents=True, exist_ok=True)
        bpm = bp.persona_diagnosis.recommended_bpm
        if task["kind"] == "hooks":
            versions = _instrumental_versions(store, project, task_id, providers.music, directory, bp)
            result = {"hook_versions": versions}
            changes = {"hook_versions": versions}
            if project.get("full_assets"):
                from .recording_state import CLEAR_TAKES, RESET_TIMING
                changes.update(**CLEAR_TAKES, **RESET_TIMING, full_assets=None, recording_backing=None,
                    selected_title=None, selected_cover_url=None, bundle_download_url=None,
                    editor_revision=project.get("editor_revision",0)+1)
        elif task["kind"] == "expand":
            variant = task["payload"]["selected_version_id"]
            tracks = providers.music.generate_full(directory, variant, bpm, settings.mock_full_duration_sec, blueprint=bp)
            store.advance_task(task_id, 90)
            covers = providers.cover.generate(directory, prompt=bp.album_visual_prompt)
            result = FullTrackAssets(version_id=variant, full_mix_url=media_url(tracks["full_mix"], settings),
                guide_vocal_url=media_url(tracks["guide_vocal"], settings), instrumental_url=media_url(tracks["instrumental"], settings),
                duration_sec=sf.info(tracks["instrumental"]).duration, cover_candidates=[media_url(p, settings) for p in covers]).model_dump()
            from .recording_state import CLEAR_TAKES, RESET_TIMING, backing_for
            changes = {**CLEAR_TAKES, **RESET_TIMING, "recording_backing":backing_for({**project,"full_assets":result}), "full_assets": result, "selected_title": task["payload"]["selected_title"], "human_master_url": None, "bundle_download_url": None, "selected_cover_url":result["cover_candidates"][0], "editor_revision":project.get("editor_revision",0)+1}
        elif task['kind'] == 'covers':
            assets = dict(project['full_assets'])
            paths = providers.cover.generate(directory, prompt=bp.album_visual_prompt, theme=task['payload']['theme'], redraw=True)
            previous = assets['cover_candidates']
            assets['cover_candidates'] = [*previous, media_url(paths[0], settings)]
            selection = project.get('selected_cover_url') or previous[0]
            result = {'cover_candidates':assets['cover_candidates'], 'selected_cover_url':selection}
            changes = {'full_assets':assets, 'selected_cover_url':selection, 'editor_revision':project.get('editor_revision',0)+1, 'bundle_download_url':None}
        else:
            raise ValueError("未知生成任务")
        store.finish_task(task_id, status="COMPLETED", result=result, changes=changes)
    except ProviderUnavailable as exc:
        store.finish_task(task_id, status="FAILED", error=str(exc))
    except Exception as exc:
        logger.exception("Generation failed for %s", task_id)
        reason = str(exc) if task["kind"] in ("mix_vocal","prepare_recording") and isinstance(exc, ValueError) else f"生成失败（{type(exc).__name__}），请重试或检查服务端日志"
        store.finish_task(task_id, status="FAILED", error=reason)


class TaskRuntime:
    def __init__(self, settings: Settings, store: ProjectStore):
        self.settings, self.store = settings, store
        self.pool = ThreadPoolExecutor(max_workers=2) if settings.task_backend == "local" else None

    def start(self, project_id, kind, payload):
        task_id = self.store.create_task(project_id, kind, payload)
        return self.dispatch(task_id)

    def dispatch(self, task_id):
        try:
            if self.pool:
                self.pool.submit(run_job, self.settings, task_id)
            else:
                from app.worker.celery_app import make_celery
                make_celery(self.settings).send_task("soulcomposer.generate", args=[task_id], task_id=task_id)
        except Exception:
            self.store.finish_task(task_id, status="FAILED", error="任务队列不可用，请检查 Redis 与 worker")
            raise RuntimeError("任务队列不可用")
        return task_id

    def close(self):
        if self.pool: self.pool.shutdown(wait=True)
