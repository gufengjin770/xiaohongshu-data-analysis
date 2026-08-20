from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path

from analytics.engine import run_analytics

from .schemas import TaskStatus
from .task_manager import AnalysisTask, TaskManager

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
DETAIL_RE = re.compile(r"\[5/6\].*?(\d+)\s*/\s*(\d+)")
NOTES_RE = re.compile(r"\[3/6\].*?(\d+)\s*/\s*(\d+)")


async def _status_from_line(manager: TaskManager, task: AnalysisTask, line: str) -> None:
    if "[manual]" in line:
        await manager.update(task, status=TaskStatus.WAITING_LOGIN, message="需要登录小红书，请在打开的浏览器中扫码登录")
    elif "[2/6]" in line:
        await manager.update(task, status=TaskStatus.COLLECTING_PROFILE, message="正在获取账号信息", current=0, progress=0.08)
    elif "[3/6]" in line:
        match = NOTES_RE.search(line)
        current, total = (int(match.group(1)), int(match.group(2))) if match else (0, task.max_notes)
        await manager.update(task, status=TaskStatus.COLLECTING_NOTES, message="正在获取作品列表", current=current, total=total, progress=min(0.3, 0.1 + 0.2 * current / max(total, 1)))
    elif "[4/6]" in line:
        await manager.update(task, status=TaskStatus.COLLECTING_DETAILS, message="作品列表获取完成，正在准备详情", current=0, total=task.max_notes, progress=0.3)
    elif "[5/6]" in line:
        match = DETAIL_RE.search(line)
        current, total = (int(match.group(1)), int(match.group(2))) if match else (task.current, task.total)
        await manager.update(task, status=TaskStatus.COLLECTING_DETAILS, message="正在获取作品详情", current=current, total=total, progress=min(0.9, 0.3 + 0.6 * current / max(total, 1)))
    elif "[6/6]" in line:
        await manager.update(task, status=TaskStatus.ANALYZING, message="正在生成账号分析", current=task.total, progress=0.92)


def _newest_result(since_ns: int) -> Path:
    candidates = [path for path in OUTPUT_DIR.glob("profile_*.json") if path.stat().st_mtime_ns >= since_ns]
    if not candidates:
        raise RuntimeError("采集器已结束，但没有找到本轮生成的 profile JSON")
    return max(candidates, key=lambda path: path.stat().st_mtime_ns)


async def run_collection(manager: TaskManager, task: AnalysisTask) -> None:
    async with manager.runner_lock:
        stage = TaskStatus.CHECKING_LOGIN
        try:
            await manager.update(task, status=stage, message="正在检查登录状态", progress=0.02)
            start_ns = max(0, __import__("time").time_ns() - 2_000_000_000)
            environment = os.environ.copy()
            environment["REDNOTE_LOGIN_TIMEOUT_SECONDS"] = "300"
            environment["PYTHONIOENCODING"] = "utf-8"
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                str(PROJECT_ROOT / "collect_rednote.py"),
                task.profile_url,
                "--max-notes", str(task.max_notes),
                "--detail-notes", str(task.max_notes),
                "--capture-json",
                cwd=str(PROJECT_ROOT),
                env=environment,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            assert process.stdout is not None
            async for raw_line in process.stdout:
                line = raw_line.decode("utf-8", errors="replace").strip()
                await _status_from_line(manager, task, line)
                stage = task.status
            code = await process.wait()
            raw_path = _newest_result(start_ns)
            raw_result = json.loads(raw_path.read_text(encoding="utf-8"))
            warnings = raw_result.get("meta", {}).get("warnings") or []
            if not raw_result.get("notes"):
                warning_text = "；".join(str(item) for item in warnings)
                if "人工操作等待超时" in warning_text:
                    await manager.update(task, status=TaskStatus.PAUSED_AUTH_REQUIRED, message="登录等待已暂停，请重新开始分析", error_stage=str(TaskStatus.WAITING_LOGIN), error=warning_text[:500])
                    return
                raise RuntimeError(warning_text or f"本轮未采集到作品（采集器返回码 {code}）")
            stage = TaskStatus.ANALYZING
            await manager.update(task, status=stage, message="正在生成账号分析", progress=0.95)
            dashboard, _ = await asyncio.to_thread(run_analytics, raw_path, OUTPUT_DIR)
            await manager.update(task, status=TaskStatus.DONE, message="分析完成", current=task.total, progress=1, result=dashboard["meta"]["analysis_id"])
        except Exception as exc:
            await manager.update(task, status=TaskStatus.FAILED, message="分析失败", error_stage=str(stage), error=str(exc)[:500])
