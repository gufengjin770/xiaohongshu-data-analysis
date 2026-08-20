from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from server.ai_service import HotspotAIResult, build_input, input_hash, public_ai_status


class AIServiceTests(unittest.TestCase):
    def test_public_status_never_exposes_key(self) -> None:
        with patch.dict(os.environ, {"AI_PROVIDER": "openai", "AI_API_KEY": "secret-key", "AI_MODEL": "gpt-test"}, clear=True):
            status = public_ai_status()
        self.assertTrue(status["configured"])
        self.assertEqual(status["provider"], "openai")
        self.assertEqual(status["model"], "gpt-test")
        self.assertNotIn("api_key", status)
        self.assertNotIn("secret-key", str(status))

    def test_input_is_minimal_and_hash_is_stable(self) -> None:
        topic = {
            "title": "测试热点", "url": "https://example.invalid/signed?token=secret", "category": "生活方式",
            "trend": {"current_rank": 3, "current_hot_value_raw": "8w", "status": "rising"},
        }
        analysis = {"notes": [{
            "detail_status": "success", "title": "样本", "description": "正文", "hashtags": ["生活"],
            "like_count": 10, "collect_count": 2, "comment_count": 1, "type": "image",
            "canonical_url": "https://example.invalid/note?token=secret", "author_name": "作者",
        }, {"detail_status": "list_only", "title": "不应发送"}]}
        dashboard = {"profile": {"nickname": "我的账号", "description": "简介", "tags": ["记录"]}, "notes": []}
        payload = build_input(topic, analysis, dashboard)
        serialized = str(payload)
        self.assertEqual(len(payload["notes"]), 1)
        self.assertNotIn("token", serialized)
        self.assertNotIn("canonical_url", serialized)
        self.assertEqual(input_hash(payload), input_hash(payload))

    def test_structured_result_requires_exactly_five_ideas(self) -> None:
        payload = {
            "hotspot": {
                "hotspot_summary": "总结", "why_it_is_working": [], "popular_content_patterns": [],
                "title_patterns": [], "hook_patterns": [], "common_hashtags": [], "content_formats": [],
                "saturation": "medium", "opportunity_gaps": [],
            },
            "account_match": None,
            "content_ideas": [],
        }
        with self.assertRaises(ValidationError):
            HotspotAIResult.model_validate(payload)


if __name__ == "__main__":
    unittest.main()
