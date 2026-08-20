from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.hotboard_service import HotboardStore
from server.content_service import ContentProjectStore
from server.idea_service import ContentIdeaStore
from server.main import app


class IdeaApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        path = Path(self.directory.name) / "api.db"
        self.topics = HotboardStore(path)
        self.ideas = ContentIdeaStore(path, self.topics)
        self.projects = ContentProjectStore(path, self.ideas)
        batch = self.topics.save_batch({"type": "xiaohongshu", "list": [{"index": 1, "title": "测试旅行热点", "hot_value": "20w"}]}, "2026-01-01T00:00:00+00:00")
        self.topic_id = self.topics.build_response(batch, cached=False)["items"][0]["id"]
        self.dashboard = {"profile": {"user_id": "u1", "nickname": "测试账号", "description": "旅行", "tags": ["旅行"]}, "notes": []}
        self.client = TestClient(app)
        self.store_patch = patch("server.main.ideas", self.ideas)
        self.dashboard_patch = patch("server.main.optional_latest_dashboard", return_value=self.dashboard)
        self.projects_patch = patch("server.main.projects", self.projects)
        self.store_patch.start(); self.dashboard_patch.start(); self.projects_patch.start()

    def tearDown(self) -> None:
        self.projects_patch.stop(); self.dashboard_patch.stop(); self.store_patch.stop(); self.directory.cleanup()

    def test_crud_hotspot_duplicate_and_score_history(self) -> None:
        response = self.client.post("/api/ideas/from-hotspot", json={
            "topic_id": self.topic_id, "title": "旅行热点原创角度", "asset_readiness": "ready",
            "differentiation_level": "clear", "generated_by_ai": True,
        })
        self.assertEqual(response.status_code, 201)
        idea = response.json()
        self.assertTrue(idea["generated_by_ai"])
        self.assertEqual(idea["source_type"], "hotspot")
        duplicate = self.client.post("/api/ideas/from-hotspot", json={"topic_id": self.topic_id, "title": "旅行热点原创角度", "asset_readiness": "unknown"})
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.json()["detail"]["code"], "duplicate_idea")
        updated = self.client.patch(f"/api/ideas/{idea['id']}", json={"status": "creating", "score_overrides": {"opportunity": 12}})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["status"], "creating")
        self.assertEqual(updated.json()["score_sources"]["opportunity"], "manual")
        history = self.client.get(f"/api/ideas/{idea['id']}/history")
        self.assertGreaterEqual(len(history.json()["items"]), 2)
        self.assertEqual(self.client.get("/api/ideas").json()["summary"]["creating"], 1)

    def test_manual_create_preserves_missing_dimensions(self) -> None:
        with patch("server.main.optional_latest_dashboard", return_value=None):
            response = self.client.post("/api/ideas", json={"title": "手动选题", "source_type": "manual", "asset_readiness": "unknown"})
        self.assertEqual(response.status_code, 201)
        scores = response.json()["scores"]
        self.assertIsNone(scores["opportunity"])
        self.assertIsNone(scores["account_match"])

    def test_content_project_api_reuses_and_persists_draft(self) -> None:
        idea = self.client.post("/api/ideas", json={"title": "内容创作测试", "source_type": "manual", "asset_readiness": "unknown"}).json()
        first = self.client.post(f"/api/content-projects/from-idea/{idea['id']}")
        self.assertEqual(first.status_code, 200)
        project = first.json()
        self.assertTrue(project["created"])
        second = self.client.post(f"/api/content-projects/from-idea/{idea['id']}").json()
        self.assertFalse(second["created"])
        self.assertEqual(second["id"], project["id"])
        saved = self.client.patch(f"/api/content-projects/{project['id']}", json={
            "title": "保存后的标题", "body": "保存后的正文", "cover_headline": "封面", "hashtags": ["测试", "创作"],
        })
        self.assertEqual(saved.status_code, 200)
        reloaded = self.client.get(f"/api/content-projects/by-idea/{idea['id']}").json()
        self.assertEqual(reloaded["body"], "保存后的正文")
        self.assertEqual(reloaded["hashtags"], ["测试", "创作"])


if __name__ == "__main__":
    unittest.main()
