from __future__ import annotations

import json
import unittest

from pydantic import ValidationError

from server.review_ai_service import AIReviewResult, SYSTEM_PROMPT, build_review_context


class ReviewAIServiceTests(unittest.TestCase):
    def test_structured_review_and_evidence_prompt(self) -> None:
        payload = {
            "summary": "数据总结", "replicate_recommendation": "observe",
            "strengths": [{"finding": "收藏较好", "evidence": "收藏排名 #2"}],
            "weaknesses": [], "possible_success_factors": ["清单结构"],
            "uncertain_factors": ["没有曝光数据"], "next_actions": ["继续积累快照"],
            "next_idea": {"title": "下一篇", "angle": "新场景", "reason": "延续收藏价值"},
        }
        self.assertEqual(AIReviewResult.model_validate(payload).replicate_recommendation, "observe")
        with self.assertRaises(ValidationError):
            AIReviewResult.model_validate({**payload, "replicate_recommendation": "certain_success"})
        self.assertIn("不得编造曝光", SYSTEM_PROMPT)
        self.assertIn("相关性不能描述成因果", SYSTEM_PROMPT)

    def test_context_uses_compact_recent_summary(self) -> None:
        publication = {
            "published_at": "2026-08-19T00:00:00+00:00", "observed_content_type": "image",
            "project": {"title": "标题", "body": "正文", "hashtags": ["旅行"]},
            "idea": {"title": "选题", "source_topic_id": None, "scores": {}, "total_score": 71},
        }
        dashboard = {
            "profile": {"nickname": "账号", "description": "简介", "tags": ["旅行"]},
            "notes": [{"title": "近期标题", "description": "不应传入的完整正文", "like_count": 10}],
        }
        context = build_review_context(publication, {"evidence": [], "comparisons": {}}, dashboard, [])
        serialized = json.dumps(context, ensure_ascii=False)
        self.assertIn("近期标题", serialized)
        self.assertNotIn("不应传入的完整正文", serialized)


if __name__ == "__main__":
    unittest.main()
