from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from .hotboard_service import now_iso, store
from .task_manager import tasks as account_tasks


PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
SEARCH_PROGRESS = re.compile(r"\[hotspot:search\]\s*(\d+)\s*/\s*(\d+)")
DETAIL_PROGRESS = re.compile(r"\[hotspot:details\]\s*(\d+)\s*/\s*(\d+)")
TERMINAL = {"DONE", "FAILED", "PAUSED_AUTH_REQUIRED"}


@dataclass
class HotspotTask:
    topic_id: str
    title: str
    search_url: str
    task_id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "PENDING"
    message: str = "热点研究任务已创建"
    current: int = 0
    total: int = 20
    progress: float = 0.0
    result_topic_id: str | None = None
    error: str | None = None
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)

    def public(self) -> dict:
        return {
            "task_id": self.task_id, "topic_id": self.topic_id, "title": self.title,
            "status": self.status, "message": self.message, "current": self.current,
            "total": self.total, "progress": round(self.progress, 4),
            "result_topic_id": self.result_topic_id, "error": self.error,
            "created_at": self.created_at, "updated_at": self.updated_at,
        }


class HotspotTaskManager:
    def __init__(self) -> None:
        self.items: dict[str, HotspotTask] = {}
        self.lock = asyncio.Lock()

    async def create(self, topic: dict) -> HotspotTask:
        task = HotspotTask(topic_id=topic["id"], title=topic["title"], search_url=topic["url"])
        async with self.lock:
            self.items[task.task_id] = task
        return task

    async def get(self, task_id: str) -> HotspotTask | None:
        async with self.lock:
            return self.items.get(task_id)

    async def update(self, task: HotspotTask, **changes) -> None:
        async with self.lock:
            for key, value in changes.items():
                setattr(task, key, value)
            task.updated_at = now_iso()


hotspot_tasks = HotspotTaskManager()


async def update_from_line(task: HotspotTask, line: str) -> None:
    if "[manual]" in line:
        await hotspot_tasks.update(task, status="WAITING_LOGIN", message="请在打开的 Chromium 中扫码登录，登录后会自动继续", progress=max(task.progress, 0.08))
        return
    if "[hotspot:opening]" in line:
        await hotspot_tasks.update(task, status="OPENING_SEARCH", message=line.split("]", 1)[-1].strip(), progress=max(task.progress, 0.05))
        return
    match = SEARCH_PROGRESS.search(line)
    if match:
        current, total = int(match.group(1)), int(match.group(2))
        await hotspot_tasks.update(task, status="COLLECTING_SEARCH", message="正在收集热点搜索结果", current=current, total=total, progress=min(0.48, 0.1 + 0.38 * current / max(total, 1)))
        return
    match = DETAIL_PROGRESS.search(line)
    if match:
        current, total = int(match.group(1)), int(match.group(2))
        await hotspot_tasks.update(task, status="COLLECTING_DETAILS", message="正在读取热门笔记详情", current=current, total=total, progress=min(0.9, 0.5 + 0.4 * current / max(total, 1)))
        return
    if "[hotspot:done]" in line:
        await hotspot_tasks.update(task, status="ANALYZING", message="正在聚合热门笔记与博主", progress=0.94)


async def run_hotspot_collection(task: HotspotTask) -> None:
    async with account_tasks.runner_lock:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        output_path = OUTPUT_DIR / f"hotspot_{task.topic_id}_{task.task_id}.json"
        try:
            await hotspot_tasks.update(task, status="OPENING_SEARCH", message="正在启动可视浏览器", progress=0.02)
            environment = os.environ.copy()
            environment["REDNOTE_LOGIN_TIMEOUT_SECONDS"] = "300"
            environment["PYTHONIOENCODING"] = "utf-8"
            process = await asyncio.create_subprocess_exec(
                sys.executable, str(PROJECT_ROOT / "collect_hotspot.py"),
                "--topic-id", task.topic_id, "--title", task.title,
                "--search-url", task.search_url, "--output", str(output_path),
                "--max-notes", "20", "--detail-notes", "10",
                cwd=str(PROJECT_ROOT), env=environment,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )
            assert process.stdout is not None
            lines: list[str] = []
            async for raw_line in process.stdout:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if line:
                    lines.append(line)
                    await update_from_line(task, line)
            code = await process.wait()
            if not output_path.is_file():
                raise RuntimeError(f"热点采集器未生成结果（返回码 {code}）：{'；'.join(lines[-3:])}")
            result = json.loads(output_path.read_text(encoding="utf-8"))
            if not result.get("notes"):
                warnings = "；".join(result.get("warnings") or [])
                if "人工操作等待超时" in warnings:
                    await hotspot_tasks.update(task, status="PAUSED_AUTH_REQUIRED", message="登录等待已暂停，请重新发起研究", error=warnings[:500])
                    return
                raise RuntimeError(warnings or "搜索页未采集到热点笔记")
            await hotspot_tasks.update(task, status="ANALYZING", message="正在保存热点研究结果", progress=0.96)
            await asyncio.to_thread(store.save_analysis, task.topic_id, result)
            await hotspot_tasks.update(task, status="DONE", message="热点研究完成", current=len(result["notes"]), total=len(result["notes"]), progress=1.0, result_topic_id=task.topic_id)
        except Exception as exc:
            await hotspot_tasks.update(task, status="FAILED", message="热点研究失败", error=str(exc)[:500])
