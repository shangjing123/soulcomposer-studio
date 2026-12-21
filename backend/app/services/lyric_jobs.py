"""Short-lived, account-scoped receipts for the three paid writing passes."""
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from hashlib import sha256
from threading import Lock
from time import monotonic

from fastapi import HTTPException

from .vocal_lyrics import draft


@dataclass
class LyricJob:
    signature: bytes
    stage: str = "prepare"
    started: float = field(default_factory=monotonic)
    checkpoint: dict = field(default_factory=dict, repr=False)
    future: Future = field(init=False)

    def progress(self, stage):
        self.stage = stage


class LyricJobs:
    def __init__(self, settings, writer):
        self.settings = settings
        self.writer = writer
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lyricist")
        self.lock = Lock()
        self.jobs = {}

    def task(self, uid, receipt, body=None, profile=None):
        key = uid, receipt
        signature = sha256(body.model_dump_json().encode()).digest() if body is not None else None
        with self.lock:
            cutoff = monotonic() - 1800
            self.jobs = {k: v for k, v in self.jobs.items() if v.started > cutoff or not v.future.done()}
            job = self.jobs.get(key)
            if job:
                if signature is not None and job.signature != signature:
                    raise HTTPException(409, "素材已变化，请重新提交词稿。")
                return job
            if body is None:
                raise HTTPException(404, "词稿暂存已到期，请重新写一稿。")
            if len(self.jobs) >= 512 or sum(not j.future.done() for j in self.jobs.values()) >= 2:
                raise HTTPException(429, "正在写其他词稿，请稍后再试。")
            job = LyricJob(signature)
            # A new manual submission after an explicit failure can continue the same draft.
            # Never recycle results for another account or a deliberate new version.
            if uid:
                for (owner, _), previous in reversed(self.jobs.items()):
                    if owner != uid or previous.signature != signature:
                        continue
                    if not previous.future.done():
                        raise HTTPException(429, "同一份词稿还在写，请稍等。")
                    if previous.future.exception() is not None:
                        job.checkpoint = previous.checkpoint.copy()
                    break
            job.future = self.pool.submit(draft, body, self.settings, self.writer, profile, job.progress,
                                          job.checkpoint)
            self.jobs[key] = job
            return job
