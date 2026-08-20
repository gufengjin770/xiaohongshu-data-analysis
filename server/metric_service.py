from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

from .hotboard_service import DB_PATH
from .idea_service import now_iso
from .publication_service import PublicationStore, publications
from .task_manager import tasks as account_tasks


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class MetricSnapshotStore:
    def __init__(self, path: Path = DB_PATH, publication_store: PublicationStore = publications) -> None:
        self.path = path
        self.publication_store = publication_store
        self._init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=20)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _init_db(self) -> None:
        with self.connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS metric_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    publication_id TEXT NOT NULL REFERENCES publications(id) ON DELETE CASCADE,
                    like_count INTEGER,
                    collect_count INTEGER,
                    comment_count INTEGER,
                    share_count INTEGER,
                    total_engagement INTEGER,
                    engagement_completeness REAL NOT NULL,
                    view_count INTEGER,
                    impression_count INTEGER,
                    follower_gain INTEGER,
                    source TEXT NOT NULL,
                    collected_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_metric_snapshots_publication
                    ON metric_snapshots(publication_id,collected_at DESC,id DESC);
                """
            )

    def append(
        self, publication_id: str, metrics: dict[str, int | None], *, source: str,
        collected_at: str | None = None, observed: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.publication_store.get(publication_id):
            raise LookupError("未找到该发布记录")
        collected_at = collected_at or now_iso()
        fields = ("like_count", "collect_count", "comment_count", "share_count")
        values = [metrics.get(field) for field in fields]
        known = [int(value) for value in values if value is not None]
        total = sum(known) if known else None
        completeness = round(len(known) / len(fields), 2)
        with self.connect() as db:
            cursor = db.execute(
                """INSERT INTO metric_snapshots(
                    publication_id,like_count,collect_count,comment_count,share_count,total_engagement,
                    engagement_completeness,view_count,impression_count,follower_gain,source,collected_at,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    publication_id, *values, total, completeness, metrics.get("view_count"),
                    metrics.get("impression_count"), metrics.get("follower_gain"), source,
                    collected_at, now_iso(),
                ),
            )
            snapshot_id = cursor.lastrowid
        self.publication_store.mark_collected(publication_id, collected_at, observed)
        return self.get(int(snapshot_id)) or {}

    def get(self, snapshot_id: int) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM metric_snapshots WHERE id=?", (snapshot_id,)).fetchone()
        return dict(row) if row else None

    def list(self, publication_id: str) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM metric_snapshots WHERE publication_id=? ORDER BY collected_at,id", (publication_id,)).fetchall()
        return [dict(row) for row in rows]


@dataclass
class PublicationCollectionTask:
    publication_id: str
    task_id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "PENDING"
    message: str = "数据更新任务已创建"
    progress: float = 0.0
    snapshot_id: int | None = None
    error: str | None = None
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)

    def public(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id, "publication_id": self.publication_id, "status": self.status,
            "message": self.message, "progress": round(self.progress, 3), "snapshot_id": self.snapshot_id,
            "error": self.error, "created_at": self.created_at, "updated_at": self.updated_at,
        }


class PublicationCollectionTaskManager:
    def __init__(self) -> None:
        self.items: dict[str, PublicationCollectionTask] = {}
        self.lock = asyncio.Lock()

    async def create(self, publication_id: str) -> PublicationCollectionTask:
        task = PublicationCollectionTask(publication_id=publication_id)
        async with self.lock:
            self.items[task.task_id] = task
        return task

    async def get(self, task_id: str) -> PublicationCollectionTask | None:
        async with self.lock:
            return self.items.get(task_id)

    async def update(self, task: PublicationCollectionTask, **changes: Any) -> None:
        async with self.lock:
            for key, value in changes.items():
                setattr(task, key, value)
            task.updated_at = now_iso()


snapshots = MetricSnapshotStore()
publication_tasks = PublicationCollectionTaskManager()


async def run_publication_collection(
    task: PublicationCollectionTask, *, publication_store: PublicationStore = publications,
    snapshot_store: MetricSnapshotStore = snapshots,
) -> None:
    publication = publication_store.get(task.publication_id)
    if not publication:
        await publication_tasks.update(task, status="FAILED", message="发布记录不存在", error="未找到该发布记录")
        return
    async with account_tasks.runner_lock:
        output_path = Path(tempfile.gettempdir()) / f"social_radar_publication_{task.task_id}.json"
        try:
            publication_store.mark_collecting(task.publication_id)
            await publication_tasks.update(task, status="OPENING_PAGE", message="正在打开作品页面...", progress=0.1)
            environment = os.environ.copy()
            environment["REDNOTE_LOGIN_TIMEOUT_SECONDS"] = "300"
            environment["PYTHONIOENCODING"] = "utf-8"
            process = await asyncio.create_subprocess_exec(
                sys.executable, str(PROJECT_ROOT / "collect_publication.py"),
                publication["published_url"], "--output", str(output_path),
                cwd=str(PROJECT_ROOT), env=environment,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )
            assert process.stdout is not None
            lines: list[str] = []
            async for raw in process.stdout:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                lines.append(line)
                if "[manual]" in line:
                    await publication_tasks.update(task, status="WAITING_LOGIN", message="请在 Chromium 中完成登录，登录后会继续", progress=0.2)
                elif "[publication:reading]" in line:
                    await publication_tasks.update(task, status="READING_METRICS", message="正在读取互动数据...", progress=0.58)
                elif "[publication:saving]" in line:
                    await publication_tasks.update(task, status="SAVING", message="正在保存数据快照...", progress=0.85)
            code = await process.wait()
            if code or not output_path.is_file():
                raise RuntimeError("；".join(lines[-4:]) or f"采集器返回码 {code}")
            result = json.loads(output_path.read_text(encoding="utf-8"))
            snapshot = snapshot_store.append(
                task.publication_id,
                {key: result.get(key) for key in ("like_count", "collect_count", "comment_count", "share_count")},
                source="browser", collected_at=result.get("collected_at"), observed=result,
            )
            await publication_tasks.update(task, status="DONE", message="数据更新成功", progress=1.0, snapshot_id=snapshot["id"])
        except Exception as exc:
            publication_store.mark_collection_failed(task.publication_id, str(exc))
            await publication_tasks.update(task, status="FAILED", message="暂时无法采集；发布记录与历史快照均已保留", error=str(exc)[:500])
        finally:
            try:
                output_path.unlink(missing_ok=True)
            except OSError:
                pass
