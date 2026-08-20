from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from server.content_service import ContentProjectStore
from server.home_service import build_home_dashboard
from server.hotboard_service import HotboardStore
from server.idea_service import ContentIdeaStore


class ContentProjectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        path = Path(self.directory.name) / "content.db"
        self.topics = HotboardStore(path)
        self.ideas = ContentIdeaStore(path, self.topics)
        self.projects = ContentProjectStore(path, self.ideas)
        self.dashboard = {
            "profile": {"user_id": "account-1", "nickname": "测试账号", "description": "旅行", "tags": ["旅行"]},
            "meta": {"generated_at": "2026-01-01T00:00:00+00:00", "sample_note_count": 10},
            "overview": {"interaction_total": 123}, "notes": [],
        }
        self.idea = self.ideas.create({
            "title": "真实旅行选题", "primary_category": "旅行", "secondary_categories": [],
            "target_audience": "旅行用户", "user_pain_point": "不会拍照", "core_value": "实用动作",
            "angle": "普通人实测", "hook": "不会摆姿势的人有救了", "outline": ["痛点", "实测", "总结"],
            "asset_readiness": "partial", "differentiation_level": "clear", "status": "idea", "priority": "normal",
        }, self.dashboard)

    def tearDown(self) -> None:
        self.directory.cleanup()

    def test_one_project_per_idea_and_persistent_manual_draft(self) -> None:
        project, created = self.projects.get_or_create_from_idea(self.idea["id"])
        self.assertTrue(created)
        self.assertEqual(self.ideas.get(self.idea["id"])["status"], "creating")
        same, created_again = self.projects.get_or_create_from_idea(self.idea["id"])
        self.assertFalse(created_again)
        self.assertEqual(same["id"], project["id"])
        updated = self.projects.update(project["id"], {
            "title": "手动标题", "body": "手动正文", "cover_headline": "封面主标题",
            "cover_subheadline": "副标题", "hashtags": ["旅行拍照", "拍照姿势"],
        })
        self.assertEqual(updated["status"], "editing")
        reloaded = self.projects.get(project["id"])
        self.assertEqual(reloaded["body"], "手动正文")
        self.assertEqual(reloaded["hashtags"], ["旅行拍照", "拍照姿势"])
        self.assertEqual(reloaded["content_completeness"], 1)

    def test_ready_requires_title_and_body_and_syncs_idea(self) -> None:
        project, _ = self.projects.get_or_create_from_idea(self.idea["id"])
        self.projects.update(project["id"], {"title": "", "body": ""})
        with self.assertRaises(ValueError):
            self.projects.update(project["id"], {"status": "ready"})
        ready = self.projects.update(project["id"], {"title": "标题", "body": "正文", "status": "ready"})
        self.assertEqual(ready["status"], "ready")
        self.assertEqual(self.ideas.get(self.idea["id"])["status"], "ready")

    def test_home_uses_real_account_hotboard_ideas_and_projects(self) -> None:
        raw = {"type": "xiaohongshu", "list": [{"index": 1, "title": "旅行拍照上升热点", "hot_value": "20w"}]}
        first = self.topics.save_batch(raw, "2026-01-01T00:00:00+00:00")
        topic_id = self.topics.build_response(first, cached=False)["items"][0]["id"]
        raw["list"][0]["hot_value"] = "30w"
        self.topics.save_batch(raw, "2026-01-01T00:10:00+00:00")
        self.projects.get_or_create_from_idea(self.idea["id"])
        home = build_home_dashboard(self.dashboard, idea_store=self.ideas, project_store=self.projects, topic_store=self.topics)
        self.assertEqual(home["account"]["nickname"], "测试账号")
        self.assertEqual(home["overview"]["creating"], 1)
        self.assertEqual(home["trending_hotspots"][0]["id"], topic_id)
        self.assertTrue(any(item["type"] == "project" for item in home["today_priorities"]))


if __name__ == "__main__":
    unittest.main()
