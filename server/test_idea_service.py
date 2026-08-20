from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from server.hotboard_service import HotboardStore
from server.idea_service import ContentIdeaStore, DuplicateIdeaError


class IdeaServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.db_path = Path(self.directory.name) / "ideas.db"
        self.topics = HotboardStore(self.db_path)
        self.ideas = ContentIdeaStore(self.db_path, self.topics)
        self.dashboard = {
            "profile": {"user_id": "account-1", "nickname": "旅行小羽", "description": "旅行摄影和实用拍照教程", "tags": ["旅行", "摄影"]},
            "notes": [{"title": "海边旅行拍照技巧", "hashtags": ["旅行", "拍照"]}],
        }

    def tearDown(self) -> None:
        self.directory.cleanup()

    def _hotspot(self) -> str:
        raw = {"type": "xiaohongshu", "list": [{"index": 2, "title": "旅行拍照姿势", "url": "https://www.xiaohongshu.com/search_result?keyword=test", "hot_value": "12w"}]}
        batch = self.topics.save_batch(raw, "2026-01-01T00:00:00+00:00")
        topic_id = self.topics.build_response(batch, cached=False)["items"][0]["id"]
        self.topics.save_analysis(topic_id, {
            "actual_search_notes": 10, "actual_detail_notes": 3,
            "notes": [
                {"note_id": "1", "collect_count": 1200, "comment_count": 80},
                {"note_id": "2", "collect_count": 800, "comment_count": 120},
                {"note_id": "3", "collect_count": 1600, "comment_count": 100},
            ],
            "authors": [{"author_key": "a", "note_count": 1}],
        })
        return topic_id

    def test_hotspot_idea_uses_real_context_and_history(self) -> None:
        topic_id = self._hotspot()
        idea = self.ideas.create({
            "title": "AI 旅行拍照实测", "angle": "实测而非搬运姿势", "asset_readiness": "partial",
            "differentiation_level": "clear", "status": "idea", "priority": "normal", "outline": [],
        }, self.dashboard, topic_id=topic_id)
        self.assertEqual(idea["source_type"], "hotspot")
        self.assertEqual(idea["account_id"], "account-1")
        self.assertEqual(idea["scores"]["asset_readiness"], 15)
        self.assertEqual(idea["scores"]["differentiation"], 20)
        self.assertEqual(idea["score_completeness"], 1)
        self.assertEqual(len(self.ideas.history(idea["id"])), 1)
        with self.assertRaises(DuplicateIdeaError):
            self.ideas.create({"title": "AI 旅行拍照实测", "asset_readiness": "unknown", "outline": []}, self.dashboard, topic_id=topic_id)

    def test_manual_idea_keeps_unknown_scores_null(self) -> None:
        idea = self.ideas.create({
            "title": "手动灵感", "primary_category": "生活方式", "secondary_categories": [], "outline": [],
            "asset_readiness": "unknown", "differentiation_level": "unknown", "status": "idea", "priority": "normal",
        }, None)
        self.assertIsNone(idea["scores"]["opportunity"])
        self.assertIsNone(idea["scores"]["user_demand"])
        self.assertIsNone(idea["scores"]["account_match"])
        self.assertIsNone(idea["scores"]["differentiation"])
        self.assertEqual(idea["scores"]["asset_readiness"], 10)
        self.assertEqual(idea["score_completeness"], 0.2)
        self.assertEqual(idea["recommendation"], "pending_data")

    def test_manual_override_is_traceable_and_off_board_is_visible(self) -> None:
        topic_id = self._hotspot()
        idea = self.ideas.create({"title": "时效测试", "asset_readiness": "minor", "outline": []}, self.dashboard, topic_id=topic_id)
        updated = self.ideas.update(idea["id"], {"score_overrides": {"opportunity": 9}}, self.dashboard)
        self.assertEqual(updated["scores"]["opportunity"], 9)
        self.assertEqual(updated["score_reason"]["opportunity"]["source"], "manual")
        self.assertGreaterEqual(len(self.ideas.history(idea["id"])), 2)
        self.topics.save_batch({"type": "xiaohongshu", "list": [{"index": 1, "title": "另一个热点", "hot_value": "1w"}]}, "2026-01-01T01:00:00+00:00")
        current = self.ideas.get(idea["id"])
        self.assertEqual(current["hotspot_alert"], "off_board")


if __name__ == "__main__":
    unittest.main()
