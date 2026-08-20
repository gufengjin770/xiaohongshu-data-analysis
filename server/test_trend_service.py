from __future__ import annotations

import unittest

from server.trend_service import calculate_trend, trend_status


class TrendServiceTests(unittest.TestCase):
    def test_rank_change_direction_and_percent(self) -> None:
        trend = calculate_trend([
            {"rank": 4, "hot_value": "869w", "hot_value_numeric": 8_690_000, "fetched_at": "2026-01-01T13:00:00+00:00"},
            {"rank": 9, "hot_value": "720w", "hot_value_numeric": 7_200_000, "fetched_at": "2026-01-01T12:00:00+00:00"},
        ])
        self.assertEqual(trend["rank_change"], 5)
        self.assertEqual(trend["hot_change_percent"], 20.69)
        self.assertEqual(trend["one_hour_change_percent"], 20.69)
        self.assertEqual(trend["status"], "fast_rising")

    def test_one_hour_requires_45_to_75_minutes(self) -> None:
        trend = calculate_trend([
            {"rank": 1, "hot_value_numeric": 100, "fetched_at": "2026-01-01T13:00:00+00:00"},
            {"rank": 1, "hot_value_numeric": 90, "fetched_at": "2026-01-01T12:10:00+00:00"},
            {"rank": 2, "hot_value_numeric": 50, "fetched_at": "2026-01-01T10:00:00+00:00"},
        ])
        self.assertEqual(trend["one_hour_change_percent"], 11.11)

    def test_transparent_status_rules(self) -> None:
        self.assertEqual(trend_status(None, None, 1), "new")
        self.assertEqual(trend_status(2, 0, 2), "rising")
        self.assertEqual(trend_status(0, 1, 3), "stable")
        self.assertEqual(trend_status(-2, -6, 3), "falling")


if __name__ == "__main__":
    unittest.main()
