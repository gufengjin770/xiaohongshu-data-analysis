from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

from .schemas import TaskStatus


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class AnalysisTask:
    profile_url: str
    max_notes: int
    task_id: str = field(default_factory=lambda: uuid4().hex)
    status: TaskStatus = TaskStatus.PENDING
    message: str = "任务已创建"
    current: int = 0
    total: int = 0
    progress: float = 0.0
    result: str | None = None
    error_stage: str | None = None
    error: str | None = None
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)

    def public(self) -> dict:
        return {
            "task_id": self.task_id,
            "status": self.status,
            "message": self.message,
            "current": self.current,
            "total": self.total,
            "progress": round(self.progress, 4),
            "result": self.result,
            "error_stage": self.error_stage,
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class TaskManager:
    def __init__(self) -> None:
        self._tasks: dict[str, AnalysisTask] = {}
        self._lock = asyncio.Lock()
        self._runner_lock = asyncio.Lock()

    async def create(self, profile_url: str, max_notes: int) -> AnalysisTask:
        task = AnalysisTask(profile_url=profile_url, max_notes=max_notes, total=max_notes)
        async with self._lock:
            self._tasks[task.task_id] = task
        return task

    async def get(self, task_id: str) -> AnalysisTask | None:
        async with self._lock:
            return self._tasks.get(task_id)

    async def update(self, task: AnalysisTask, **changes) -> None:
        async with self._lock:
            for key, value in changes.items():
                setattr(task, key, value)
            task.updated_at = now_iso()

    @property
    def runner_lock(self) -> asyncio.Lock:
        # Chromium uses one persistent profile; serialize collectors to avoid
        # corrupting or locking that local profile.
        return self._runner_lock


tasks = TaskManager()
