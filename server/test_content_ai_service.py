from __future__ import annotations

import json
import unittest

from pydantic import ValidationError

from server.content_ai_service import CoversResult, HashtagsResult, SYSTEM_PROMPT, TitlesResult, build_content_context


class ContentAIServiceTests(unittest.TestCase):
    def test_generation_shapes_enforce_product_counts(self) -> None:
        title = {"text": "标题", "style": "实测", "reason": "具体"}
        cover = {"headline": "主标题", "subheadline": "副标题", "visual_note": "视觉建议"}
        tag = {"tag": "旅行拍照", "category": "核心主题"}
        self.assertEqual(len(TitlesResult(titles=[title] * 5).titles), 5)
        self.assertEqual(len(CoversResult(cover_texts=[cover] * 3).cover_texts), 3)
        self.assertEqual(len(HashtagsResult(hashtags=[tag] * 5).hashtags), 5)
        with self.assertRaises(ValidationError):
            TitlesResult(titles=[title] * 4)
        with self.assertRaises(ValidationError):
            CoversResult(cover_texts=[cover] * 2)
        with self.assertRaises(ValidationError):
            HashtagsResult(hashtags=[tag] * 4)

    def test_context_is_compact_and_excludes_full_note_text(self) -> None:
        project = {
            "title": "当前标题", "body": "当前正文", "title_style": "实测",
            "idea": {"title": "选题", "source_topic_id": None, "outline": []},
        }
        dashboard = {
            "profile": {"nickname": "测试账号", "description": "简介", "tags": ["旅行"]},
            "notes": [{"title": "近期标题", "desc": "不应发送的完整笔记正文"}],
        }
        context = build_content_context(project, dashboard, "body")
        serialized = json.dumps(context, ensure_ascii=False)
        self.assertIn("近期标题", serialized)
        self.assertNotIn("不应发送的完整笔记正文", serialized)

    def test_prompt_forbids_copying_and_fabricated_experience(self) -> None:
        self.assertIn("禁止复制", SYSTEM_PROMPT)
        self.assertIn("禁止只做同义词替换", SYSTEM_PROMPT)
        self.assertIn("不得捏造", SYSTEM_PROMPT)
        self.assertIn("【请补充真实经历】", SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
