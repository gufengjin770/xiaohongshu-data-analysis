from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.content_service import ContentProjectStore
from server.hotboard_service import HotboardStore
from server.idea_service import ContentIdeaStore
from server.main import app
from server.metric_service import MetricSnapshotStore
from server.publication_service import PublicationStore
from server.review_service import ReviewStore


class ReviewApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        path = Path(self.directory.name) / "review-api.db"
        self.topics = HotboardStore(path)
        self.ideas = ContentIdeaStore(path, self.topics)
        self.projects = ContentProjectStore(path, self.ideas)
        self.publications = PublicationStore(path, self.projects, self.ideas)
        self.snapshots = MetricSnapshotStore(path, self.publications)
        self.reviews = ReviewStore(path, self.publications, self.snapshots, self.ideas)
        self.dashboard = {
            "profile": {"user_id": "u1", "nickname": "测试账号", "description": "旅行", "tags": ["旅行"]},
            "notes": [{"note_id": "old", "title": "旧作品", "like_count": 10, "collect_count": 5, "comment_count": 2, "share_count": 1, "interaction_count": 18}],
        }
        idea = self.ideas.create({"title": "API 选题", "asset_readiness": "ready", "differentiation_level": "clear"}, self.dashboard)
        self.project, _ = self.projects.get_or_create_from_idea(idea["id"])
        self.projects.update(self.project["id"], {"title": "API 标题", "body": "API 正文", "status": "ready"})
        self.client = TestClient(app)
        self.patches = [
            patch("server.main.ideas", self.ideas), patch("server.main.projects", self.projects),
            patch("server.main.publications", self.publications), patch("server.main.snapshots", self.snapshots),
            patch("server.main.reviews", self.reviews), patch("server.main.optional_latest_dashboard", return_value=self.dashboard),
            patch("server.review_ai_service.settings", return_value=None),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self) -> None:
        for item in reversed(self.patches):
            item.stop()
        self.directory.cleanup()

    def test_full_manual_review_api_loop(self) -> None:
        response = self.client.post("/api/publications", json={
            "content_project_id": self.project["id"],
            "published_url": "https://www.rednote.com/explore/api-test-note",
            "published_at": "2026-08-19T18:30:00+00:00",
            "notes": "API 测试",
        })
        self.assertEqual(response.status_code, 201)
        publication = response.json()
        self.assertTrue(publication["created"])
        for values in ({"like_count": 20, "collect_count": 10}, {"like_count": 50, "collect_count": 30, "comment_count": 8, "share_count": 5}):
            snapshot = self.client.post(f"/api/publications/{publication['id']}/snapshots", json=values)
            self.assertEqual(snapshot.status_code, 201)
        history = self.client.get(f"/api/publications/{publication['id']}/snapshots").json()["items"]
        self.assertEqual(len(history), 2)
        review = self.client.post(f"/api/publications/{publication['id']}/review")
        self.assertEqual(review.status_code, 200)
        review_data = review.json()
        self.assertTrue(review_data["comparisons"])
        ai_review = self.client.post(f"/api/publications/{publication['id']}/ai-review")
        self.assertEqual(ai_review.status_code, 409)
        self.assertIn("AI 未配置", ai_review.json()["detail"])
        next_idea = self.client.post(f"/api/publications/{publication['id']}/next-idea", json={
            "review_id": review_data["id"], "title": "API 复盘生成选题", "angle": "延续高收藏结构",
        })
        self.assertEqual(next_idea.status_code, 201)
        self.assertEqual(next_idea.json()["source_type"], "review")
        listing = self.client.get("/api/publications").json()
        self.assertEqual(listing["overview"]["published"], 1)
        self.assertEqual(listing["items"][0]["snapshot_count"], 2)


if __name__ == "__main__":
    unittest.main()
