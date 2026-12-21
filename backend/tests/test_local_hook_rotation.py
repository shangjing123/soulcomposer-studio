"""A/B previews use parallel instruments, never provisional vocals or transcription."""
from threading import Barrier

import pytest
import soundfile as sf

from app.config import Settings
from app.schemas.requests import InspirationInput
from app.services import acestep, jobs, stem_separator, vocal_check, room_player
from app.services.chorus import LocalSongwriter
from app.services.project_store import ProjectStore
from app.services.phrase_score import compose_hook


@pytest.fixture
def studio(tmp_path):
    settings = Settings(_env_file=None, mock_mode=True, local_music_engine="acestep", data_dir=tmp_path)
    store = ProjectStore(settings)
    pid = "proj_" + "d"*32
    src = InspirationInput(genre="城市民谣", text_fragments="翻过山坡\n风儿吹\n我在路口等\n等到天黑",
                           expression_artist="陈奕迅", timbre_artist="赵雷",
                           humming_metadata=dict(duration_sec=10, pitch_contour_hz=[220.]*40+[247.]*30+[294.]*40,
                                                 audio_url="/never-open/humming.wav"))
    bp = LocalSongwriter().synthesize(src, pid)
    assert bp.direction.from_humming
    store.put_project(pid, dict(project_id=pid, inspiration=src.model_dump(), blueprint=bp.model_dump(),
                                mock_mode=True, music_engine="acestep", hook_versions=[]))
    return store, pid, bp


def test_hummed_hooks_are_instrumental_and_synchronized(studio, monkeypatch):
    store, pid, bp = studio
    tid = store.create_task(pid, "hooks", {})
    ready = Barrier(2)
    used = set()
    sample = room_player._sample
    generate = acestep.AceMusic.generate_hook

    def observed(part, note):
        used.add(part)
        return sample(part, note)

    def parallel(*args, **kwargs):
        ready.wait(timeout=4)
        return generate(*args, **kwargs)

    def forbidden(*args, **kwargs):
        pytest.fail("preview invoked a speech, singing, or vocal separation service")

    monkeypatch.setattr(room_player, "_sample", observed)
    monkeypatch.setattr(acestep.AceMusic, "generate_hook", parallel)
    monkeypatch.setattr(acestep.AceMusic, "request", forbidden)
    monkeypatch.setattr(acestep.AceMusic, "_invoke", forbidden)
    monkeypatch.setattr(vocal_check, "transcribe", forbidden)
    monkeypatch.setattr(stem_separator, "separate", forbidden)
    jobs.run_job(store.settings, tid)
    task = store.get_task(tid)
    assert task["status"] == "COMPLETED", task
    assert set(task["result"]) == {"hook_versions"}
    versions = store.get_project(pid)["hook_versions"]
    assert versions == task["result"]["hook_versions"]
    assert [v["version_id"] for v in versions] == ["ver_a","ver_b"]
    assert "acoustic" in used and used <= {"acoustic","electric","piano","bass","snare","kick","hat","open","crash","stick"}
    directory = store.settings.media_dir / pid / tid
    assert not (directory/"audition.wav").exists()
    assert not list(directory.glob("*vocal*"))
    for v in versions:
        variant = v["version_id"]
        assert v["instrumental"] is True
        score = compose_hook(bp,variant)
        assert v["lyric_cues"] == score.lyric_cues()
        assert [t for cue in v["lyric_cues"] for t in cue["onsets_sec"]] == [n.start_sec for n in score.notes]
        assert len(v["chords"]) == len(score.chords)
        assert [cue["line_id"] for cue in v["lyric_cues"]] == ["c1_1","c1_2","c1_3","c1_4"]
        path = directory/f"hook_{variant}.wav"
        assert sf.info(path).duration == 30
        assert path.with_suffix(".m4a").is_file()


def test_never_publish_a_legacy_vocal_take_or_a_draft(studio):
    store, pid, bp = studio
    tid = store.create_task(pid,"hooks",{})
    store.claim_task(tid)
    project = store.get_project(pid)
    prefix = f"/media/{pid}/{tid}/"
    legacy = dict(version_id="ver_b",label="试唱片段",hook_audio_url=prefix+"hook_ver_b.wav",duration_sec=30)
    publish = store.publish_hook_preview
    assert not publish(tid, project, legacy, "fingerprint", "verified")
    ready = dict(legacy, label="器乐", instrumental=True, lyric_cues=compose_hook(bp, "ver_b").cues)
    assert not publish(tid, project, dict(ready,hook_audio_url=prefix+"audition.wav"), "fingerprint", "verified")
    assert publish(tid, project, ready, "fingerprint", "verified")
    assert not publish(tid, project, ready, "fingerprint", "verified")
    assert store.get_task(tid)["result"] == {"hook_versions":[ready]}
    assert not store.get_project(pid)["hook_versions"]
