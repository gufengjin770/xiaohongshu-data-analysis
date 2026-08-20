from __future__ import annotations

import unittest

from collect_rednote import sanitize_html, sanitize_json


class RedactionTests(unittest.TestCase):
    def test_html_attribute_and_url_values(self) -> None:
        samples = (
            'data-xsec-token="secret-value"',
            "?xsec_token=secret-value&foo=ok",
            '"authorization":"Bearer-secret"',
        )
        for sample in samples:
            with self.subTest(sample=sample):
                result = sanitize_html(sample)
                self.assertNotIn("secret-value", result)
                self.assertIn("[REDACTED]", result)

    def test_nested_json_key_and_embedded_url(self) -> None:
        value = {
            "token": "secret-value",
            "nested": ["https://example.test/?xsec_source=pc_note&foo=ok"],
        }
        result = sanitize_json(value)
        self.assertEqual(result["token"], "[REDACTED]")
        self.assertNotIn("pc_note", result["nested"][0])


if __name__ == "__main__":
    unittest.main()
