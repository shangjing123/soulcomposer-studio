"""Exercise out-of-order paid hooks with local fixtures. No remote client is called."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
import soundfile as sf

from app.config import Settings
from app.schemas.requests import InspirationInput
from app.services.gemini_media import GeminiMusic
from app.services.llm_service import MockLLMProvider
from app.services.jobs import run_job
from app.services.project_store import ProjectBusy, ProjectStore
from app.services.providers import ProviderUnavailable


@pytest.fixture
def studio(tmp_path):
    settings = Settings(_env_file=None, mock_mode=False, gemini_api_key="offline-fixture", data_dir=tmp_path)
    store = ProjectStore(settings)
    pid = "proj_" + "e"*32
    src = InspirationInput(genre="温柔摇滚", text_fragments="回家的路，窗前的猫",
                           band={"a":{"parts":["piano"], "playing":"intimate"},
                                 "b":{"parts":["electric", "drums"], "playing":"live"}})
    bp = MockLLMProvider().synthesize(src, pid)
    store.put_project(pid, dict(project_id=pid, inspiration=src.model_dump(), blueprint=bp.model_dump(),
                                mock_mode=False, music_engine="lyria", hook_versions=[]))
    return settings, store, pid


def take(directory, variant):
    path = directory / f"hook_{variant}.wav"
    with sf.SoundFile(path, "w", channels=2, samplerate=44100, subtype="PCM_24") as wav:
        wav.seek(44100*30-1)
        wav.write([[.1,.2]])
    return path


@pytest.mark.parametrize("early", ["ver_a", "ver_b"])
@pytest.mark.parametrize("fail_other", [True, False])
def test_first_paid_take_published_without_committing_incomplete_project(studio, monkeypatch, early, fail_other):
    settings, store, pid = studio
    task_id = store.create_task(pid,"hooks",{})
    launched = Barrier(2)
    published, release = Event(), Event()
    original = ProjectStore.publish_hook_preview

    def notify(*args, **kwargs):
        ok = original(*args, **kwargs)
        if ok:
            published.set()
        return ok

    def generate(self, directory, variant, bpm, *, blueprint):
        launched.wait(timeout=3)  # Both requests must be in flight before either completes.
        if variant != early:
            assert release.wait(6)
            if fail_other:
                raise ProviderUnavailable("other take interrupted")
        return take(directory,variant)

    monkeypatch.setattr(ProjectStore,"publish_hook_preview",notify)
    monkeypatch.setattr(GeminiMusic,"generate_hook",generate)
    with ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(run_job, settings, task_id)
        try:
            assert published.wait(3)
            partial = store.get_task(task_id)
            assert partial["status"] == "RUNNING" and partial["progress"] == 55
            preview, = partial["result"]["hook_versions"]
            assert preview["version_id"] == early
            assert preview["label"] == ("版本 A · 轻奏" if early=="ver_a" else "版本 B · 现场律动")
            assert preview["hook_audio_url"] == f"/media/{pid}/{task_id}/hook_{early}.wav"
            assert store.get_project(pid)["hook_versions"] == []
            with pytest.raises(ProjectBusy):
                store.create_task(pid,"hooks",{})
        finally:
            release.set()
        job.result(timeout=5)
    task = store.get_task(task_id)
    project = store.get_project(pid)
    assert project["active_task"] is None
    if fail_other:
        assert task["status"]=="FAILED" and task["result"] == partial["result"]
        assert not project["hook_versions"]
    else:
        assert task["status"]=="COMPLETED"
        assert [v["version_id"] for v in project["hook_versions"]] == ["ver_a","ver_b"]
        assert preview in project["hook_versions"]
        with pytest.raises(ProjectBusy):
            store.create_task(pid,"hooks",{})


def test_paid_failure_does_not_hide_other_success(studio, monkeypatch):
    settings, store, pid = studio
    def generate(self, directory, variant, bpm, *, blueprint):
        if variant=="ver_a":
            raise ProviderUnavailable("A interrupted")
        return take(directory,variant)
    monkeypatch.setattr(GeminiMusic,"generate_hook",generate)
    task_id = store.create_task(pid,"hooks",{})
    run_job(settings, task_id)
    task = store.get_task(task_id)
    assert task["status"]=="FAILED" and task["error"]=="A interrupted"
    assert task["result"]["hook_versions"][0]["version_id"] == "ver_b"
    assert not store.get_project(pid)["hook_versions"]
