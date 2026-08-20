from __future__ import annotations

import unittest
from datetime import datetime

from analytics.engine import build_dashboard


def raw_note(note_id: str, *, like=10, collect=5, comment=2, share=1, note_type="video", time="1727690400000", hashtags=None, comments=None, title="标题 1！"):
    return {
        "note_id": note_id,
        "canonical_url": f"https://www.rednote.com/n/{note_id}",
        "type": note_type,
        "title": title,
        "detail_status": "success",
        "detail": {
            "description": "正文",
            "hashtags": hashtags or [],
            "publish_time": time,
            "publish_time_source": "network_response",
            "publish_display": "09-30 英国",
            "like_count": like,
            "collect_count": collect,
            "comment_count": comment,
            "share_count": share,
            "comments": comments or [],
        },
    }


class AnalyticsTests(unittest.TestCase):
    def dashboard(self, notes):
        return build_dashboard({"meta": {"platform": "rednote"}, "profile": {"user_id": "u1"}, "notes": notes}, timezone_name="Europe/London")

    def test_missing_interactions_are_zero(self):
        result = self.dashboard([raw_note("a"), raw_note("b", comment=None)])
        first, second = result["notes"]
        self.assertEqual(first["interaction_count"], 18)
        self.assertEqual(second["comment_count"], 0)
        self.assertEqual(second["interaction_count"], 16)
        self.assertEqual(second["interaction_known_count"], 16)
        self.assertEqual(second["data_completeness"], 1.0)
        self.assertEqual(result["overview"]["interaction_total"], 34)

    def test_average_includes_normalized_zero_and_type_grouping(self):
        result = self.dashboard([raw_note("a", comment=4), raw_note("b", comment=None, note_type="normal")])
        self.assertEqual(result["content_types"]["video"]["avg_comment"], 4)
        self.assertEqual(result["content_types"]["image"]["avg_comment"], 0)
        self.assertEqual(result["content_types"]["image"]["count"], 1)

    def test_top_sort_includes_zero_filled_interactions(self):
        result = self.dashboard([raw_note("low", like=1), raw_note("high", like=20), raw_note("missing", share=None)])
        self.assertEqual([item["note_id"] for item in result["top_notes"]], ["high", "missing", "low"])

    def test_time_bucket_and_weekday(self):
        result = self.dashboard([raw_note("a", time="1727690400000")])
        nonempty = [row for row in result["publish_time_analysis"] if row["count"]]
        self.assertEqual(len(nonempty), 1)
        self.assertEqual(sum(row["count"] for row in result["weekday_analysis"]), 1)

    def test_title_features_and_length(self):
        result = self.dashboard([raw_note("a", title="🇬🇧标题 12？Wow！")])
        title = result["title_analysis"]
        self.assertEqual(title["avg_title_length"], len("🇬🇧标题 12？Wow！"))
        self.assertEqual(title["contains_number"]["count"], 1)
        self.assertEqual(title["contains_emoji"]["count"], 1)
        self.assertEqual(title["contains_question"]["count"], 1)
        self.assertEqual(title["contains_english"]["count"], 1)

    def test_hashtag_deduplicates_per_note(self):
        result = self.dashboard([raw_note("a", hashtags=["伦敦", "伦敦"]), raw_note("b", hashtags=["伦敦", "美食"])])
        self.assertEqual(result["hashtag_analysis"][0], {"tag": "伦敦", "count": 2, "ratio": 1.0})

    def test_loaded_comments_are_not_platform_total(self):
        result = self.dashboard([raw_note("a", comment=20, comments=[{"comment_id": "1"}, {"comment_id": "2"}])])
        note = result["notes"][0]
        self.assertEqual(note["comment_count"], 20)
        self.assertEqual(note["loaded_comments_count"], 2)


if __name__ == "__main__":
    unittest.main()
