from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from core.web_evidence import MAX_BYTES, PublicPageFetcher, normalize_url, parse_page, public_addresses


class PublicPageEvidenceTest(unittest.TestCase):
    def test_parser_records_facts_and_removes_script_text(self):
        facts = parse_page('<h1>正文</h1><script>伪造正文</script><style>x</style>'
                           '<form hidden action="https://other.test/post"></form>'
                           '<form action="/local"></form><iframe></iframe><a href="/about">关于</a>',
                           "https://example.com/page")
        self.assertNotIn("伪造正文", facts["text"])
        self.assertEqual(facts["hidden_forms"], 1)
        self.assertEqual(facts["external_forms"], ["https://other.test/post"])
        self.assertEqual(facts["links"], ["https://example.com/about"])
        self.assertEqual(facts["iframe_count"], 1)

    def test_url_normalization_preserves_path_and_rejects_unsafe_syntax(self):
        self.assertEqual(normalize_url("Example.com/a?b=1#secret"), "https://example.com/a?b=1")
        self.assertIn("xn--", normalize_url("https://例子.测试/"))
        for value in ("ftp://example.com", "https://u:p@example.com", "https://example.com:8080",
                      "https://..\\escape.test", "https://example.com/\nheader", "https://a..test"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_url(value)

    @patch("core.web_evidence.socket.getaddrinfo")
    def test_all_dns_addresses_must_be_public(self, resolve):
        for address in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "::1", "::ffff:127.0.0.1"):
            resolve.return_value = [(2, 1, 6, "", (address, 443))]
            with self.subTest(address=address), self.assertRaises(ValueError):
                public_addresses("example.test", 443)
        resolve.return_value = [(2, 1, 6, "", ("93.184.215.14", 443)), (2, 1, 6, "", ("10.0.0.1", 443))]
        with self.assertRaises(ValueError):
            public_addresses("mixed.test", 443)

    def test_robots_disallow_stops_before_fetching_page(self):
        fetcher = PublicPageFetcher()
        with patch.object(fetcher, "_get", return_value=(200, {}, b"User-agent: *\nDisallow: /")) as get:
            with self.assertRaisesRegex(RuntimeError, "robots.txt"):
                fetcher("https://example.com/private")
        get.assert_called_once_with("https://example.com/robots.txt")

    def test_redirect_requires_new_origin_robots_permission(self):
        fetcher = PublicPageFetcher()
        with patch.object(fetcher, "_get", side_effect=[
            (404, {}, b""), (302, {"location": "https://other.test/final"}, b""),
            (200, {}, b"User-agent: *\nDisallow: /"),
        ]) as get:
            with self.assertRaisesRegex(RuntimeError, "robots.txt"):
                fetcher("https://example.com/start")
        self.assertEqual(get.call_args.args[0], "https://other.test/robots.txt")

    def test_success_is_bounded_html_and_binary_is_rejected(self):
        fetcher = PublicPageFetcher()
        with patch.object(fetcher, "_get", side_effect=[
            (404, {}, b""), (200, {"content-type": "text/html; charset=utf-8"}, b"<h1>Hello</h1>"),
        ]):
            self.assertEqual(fetcher("https://example.com")["text"], "Hello")
        with patch.object(fetcher, "_get", side_effect=[
            (404, {}, b""), (200, {"content-type": "application/octet-stream"}, b"binary"),
        ]):
            with self.assertRaisesRegex(RuntimeError, "HTML"):
                fetcher("https://example.com")

    @patch("core.web_evidence.public_addresses", return_value=["93.184.215.14"])
    @patch("core.web_evidence.http.client.HTTPSConnection")
    def test_actual_transport_counts_requests_caps_size_and_pins_ip(self, connection_type, _resolve):
        connection = connection_type.return_value
        response = connection.getresponse.return_value
        response.status = 200
        response.getheaders.return_value = [("Content-Type", "text/html")]
        response.read.return_value = b"<p>Hello</p>"
        fetcher = PublicPageFetcher(limit=1)
        self.assertEqual(fetcher._get("https://example.com/path?a=1")[0], 200)
        self.assertEqual(fetcher.used, 1)
        self.assertEqual(connection.request.call_args.args[:2], ("GET", "/path?a=1"))
        with patch("core.web_evidence.socket.create_connection") as connect:
            connection._create_connection(("attacker.test", 443), 8)
            self.assertEqual(connect.call_args.args[0], ("93.184.215.14", 443))
        with self.assertRaisesRegex(RuntimeError, "预算"):
            fetcher._get("https://example.com")
        response.read.return_value = b"x" * (MAX_BYTES + 1)
        with self.assertRaisesRegex(RuntimeError, "128 KiB"):
            PublicPageFetcher()._get("https://example.com")
        self.assertTrue(connection.close.called)


if __name__ == "__main__":
    unittest.main()
