from __future__ import annotations

import unittest

from utils import (
    canonicalize_url,
    extract_note_id,
    extract_user_id,
    find_network_value,
    json_matched_keys,
    normalize_profile_url,
    parse_count,
    redact_url,
    split_publish_display,
    unique_nonempty,
)


class CountParsingTests(unittest.TestCase):
    def test_supported_counts(self) -> None:
        cases = {
            "123": 123,
            "1.2万": 12_000,
            "3万": 30_000,
            "1.5w": 15_000,
            "2.5K": 2_500,
            "共 6 条评论": 6,
            "赞": None,
            "10+": None,
            "": None,
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(parse_count(raw), expected)


class UrlTests(unittest.TestCase):
    def setUp(self) -> None:
        self.url = (
            "https://www.rednote.com/user/profile/62ae880d000000001b027cd4/"
            "6a6a27c9000000000100228c?xsec_token=secret&foo=ok&sign=abc"
        )

    def test_ids(self) -> None:
        self.assertEqual(extract_user_id(self.url), "62ae880d000000001b027cd4")
        self.assertEqual(extract_note_id(self.url), "6a6a27c9000000000100228c")
        self.assertEqual(extract_note_id("https://www.rednote.com/search_result/n789?xsec_token=x"), "n789")

    def test_canonical_url_drops_query(self) -> None:
        self.assertEqual(
            canonicalize_url(self.url),
            "https://www.rednote.com/user/profile/62ae880d000000001b027cd4/6a6a27c9000000000100228c",
        )

    def test_xiaohongshu_profile_maps_to_rednote(self) -> None:
        source = "https://www.xiaohongshu.com/user/profile/5ae3b4d34eacab5642b53d32?foo=bar"
        self.assertEqual(
            normalize_profile_url(source),
            "https://www.rednote.com/user/profile/5ae3b4d34eacab5642b53d32?foo=bar",
        )
        rednote = "https://www.rednote.com/user/profile/5ae3b4d34eacab5642b53d32"
        self.assertEqual(normalize_profile_url(rednote), rednote)

    def test_redaction_retains_non_sensitive_query(self) -> None:
        redacted = redact_url(self.url)
        self.assertIn("xsec_token=[REDACTED]", redacted)
        self.assertIn("sign=[REDACTED]", redacted)
        self.assertIn("foo=ok", redacted)
        self.assertNotIn("secret", redacted)


class StructuredDataTests(unittest.TestCase):
    def test_network_value_requires_matching_note(self) -> None:
        payload = {
            "data": [
                {"note_id": "other", "share_count": 99},
                {
                    "note_id": "target",
                    "interact_info": {"share_count": 12},
                    "timestamp": 123456,
                },
            ]
        }
        self.assertEqual(find_network_value(payload, "target", ("share_count",)), 12)
        self.assertEqual(find_network_value(payload, "target", ("timestamp",)), 123456)
        self.assertIsNone(find_network_value(payload, "missing", ("share_count",)))
        self.assertIn("share_count", json_matched_keys(payload, "target"))

    def test_display_and_unique_values(self) -> None:
        self.assertEqual(split_publish_display("07-30  英国"), ("07-30 英国", "英国"))
        self.assertEqual(unique_nonempty(["#a", "", "#a", "#b"]), ["#a", "#b"])


if __name__ == "__main__":
    unittest.main()
