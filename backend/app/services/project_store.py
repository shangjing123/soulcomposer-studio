import json
import logging
import sqlite3
import time
from contextlib import contextmanager
from uuid import UUID, uuid4
from app.config import Settings


def capture_path(settings, token):
    return settings.data_dir/'recording-inputs'/f'take_{UUID(token).hex}.wav'


class ProjectBusy(ValueError): pass


class UnreservedSupersededRevision(ProjectBusy):
    """The original recording body can never be reserved at its old revision."""


class ProjectStore:
    """SQLite metadata is outside /media; mutations are transactional across workers."""
    def __init__(self, settings: Settings):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        self.settings = settings
        self.path = settings.database_path
        self.lease_seconds = settings.task_lease_seconds
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS recording_requests (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, task_id TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS syntheses (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, token TEXT NOT NULL, deadline REAL NOT NULL)")

    def claim_synthesis(self, project_id, fingerprint):
        """Reserve one client request without holding a DB lock during model work."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT body FROM projects WHERE id=?", (project_id,)).fetchone()
            if row:
                project = json.loads(row[0])
                if project.get("input_fingerprint") != fingerprint:
                    raise ProjectBusy("该创作请求已用于其他素材，请重新发起创作")
                return project
            row = db.execute("SELECT fingerprint,deadline FROM syntheses WHERE id=?", (project_id,)).fetchone()
            if row and row[0] != fingerprint:
                raise ProjectBusy("该创作请求已用于其他素材，请重新发起创作")
            if row and row[1] > time.time():
                raise ProjectBusy("音乐蓝图仍在生成，请稍后检查进度")
            token = uuid4().hex
            db.execute("INSERT OR REPLACE INTO syntheses VALUES (?,?,?,?)", (project_id, fingerprint, token, time.time() + self.lease_seconds))
            return token

    def finish_synthesis(self, project_id, token, body):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT token,deadline FROM syntheses WHERE id=?", (project_id,)).fetchone()
            if not row or row[0] != token or row[1] <= time.time():
                raise ProjectBusy("蓝图请求已超时，请检查项目后重试")
            db.execute("INSERT INTO projects VALUES (?,?)", (project_id, json.dumps(body, ensure_ascii=False)))
            db.execute("DELETE FROM syntheses WHERE id=? AND token=?", (project_id, token))

    def abandon_synthesis(self, project_id, token):
        with self.connection() as db:
            db.execute("DELETE FROM syntheses WHERE id=? AND token=?", (project_id, token))

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db: yield db
        finally:
            db.close()

    @contextmanager
    def task_transaction(self, all_active=False):
        # Only remove expired input files once the terminal state has committed.
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            abandoned = self._expire_tasks(db, all_active)
            yield db
        for token in abandoned:
            try:
                capture_path(self.settings, token).unlink(missing_ok=True)
            except (OSError,ValueError):
                logging.getLogger(__name__).warning("Cannot remove expired recording input")

    def _read(self, table, key):
        with self.connection() as db:
            row = db.execute(f"SELECT body FROM {table} WHERE id=?", (key,)).fetchone()
        if row is None: raise KeyError(key)
        return json.loads(row[0])

    def _write(self, table, key, body):
        with self.connection() as db:
            db.execute(f"INSERT OR REPLACE INTO {table} VALUES (?,?)", (key, json.dumps(body, ensure_ascii=False)))

    def get_project(self, key):
        self.recover_expired_tasks()
        return self._read("projects", key)

    def get_task(self, key):
        self.recover_expired_tasks()
        return self._read("tasks", key)
    def put_project(self, key, body): self._write("projects", key, body)
    def put_task(self, key, body): self._write("tasks", key, body)

    def update_project(self, key, changes):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT body FROM projects WHERE id=?", (key,)).fetchone()
            if row is None: raise KeyError(key)
            value = {**json.loads(row[0]), **changes}
            db.execute("UPDATE projects SET body=? WHERE id=?", (json.dumps(value, ensure_ascii=False), key))

    def edit_project(self, key, expected_revision, transform):
        with self.task_transaction() as db:
            row = db.execute('SELECT body FROM projects WHERE id=?', (key,)).fetchone()
            if row is None: raise KeyError(key)
            project = json.loads(row[0])
            if project.get('active_task'): raise ProjectBusy('作品正在生成，请等待完成后再保存')
            if project.get('editor_revision', 0) != expected_revision:
                raise ProjectBusy('作品已在其他窗口更新，请重新载入后再编辑')
            transform(project)
            project['editor_revision'] = expected_revision + 1
            project['bundle_download_url'] = None
            db.execute('UPDATE projects SET body=? WHERE id=?', (json.dumps(project, ensure_ascii=False), key))
            return project

    def create_task(self, project_id, kind, payload):
        return self.reserve_task(project_id, kind, payload)[0]

    def reserve_task(self, project_id, kind, payload, *, identity=None, enrich=None):
        """Return (id, new). Resolve a replay before validating the current revision."""
        task_id = "task_" + uuid4().hex
        task = dict(task_id=task_id, project_id=project_id, kind=kind, payload=payload,
                    status="PENDING", progress=0, result=None, error=None,
                    created_at=time.time(), deadline_at=time.time() + self.lease_seconds)
        with self.task_transaction() as db:
            if identity:
                rid, fingerprint = identity
                previous = db.execute("SELECT fingerprint,task_id FROM recording_requests WHERE id=?", (rid,)).fetchone()
                if previous:
                    if previous[0] != fingerprint:
                        raise ProjectBusy("该录唱请求已用于不同的音频或参数")
                    return previous[1], False
            row = db.execute("SELECT body FROM projects WHERE id=?", (project_id,)).fetchone()
            if row is None: raise KeyError(project_id)
            project = json.loads(row[0])
            if project.get("active_task"): raise ProjectBusy("当前项目仍在生成，请等待任务结束")
            if project.get('mock_mode') is False and (
                (kind == 'hooks' and project.get('hook_versions')) or
                (kind == 'expand' and project.get('full_assets'))
            ):
                raise ProjectBusy("已有生成结果，请重新载入作品，避免重复计费")
            if kind == 'covers' and project.get('editor_revision',0) != payload.get('expected_revision'):
                raise ProjectBusy('作品已更新，请重新载入后再重绘')
            pending = db.execute("SELECT count(*) FROM tasks WHERE json_extract(body,'$.status') IN ('PENDING','RUNNING')").fetchone()[0]
            if pending >= 8: raise ProjectBusy("生成队列已满，请稍后再试")
            # Inside BEGIN IMMEDIATE, after the UUID lookup missed. Revisions
            # only advance; a future revision mismatch makes no such guarantee.
            if kind == 'mix_vocal' and identity and project.get('editor_revision', 0) > payload['expected_revision']:
                raise UnreservedSupersededRevision('这次录音提交未被受理，作品已更新。可以结束旧提交后继续编辑。')
            if enrich:
                enrich(project, payload)
            if identity:
                db.execute("INSERT INTO recording_requests VALUES (?,?,?)", (rid, fingerprint, task_id))
            project["active_task"] = task_id
            db.execute("UPDATE projects SET body=? WHERE id=?", (json.dumps(project, ensure_ascii=False), project_id))
            db.execute("INSERT INTO tasks VALUES (?,?)", (task_id, json.dumps(task, ensure_ascii=False)))
        return task_id, True

    def claim_task(self, task_id):
        with self.task_transaction() as db:
            row = db.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row is None: return None
            task = json.loads(row[0])
            if task["status"] != "PENDING": return None
            row = db.execute("SELECT body FROM projects WHERE id=?", (task["project_id"],)).fetchone()
            if row is None or json.loads(row[0]).get("active_task") != task_id: return None
            task.update(status="RUNNING", progress=10, started_at=time.time(), deadline_at=time.time() + self.lease_seconds)
            db.execute("UPDATE tasks SET body=? WHERE id=?", (json.dumps(task, ensure_ascii=False), task_id))
            return task

    def advance_task(self, task_id, progress):
        with self.task_transaction() as db:
            row = db.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row is None: return False
            task = json.loads(row[0])
            if task["status"] != "RUNNING": return False
            task.update(progress=progress, deadline_at=time.time() + self.lease_seconds)
            db.execute("UPDATE tasks SET body=? WHERE id=?", (json.dumps(task, ensure_ascii=False), task_id))
            return True

    def previous_hook_task(self, project_id, task_id):
        """Only the immediately preceding attempt may provide a reusable preview."""
        with self.connection() as db:
            row = db.execute("""
                SELECT id,body FROM tasks
                 WHERE rowid < (SELECT rowid FROM tasks WHERE id=?)
                   AND json_extract(body,'$.project_id')=?
                   AND json_extract(body,'$.kind')='hooks'
                 ORDER BY rowid DESC LIMIT 1
            """, (task_id, project_id)).fetchone()
        if not row: return None
        task = json.loads(row[1])
        return task if task["task_id"] == row[0] and task["status"] == "FAILED" else None

    def publish_hook_preview(self, task_id, project, version, fingerprint, checksum):
        """Publish on the task only. The saved project always has zero or two takes."""
        with self.task_transaction() as db:
            row = db.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row: return False
            task = json.loads(row[0])
            if (task["task_id"] != task_id or task["project_id"] != project["project_id"]
                    or task["status"] != "RUNNING" or task["kind"] != "hooks"):
                return False
            row = db.execute("SELECT body FROM projects WHERE id=?", (task["project_id"],)).fetchone()
            if not row: return False
            current = json.loads(row[0])
            engine = current.get("music_engine")
            variant = version.get("version_id")
            filename = f"hook_{variant}.wav"
            if task.get("result") or version.get("duration_sec") != 30 or version.get("instrumental") is not True:
                return False
            if (current.get("active_task") != task_id or engine not in ("acestep", "lyria")
                    or engine != self.settings.music_engine or engine != project.get("music_engine")
                    or current.get("mock_mode") is not self.settings.mock_mode
                    or current.get("mock_mode") is not project.get("mock_mode")
                    or variant not in ("ver_a", "ver_b")
                    or version.get("hook_audio_url") != f"/media/{task['project_id']}/{task_id}/{filename}"
                    or current["blueprint"] != project["blueprint"] or current["inspiration"] != project["inspiration"]):
                return False
            task["deadline_at"] = time.time()+self.lease_seconds
            task.update(progress=55, result={"hook_versions":[version]},
                        preview_fingerprint=fingerprint, preview_checksum=checksum)
            db.execute("UPDATE tasks SET body=? WHERE id=?", (json.dumps(task, ensure_ascii=False), task_id))
            return True

    def finish_task(self, task_id, *, status, result=None, error=None, changes=None, publish=None):
        """Publish assets, unlock project and finish task in a single transaction."""
        with self.task_transaction() as db:
            row = db.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row is None: return False
            task = json.loads(row[0])
            if task["status"] not in {"PENDING", "RUNNING"}: return False
            row = db.execute("SELECT body FROM projects WHERE id=?", (task["project_id"],)).fetchone()
            if row is None: return False
            project = json.loads(row[0])
            if project.get("active_task") != task_id: return False
            if status == 'COMPLETED' and task['kind'] in ('mix_vocal','prepare_recording'):
                from .recording_state import check_context
                check_context(project, task['payload'], task['kind'])
            if publish:
                publish()
            project.update(changes or {})
            project["active_task"] = None
            if status == "FAILED" and task.get("preview_checksum"):
                result = task["result"]
            task.update(status=status, result=result, error=error, progress=100 if status == "COMPLETED" else task["progress"])
            db.execute("UPDATE projects SET body=? WHERE id=?", (json.dumps(project, ensure_ascii=False), task["project_id"]))
            db.execute("UPDATE tasks SET body=? WHERE id=?", (json.dumps(task, ensure_ascii=False), task_id))
            return True

    def publish_bundle(self, project_id, expected_assets, bundle_url, expected_revision=None, *, snapshot=None, publish=None):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT body FROM projects WHERE id=?", (project_id,)).fetchone()
            if row is None: return False
            project = json.loads(row[0])
            if project.get("active_task") or project.get("full_assets") != expected_assets: return False
            if expected_revision is not None and project.get("editor_revision",0) != expected_revision: return False
            if snapshot and any(project.get(k)!=v for k,v in snapshot.items()): return False
            if publish: publish()
            project["bundle_download_url"] = bundle_url
            db.execute("UPDATE projects SET body=? WHERE id=?", (json.dumps(project, ensure_ascii=False), project_id))
            return True

    def _expire_tasks(self, db, all_active=False):
        now = time.time()
        abandoned = []
        rows = db.execute("SELECT id,body FROM tasks WHERE json_extract(body,'$.status') IN ('PENDING','RUNNING')").fetchall()
        for key, body in rows:
            task = json.loads(body)
            if not all_active and task.get("deadline_at", 0) > now: continue
            if task.get('kind') == 'mix_vocal' and (token := task['payload'].get('input_token')):
                abandoned.append(token)
            task.update(status="FAILED", error="任务超时或执行进程已停止，请重新生成", progress=0)
            db.execute("UPDATE tasks SET body=? WHERE id=?", (json.dumps(task, ensure_ascii=False), key))
            row = db.execute("SELECT body FROM projects WHERE id=?", (task["project_id"],)).fetchone()
            if row:
                project = json.loads(row[0])
                if project.get("active_task") == key:
                    project["active_task"] = None
                    db.execute("UPDATE projects SET body=? WHERE id=?", (json.dumps(project, ensure_ascii=False), task["project_id"]))

        return abandoned

    def recover_expired_tasks(self):
        with self.task_transaction():
            pass

    def recover_local_tasks(self):
        with self.task_transaction(all_active=True):
            pass

    def latest_demo(self):
        with self.connection() as db:
            rows = db.execute("SELECT body FROM projects ORDER BY rowid DESC LIMIT 30").fetchall()
        for row in rows:
            p = json.loads(row[0])
            if p.get("full_assets"):
                return p
        return None
