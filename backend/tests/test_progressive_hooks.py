"""Local preview publication is distinct from committing a complete pair."""
from threading import Event

import pytest
import soundfile as sf

from app.config import Settings
from app.schemas.requests import InspirationInput
from app.services.acestep import AceMusic
from app.services.chorus import LocalSongwriter
from app.services.jobs import run_job
from app.services.project_store import ProjectStore
from app.services.providers import ProviderUnavailable


@pytest.mark.parametrize("change", ["retry", "new_lyrics", "tampered", "wrong_path", "expired", "missing", "legacy_vocal"])
def test_interrupted_b_only_reuses_a_verified_matching_preview(tmp_path, monkeypatch, change):
    settings = Settings(mock_mode=True, local_music_engine="acestep", data_dir=tmp_path)
    store = ProjectStore(settings)
    pid = "proj_" + "a"*32
    src = InspirationInput(genre="城市民谣", text_fragments="翻过山坡，风儿吹")
    bp = LocalSongwriter().synthesize(src, pid)
    store.put_project(pid, dict(project_id=pid, inspiration=src.model_dump(), blueprint=bp.model_dump(),
                                mock_mode=True, music_engine="acestep", hook_versions=[]))
    calls = []
    observed = []
    ready = Event()
    publish = ProjectStore.publish_hook_preview

    def notify(*args, **kwargs):
        ok = publish(*args, **kwargs)
        if ok:
            ready.set()
        return ok
    monkeypatch.setattr(ProjectStore, "publish_hook_preview", notify)

    def generate(self, directory, variant, bpm, *, blueprint):
        calls.append(variant)
        if variant == "ver_b":
            assert ready.wait(timeout=5)
            observed.append((store.get_project(pid), store.get_task(directory.name)))
            if calls.count("ver_b") == 1:
                if change == "expired":
                    store.recover_local_tasks()
                raise ProviderUnavailable("B interrupted")
        path = directory/f"hook_{variant}.wav"
        # Sparse test fixture, no inference or microphone involved.
        with sf.SoundFile(path, "w", channels=2, samplerate=44100, subtype="PCM_24") as wav:
            wav.seek(44100*30-1)
            wav.write([[.1, .2]])
        return path

    monkeypatch.setattr(AceMusic, "generate_hook", generate)
    first_id = store.create_task(pid, "hooks", {})
    run_job(settings, first_id)
    project, task = observed[0]
    assert project["active_task"] == first_id and project["hook_versions"] == []
    assert task["status"] == "RUNNING" and task["progress"] == 55
    failed = store.get_task(first_id)
    assert failed["status"] == "FAILED" and failed["result"] == task["result"]
    preview, = task["result"]["hook_versions"]
    assert preview["version_id"] == "ver_a"
    assert preview["hook_audio_url"] == f"/media/{pid}/{first_id}/hook_ver_a.wav"
    assert not store.get_project(pid)["hook_versions"]
    path = settings.media_dir/pid/first_id/"hook_ver_a.wav"
    if change == "new_lyrics":
        bp.lyrics_structured[2].lines[0].text = "新的句子"
        store.update_project(pid, {"blueprint":bp.model_dump()})
    elif change == "tampered":
        with path.open("r+b") as stream:
            stream.seek(-1, 2)
            stream.write(b"\xff")
    elif change == "wrong_path":
        failed["result"]["hook_versions"][0]["hook_audio_url"] = "/media/another/take.wav"
        store.put_task(first_id, failed)
    elif change == "legacy_vocal":
        failed["result"]["hook_versions"][0].pop("instrumental")
        store.put_task(first_id, failed)
    elif change == "missing":
        path.unlink()
    second_id = store.create_task(pid, "hooks", {})
    run_job(settings, second_id)
    assert store.get_task(second_id)["status"] == "COMPLETED"
    assert calls.count("ver_a") == (1 if change in ("retry","expired") else 2)
    assert calls.count("ver_b") == 2
    saved = store.get_project(pid)
    assert [v["version_id"] for v in saved["hook_versions"]] == ["ver_a", "ver_b"]
    assert all(f"/{second_id}/" in v["hook_audio_url"] for v in saved["hook_versions"])
