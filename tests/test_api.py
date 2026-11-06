from __future__ import annotations

import json
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread

from backend.app import ReviewServer, execute_scan, validate_scan_request
from tests._tmpdir import drop_tmp, make_tmp


class ScanApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tmp()
        self.addCleanup(drop_tmp, self.tmp)

    def test_request_validation_normalizes_and_deduplicates_domains(self):
        official, brand, candidates = validate_scan_request({
            "official_domain": " EXAMPLE.COM. ", "brand_label": " Example ",
            "candidates": ["examp1e.com", "EXAMP1E.COM"],
        })
        self.assertEqual(official, "example.com")
        self.assertEqual(brand, "example")
        self.assertEqual([row["domain"] for row in candidates], ["examp1e.com"])

    def test_request_validation_rejects_invalid_input(self):
        with self.assertRaisesRegex(ValueError, "official_domain"):
            validate_scan_request({"official_domain": "example", "candidates": ["other.com"]})
        with self.assertRaisesRegex(ValueError, "non-empty"):
            validate_scan_request({"official_domain": "example.com", "candidates": []})
        with self.assertRaisesRegex(ValueError, "valid ASCII domain"):
            validate_scan_request({"official_domain": "example.com", "candidates": ["bad domain"]})

    def test_execute_scan_returns_auditable_offline_results_and_isolates_runs(self):
        payload = {"official_domain": "example.com", "candidates": ["examp1e.com"]}
        first = execute_scan(payload, self.tmp / "runs")
        second = execute_scan(payload, self.tmp / "runs")
        self.assertNotEqual(first["scan_id"], second["scan_id"])
        self.assertEqual(first["summary"]["run_mode"], "offline_fixture")
        self.assertEqual(first["verdicts"][0]["target"], "examp1e.com")
        self.assertTrue(first["evidence"])
        self.assertIn("verify_result", {event["event"] for event in first["audit"]})
        self.assertTrue((self.tmp / "runs" / first["scan_id"] / "verdicts.json").exists())

    def test_http_server_serves_frontend_and_scan_endpoint(self):
        server = ReviewServer(("127.0.0.1", 0), self.tmp / "runs")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        conn = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        self.addCleanup(conn.close)

        conn.request("GET", "/")
        page = conn.getresponse()
        self.assertEqual(page.status, 200)
        self.assertIn("text/html", page.getheader("Content-Type"))
        self.assertIn("风险研判", page.read().decode("utf-8"))

        body = json.dumps({"official_domain": "example.com", "candidates": ["examp1e.com"]})
        conn.request("POST", "/api/scans", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        result = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertEqual(result["summary"]["candidates"], 1)


if __name__ == "__main__":
    unittest.main()
