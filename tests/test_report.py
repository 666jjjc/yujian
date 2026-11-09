from __future__ import annotations

import json
import unittest

from backend.app import execute_scan
from tests._tmpdir import drop_tmp, make_tmp


class ProfessionalReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tmp()
        self.addCleanup(drop_tmp, self.tmp)

    def test_risky_fixture_generates_six_clear_assessment_dimensions(self):
        result = execute_scan({
            "official_domain": "example.com",
            "brand_label": "example",
            "candidates": ["example-download.com"],
        }, self.tmp / "runs")
        dimensions = {item["key"]: item for item in result["assessment"]}
        self.assertEqual(len(dimensions), 6)
        self.assertEqual(dimensions["functionality"]["value"], "强")
        self.assertEqual(dimensions["advertising"]["value"], "是，高风险")
        self.assertEqual(dimensions["identity"]["value"], "存在异常")
        self.assertEqual(dimensions["download"]["value"], "高")
        report_path = self.tmp / "runs" / result["scan_id"] / "report.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["target"], "example-download.com")
        self.assertTrue(report["recommendations"])
        self.assertTrue(report["evidence"])
        self.assertTrue(report["audit"])

    def test_missing_page_evidence_is_reported_as_unverified(self):
        result = execute_scan({"candidates": ["unknown-site.test"]}, self.tmp / "runs")
        dimensions = {item["key"]: item for item in result["assessment"]}
        self.assertEqual(dimensions["functionality"]["value"], "未验证")
        self.assertEqual(dimensions["advertising"]["value"], "未验证")
        self.assertEqual(dimensions["identity"]["value"], "未建立官方基准")
        self.assertEqual(dimensions["evidence"]["value"], "不完整")


if __name__ == "__main__":
    unittest.main()
