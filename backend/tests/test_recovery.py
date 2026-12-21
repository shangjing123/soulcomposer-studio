import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest


def test_dev_script_preserves_dotenv_mode(tmp_path):
    root = Path(__file__).resolve().parents[2]
    (tmp_path / "scripts").mkdir()
    (tmp_path / "backend").mkdir()
    shutil.copy(root / "scripts/dev.sh", tmp_path / "scripts/dev.sh")
    (tmp_path / "backend/.env").write_text("MOCK_MODE=false\nTASK_BACKEND=celery\n")
    probe = tmp_path / "python-probe"
    probe.write_text(f"#!{sys.executable}\nfrom app.config import Settings\nfrom pathlib import Path\nimport json\ns=Settings(_env_file=Path.cwd()/'backend/.env')\nPath('captured.json').write_text(json.dumps([s.mock_mode,s.task_backend]))\n")
    probe.chmod(0o755)
    pnpm = tmp_path / "pnpm"
    pnpm.write_text("#!/bin/sh\nsleep 3\n")
    pnpm.chmod(0o755)
    env = dict(os.environ)
    for key in ["MOCK_MODE", "TASK_BACKEND"]: env.pop(key, None)
    env.update(SOULCOMPOSER_PYTHON=str(probe), PATH=str(tmp_path) + os.pathsep + env.get("PATH", ""), PYTHONPATH=str(root / "backend"))
    subprocess.run(["bash", "scripts/dev.sh"], cwd=tmp_path, env=env, timeout=10, capture_output=True)
    assert json.loads((tmp_path / "captured.json").read_text()) == [False, "celery"]


@pytest.fixture
def store(tmp_path):
    from app.config import Settings
    from app.services.project_store import ProjectStore
    value = ProjectStore(Settings(data_dir=tmp_path))
    value.put_project("proj_a", {"active_task": None, "full_assets": None})
    return value


def test_expired_worker_lease_becomes_failed_and_unlocks(store):
    tid = store.create_task("proj_a", "expand", {})
    task = store.get_task(tid)
    task.update(status="RUNNING", deadline_at=time.time()-1)
    store.put_task(tid, task)
    state = store.get_task(tid)  # polling must expose failure without operator intervention
    assert state["status"] == "FAILED"
    assert store.get_project("proj_a")["active_task"] is None
    assert store.create_task("proj_a", "expand", {}) != tid


def test_late_worker_cannot_overwrite_a_new_task(store):
    tid = store.create_task("proj_a", "expand", {})
    task = store.get_task(tid)
    task.update(status="RUNNING", deadline_at=time.time()-1)
    store.put_task(tid, task)
    store.get_task(tid)
    new_tid = store.create_task("proj_a", "expand", {})
    accepted = store.finish_task(tid, status="COMPLETED", result={"old": True}, changes={"full_assets": {"old": True}})
    assert accepted is False
    assert store.get_project("proj_a")["active_task"] == new_tid
    assert store.get_project("proj_a")["full_assets"] is None


def test_terminal_task_and_assets_commit_in_one_transaction(store):
    tid = store.create_task("proj_a", "expand", {})
    assert store.claim_task(tid) is not None
    assert store.claim_task(tid) is None  # duplicate delivery is not executed twice
    with store.connection() as db:
        db.execute("CREATE TRIGGER reject_completion BEFORE UPDATE ON tasks WHEN json_extract(NEW.body,'$.status')='COMPLETED' BEGIN SELECT RAISE(ABORT, 'simulated commit failure'); END")
    with pytest.raises(Exception, match="simulated commit failure"):
        store.finish_task(tid, status="COMPLETED", result={"version": "new"}, changes={"full_assets": {"version": "new"}})
    assert store.get_project("proj_a")["full_assets"] is None
    assert store.get_project("proj_a")["active_task"] == tid
    assert store.get_task(tid)["status"] == "RUNNING"


def test_outdated_export_does_not_replace_current_release(store):
    original = {"version_id": "ver_a", "full_mix_url": "old.wav"}
    current = {"version_id": "ver_b", "full_mix_url": "new.wav"}
    store.update_project("proj_a", {"full_assets": current, "bundle_download_url": None})
    assert store.publish_bundle("proj_a", original, "old.zip") is False
    assert store.get_project("proj_a")["bundle_download_url"] is None
    assert store.publish_bundle("proj_a", current, "new.zip") is True


def test_demo_uses_selected_hook_version(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from app.config import Settings
    app = create_app(Settings(data_dir=tmp_path))
    app.state.store.put_project("proj_b", {"hook_versions": [
        {"version_id": "ver_a", "hook_audio_url": "/media/a.wav"},
        {"version_id": "ver_b", "hook_audio_url": "/media/b.wav"}],
        "full_assets": {"version_id": "ver_b", "cover_candidates": ["/media/cover.jpg"]}})
    with TestClient(app) as client:
        assert client.get("/api/v1/demo").json()["audio_url"] == "/media/b.wav"
