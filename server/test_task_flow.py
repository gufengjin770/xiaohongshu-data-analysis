from __future__ import annotations

import unittest

from server.collector_service import _status_from_line
from server.schemas import TaskStatus
from server.task_manager import AnalysisTask, TaskManager


class TaskProgressTests(unittest.IsolatedAsyncioTestCase):
    async def test_waiting_login_is_not_failure(self) -> None:
        manager = TaskManager()
        task = AnalysisTask("https://www.rednote.com/user/profile/test-user", 10)
        await _status_from_line(manager, task, "[manual] 页面要求登录；请手动完成")
        self.assertEqual(task.status, TaskStatus.WAITING_LOGIN)
        self.assertIn("扫码登录", task.message)

    async def test_detail_progress(self) -> None:
        manager = TaskManager()
        task = AnalysisTask("https://www.rednote.com/user/profile/test-user", 10)
        await _status_from_line(manager, task, "[5/6] 详情 3/10：abcdef")
        self.assertEqual(task.status, TaskStatus.COLLECTING_DETAILS)
        self.assertEqual((task.current, task.total), (3, 10))
        self.assertAlmostEqual(task.progress, 0.48)


if __name__ == "__main__":
    unittest.main()
