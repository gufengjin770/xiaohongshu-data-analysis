from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from server.content_service import ContentProjectStore
from server.home_service import build_home_dashboard
from server.hotboard_service import HotboardStore
from server.idea_service import ContentIdeaStore
from server.metric_service import MetricSnapshotStore
from server.publication_service import PublicationStore
from server.review_service import ReviewStore


class ReviewLoopTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        path = Path(self.directory.name) / "review.db"
        self.topics = HotboardStore(path)
        self.ideas = ContentIdeaStore(path, self.topics)
        self.projects = ContentProjectStore(path, self.ideas)
        self.publications = PublicationStore(path, self.projects, self.ideas)
        self.snapshots = MetricSnapshotStore(path, self.publications)
        self.reviews = ReviewStore(path, self.publications, self.snapshots, self.ideas)
        self.dashboard = {
            "profile": {"user_id": "u1", "nickname": "旅行账号", "description": "旅行拍照", "tags": ["旅行"]},
            "notes": [
                {
                    "note_id": f"baseline-{index}", "title": f"近期作品 {index}", "publish_time": f"2026-08-{index + 1:02d}T12:00:00+00:00",
                    "like_count": 80 + index, "collect_count": 30 + index, "comment_count": 20 + index,
                    "share_count": 10 + index, "interaction_count": 140 + index * 4,
                }
                for index in range(10)
            ],
        }
        self.idea = self.ideas.create({
            "title": "旅行姿势实测", "primary_category": "旅行", "target_audience": "旅行用户",
            "asset_readiness": "partial", "differentiation_level": "clear",
        }, self.dashboard)
        self.project, _ = self.projects.get_or_create_from_idea(self.idea["id"])
        self.projects.update(self.project["id"], {"title": "5个旅行姿势", "body": "真实正文", "status": "ready"})

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_publication_snapshot_review_and_next_idea_loop(self) -> None:
        publication, created = self.publications.create(
            self.project["id"], "https://www.xiaohongshu.com/explore/test-note-id", "2026-08-19T18:30:00+00:00", "测试发布",
        )
        self.assertTrue(created)
        self.assertEqual(self.projects.get(self.project["id"])["status"], "published")
        self.assertEqual(self.ideas.get(self.idea["id"])["status"], "published")
        first = self.snapshots.append(publication["id"], {
            "like_count": 100, "collect_count": 40, "comment_count": 15, "share_count": None,
        }, source="manual", collected_at="2026-08-20T12:00:00+00:00")
        second = self.snapshots.append(publication["id"], {
            "like_count": 260, "collect_count": 130, "comment_count": 18, "share_count": 50,
        }, source="manual", collected_at="2026-08-21T12:00:00+00:00")
        history = self.snapshots.list(publication["id"])
        self.assertEqual([item["id"] for item in history], [first["id"], second["id"]])
        self.assertEqual(first["engagement_completeness"], 0.75)
        self.assertEqual(second["total_engagement"], 458)
        home = build_home_dashboard(
            self.dashboard, idea_store=self.ideas, project_store=self.projects,
            topic_store=self.topics, publication_store=self.publications,
        )
        self.assertEqual(home["overview"]["pending_review"], 1)
        self.assertTrue(any(item["type"] == "review" for item in home["today_priorities"]))

        review = self.reviews.create_rule(publication["id"], self.dashboard)
        self.assertGreaterEqual(review["replicate_score"], 4)
        self.assertEqual(review["comparisons"]["total_engagement"]["rank"], 1)
        self.assertTrue(review["evidence"])
        cached = self.reviews.create_rule(publication["id"], self.dashboard)
        self.assertEqual(cached["id"], review["id"])

        next_idea = self.reviews.create_next_idea(publication["id"], review["id"], {
            "title": "旅行修图也能照做的5步清单", "angle": "延续高收藏清单结构",
        }, self.dashboard)
        self.assertEqual(next_idea["source_type"], "review")
        self.assertEqual(next_idea["source_review_id"], review["id"])
        self.assertEqual(next_idea["source_publication_id"], publication["id"])
        self.assertEqual(next_idea["parent_idea_id"], self.idea["id"])
        self.assertTrue(any(item["id"] == next_idea["id"] for item in self.ideas.list()["items"]))


if __name__ == "__main__":
    unittest.main()
