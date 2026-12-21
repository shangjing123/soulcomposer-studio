import io
import time
import zipfile

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path):
    from app.main import create_app
    from app.config import Settings
    with TestClient(create_app(Settings(data_dir=tmp_path, mock_full_duration_sec=3))) as value:
        yield value


def create_project(client):
    response = client.post("/api/v1/inspiration/synthesize", data={"genre": "城市民谣", "text_fragments": "凌晨两点，没寄出的信"})
    assert response.status_code == 200, response.text
    return response.json()


def await_task(client, response):
    assert response.status_code == 202, response.text
    task_id = response.json()["task_id"]
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        state = client.get(f"/api/v1/tasks/{task_id}").json()
        if state["status"] in ["COMPLETED", "FAILED"]:
            assert state["status"] == "COMPLETED", state
            assert state["progress"] == 100
            return state["result"]
        time.sleep(.05)
    pytest.fail("Background job did not complete")


@pytest.mark.parametrize("data", [
    {}, {"expression_artist": "李宗盛", "timbre_artist": "莫文蔚"},
    {"genre": "民谣", "text_fragments": "  "}, {"genre": "民谣", "moods": "not-json"},
    {"genre": "民谣", "moods": '{"x": "y"}', "text_fragments": "一段往事"},
])
def test_invalid_inspiration_returns_400(client, data):
    assert client.post("/api/v1/inspiration/synthesize", data=data).status_code == 400


def test_unknown_ids_and_expansion_order(client):
    assert client.get("/api/v1/tasks/task_" + "0"*32).status_code == 404
    assert client.get("/api/v1/projects/proj_" + "0"*32).status_code == 404
    bp = create_project(client)
    r = client.post("/api/v1/studio/expand-full-song", json={"project_id": bp["project_id"], "selected_version_id": "ver_a", "selected_title": "雨夜"})
    assert r.status_code == 409
    r = client.post("/api/v1/studio/generate-hook-demos", json={"project_id": "../../secret"})
    assert r.status_code == 422


def test_full_mock_http_flow_and_safe_export(client):
    bp = create_project(client)
    pid = bp["project_id"]
    hooks = await_task(client, client.post("/api/v1/studio/generate-hook-demos", json={"project_id": pid}))
    assert len(hooks["hook_versions"]) == 2
    a = hooks["hook_versions"][0]
    assert a["duration_sec"] == 30.0
    response = client.get(a["hook_audio_url"], headers={"Range": "bytes=0-43"})
    assert response.status_code in [200, 206]
    assert response.content.startswith(b"RIFF")
    assets = await_task(client, client.post("/api/v1/studio/expand-full-song", json={"project_id": pid, "selected_version_id": "ver_a", "selected_title": "末班车"}))
    assert len(assets["cover_candidates"]) == 3
    assert assets["duration_sec"] == 3.0
    payload = dict(project_id=pid, final_song_title="末班车", artist_name="林深", lyricist_name="林深", composer_credit="演示编曲",
                   selected_cover_url=assets["cover_candidates"][0], use_human_vocal_master=True)
    assert client.post("/api/v1/release/export-bundle", json=payload).status_code == 409
    payload["use_human_vocal_master"] = False
    for invalid in ["/media/../../state.sqlite3", "/etc/passwd", "/media/proj_" + "f"*32 + "/cover_1.jpg", assets["full_mix_url"]]:
        assert client.post("/api/v1/release/export-bundle", json={**payload, "selected_cover_url": invalid}).status_code == 400
    exported = client.post("/api/v1/release/export-bundle", json=payload)
    assert exported.status_code == 200, exported.text
    assert exported.json()["checklist_verified"] is True
    data = client.get(exported.json()["bundle_download_url"])
    with zipfile.ZipFile(io.BytesIO(data.content)) as archive:
        assert len(archive.namelist()) == 6
        note = next(n for n in archive.namelist() if n.endswith("填报指南.md"))
        assert "Mock" in archive.read(note).decode("utf-8")
    assert client.get("/api/v1/projects/" + pid).json()["full_assets"] == assets


def test_humming_validated_before_project_creation(client):
    invalid = client.post("/api/v1/inspiration/synthesize", data={"genre": "folk"}, files={"humming_audio": ("fake.wav", b"fake", "audio/wav")})
    assert invalid.status_code == 400
    buf = io.BytesIO()
    t = np.arange(44100 * 8) / 44100
    sf.write(buf, .1*np.sin(2*np.pi*220*t), 44100, format="WAV", subtype="PCM_16")
    valid = client.post("/api/v1/inspiration/synthesize", data={"genre": "folk"}, files={"humming_audio": ("motif.wav", buf.getvalue(), "audio/wav")})
    assert valid.status_code == 200
    project = client.get("/api/v1/projects/" + valid.json()["project_id"]).json()
    assert project["inspiration"]["humming_metadata"]["duration_sec"] == 8


def test_recording_capability_and_missing_full_assets(client):
    from uuid import uuid4
    pid = create_project(client)["project_id"]
    assert client.get("/api/v1/health").json()["capabilities"]["human_vocal_mix"] is True
    result = client.post("/api/v1/studio/mix-vocal", data={"project_id": pid, "version_id": "ver_a", "expected_revision": 0, "request_id": str(uuid4())},
                         files={"raw_vocal_audio": ("v.wav", b"test", "audio/wav")})
    assert result.status_code == 409


def test_real_mode_reports_503(tmp_path):
    from app.main import create_app
    from app.config import Settings
    with TestClient(create_app(Settings(data_dir=tmp_path, mock_mode=False))) as client:
        r = client.post("/api/v1/inspiration/synthesize", data={"genre": "folk", "text_fragments": "雨夜"})
        assert r.status_code == 503


def test_task_failure_is_persisted(tmp_path):
    from app.config import Settings
    from app.services.project_store import ProjectStore
    from app.services.jobs import run_job
    settings = Settings(data_dir=tmp_path)
    store = ProjectStore(settings)
    task_id = "task_" + "a"*32
    pid = "proj_" + "a"*32
    store.put_project(pid, {"active_task": task_id})
    store.put_task(task_id, {"task_id": task_id, "project_id": pid, "status": "PENDING", "progress": 0, "kind": "unknown", "payload": {}})
    run_job(settings, task_id)
    assert store.get_task(task_id)["status"] == "FAILED"
    assert store.get_task(task_id)["error"]
    assert store.get_project(pid)["active_task"] is None


def test_synthesis_replay_returns_same_project_and_rejects_changed_input(client, monkeypatch):
    from app.services.llm_service import MockLLMProvider
    original = MockLLMProvider.synthesize
    calls = []
    def counted(self, source, pid):
        calls.append(pid)
        return original(self, source, pid)
    monkeypatch.setattr(MockLLMProvider, 'synthesize', counted)
    body = {'request_id': 'c'*32, 'genre': '城市民谣', 'text_fragments': '旧车站'}
    first = client.post('/api/v1/inspiration/synthesize', data=body)
    replay = client.post('/api/v1/inspiration/synthesize', data=body)
    assert first.status_code == replay.status_code == 200
    assert first.json() == replay.json()
    assert first.json()['project_id'] == 'proj_' + 'c'*32
    assert len(calls) == 1
    assert client.post('/api/v1/inspiration/synthesize', data={**body,'text_fragments':'另一段文字'}).status_code == 409


def test_concurrent_synthesis_retry_does_not_call_provider_twice(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from app.services.llm_service import MockLLMProvider
    entered, release = Event(), Event()
    original = MockLLMProvider.synthesize
    calls = []
    def slow(self, source, pid):
        calls.append(pid); entered.set()
        assert release.wait(5)
        return original(self, source, pid)
    monkeypatch.setattr(MockLLMProvider, 'synthesize', slow)
    body = {'request_id':'d'*32, 'genre':'城市民谣', 'text_fragments':'旧车站'}
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.post, '/api/v1/inspiration/synthesize', data=body)
        try:
            assert entered.wait(5)
            assert client.post('/api/v1/inspiration/synthesize', data=body).status_code == 409
        finally:
            release.set()
        assert first.result().status_code == 200
    assert len(calls) == 1


def test_failed_synthesis_reservation_can_be_retried(client, monkeypatch):
    from app.services.llm_service import MockLLMProvider
    original = MockLLMProvider.synthesize
    def fail(self, source, pid):
        raise RuntimeError('temporary provider failure')
    body = {'request_id':'e'*32, 'genre':'城市民谣', 'text_fragments':'旧车站'}
    monkeypatch.setattr(MockLLMProvider, 'synthesize', fail)
    with pytest.raises(RuntimeError, match='temporary provider failure'):
        client.post('/api/v1/inspiration/synthesize', data=body)
    monkeypatch.setattr(MockLLMProvider, 'synthesize', original)
    assert client.post('/api/v1/inspiration/synthesize', data=body).status_code == 200
