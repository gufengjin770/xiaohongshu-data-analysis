from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from server.main import app
from server.main import _latest_valid_raw


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_health(self) -> None:
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_latest_and_note_detail(self) -> None:
        response = self.client.get("/api/dashboard/latest")
        self.assertEqual(response.status_code, 200)
        dashboard = response.json()
        self.assertGreater(len(dashboard["notes"]), 0)
        self.assertEqual(len(dashboard["notes"]), dashboard["meta"]["sample_note_count"])
        note = dashboard["notes"][0]
        detail = self.client.get(f"/api/notes/{note['note_id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["note_id"], note["note_id"])

    def test_failed_raw_does_not_replace_latest_valid_collection(self) -> None:
        raw = _latest_valid_raw()
        self.assertIsNotNone(raw)
        self.assertNotIn("20260817_113832", raw.name)

    def test_analysis_validation(self) -> None:
        invalid = self.client.post("/api/analysis", json={"profile_url": "https://example.com/user", "max_notes": 15})
        self.assertEqual(invalid.status_code, 422)

    def test_analysis_creates_pollable_background_task(self) -> None:
        with patch("server.main.run_collection", new_callable=AsyncMock):
            response = self.client.post("/api/analysis", json={
                "profile_url": "https://www.rednote.com/user/profile/test-user",
                "max_notes": 10,
            })
        self.assertEqual(response.status_code, 202)
        task = response.json()
        self.assertEqual(task["status"], "PENDING")
        self.assertNotIn("profile_url", task)
        self.assertEqual(self.client.get(f"/api/tasks/{task['task_id']}").status_code, 200)


if __name__ == "__main__":
    unittest.main()
