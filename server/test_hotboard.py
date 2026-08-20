from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from server.hotboard_service import HotboardStore, classify_topic, parse_hot_value


class HotboardTests(unittest.TestCase):
    def test_hot_value_preserves_unit_semantics(self) -> None:
        self.assertEqual(parse_hot_value("920.8w"), 9_208_000)
        self.assertEqual(parse_hot_value("3万"), 30_000)
        self.assertIsNone(parse_hot_value(None))

    def test_transparent_rule_category(self) -> None:
        category, _, keywords = classify_topic("旅行拍照姿势美美出片")
        self.assertEqual(category, "旅行")
        self.assertIn("旅行", keywords)

    def test_real_snapshots_drive_trend(self) -> None:
        raw = {"type": "xiaohongshu", "update_time": "2026-01-01T00:00:00Z", "list": [
            {"index": 2, "title": "旅行拍照", "url": "https://www.xiaohongshu.com/search_result?keyword=x", "hot_value": "10w", "extra": {"type": "热"}},
        ]}
        with tempfile.TemporaryDirectory() as directory:
            store = HotboardStore(Path(directory) / "test.db")
            first = store.save_batch(raw, "2026-01-01T00:01:00+00:00")
            first_trend = store.build_response(first, cached=False)["items"][0]["trend"]
            self.assertEqual(first_trend["status"], "new")
            self.assertEqual(first_trend["snapshot_count"], 1)
            self.assertIsNone(first_trend["rank_change"])
            raw["list"][0]["index"] = 1
            second = store.save_batch(raw, "2026-01-01T00:10:00+00:00")
            response = store.build_response(second, cached=False)
            trend = response["items"][0]["trend"]
            self.assertEqual(trend["status"], "stable")
            self.assertEqual(trend["rank_change"], 1)
            self.assertEqual(trend["hot_change_percent"], 0.0)

    def test_ai_analysis_cache_is_keyed_by_current_input(self) -> None:
        raw = {"type": "xiaohongshu", "list": [{"index": 1, "title": "测试热点", "hot_value": "1w"}]}
        with tempfile.TemporaryDirectory() as directory:
            store = HotboardStore(Path(directory) / "test.db")
            batch_id = store.save_batch(raw, "2026-01-01T00:00:00+00:00")
            topic_id = store.build_response(batch_id, cached=False)["items"][0]["id"]
            stored = store.save_ai_analysis(
                topic_id, provider="openai", model="test-model", input_hash="input-v1",
                account_name=None, result={"content_ideas": [1, 2, 3, 4, 5]},
            )
            self.assertEqual(stored["input_hash"], "input-v1")
            self.assertEqual(store.get_ai_analysis(topic_id, "input-v1")["result"]["content_ideas"], [1, 2, 3, 4, 5])
            self.assertIsNone(store.get_ai_analysis(topic_id, "different-input"))


if __name__ == "__main__":
    unittest.main()
