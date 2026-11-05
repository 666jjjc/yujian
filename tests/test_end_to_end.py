from __future__ import annotations

import json
import unittest
from pathlib import Path

from core.audit import AuditLog
from core.evidence import EvidenceStore
from core.pipeline import fixture_page_provider, load_brand, load_candidates, run
from core.schema_lite import validate_file
from tests._tmpdir import drop_tmp, make_tmp

ROOT = Path(__file__).resolve().parents[1]

EXPECTED = {
    "examp1e.com": ("suspect", 55, 93, 2),
    "example-download.com": ("suspect", 45, 83, 2),
    "example-shop.cn": ("undetermined", 40, 40, 2),
    "example-soft.com": ("undetermined", 45, 45, 2),
    "unrelated-news.org": ("not_triggered", 0, 0, 1),
    "example.com": ("not_triggered", 0, 0, 1),
}


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tmp()
        self.addCleanup(drop_tmp, self.tmp)
        self.out = self.tmp / "out"
        self.store = EvidenceStore(self.out / "evidence")
        self.audit = AuditLog(self.out / "audit.jsonl")
        self.brand = load_brand(ROOT / "config" / "brand.json")
        self.candidates = load_candidates(ROOT / "fixtures" / "candidates.csv")
        self.result = run(self.brand, self.candidates, self.store, self.out,
                          fixture_page_provider(ROOT / "fixtures" / "pages"), self.audit)

    def test_every_candidate_has_a_verdict(self):
        self.assertEqual(len(self.result["verdicts"]), len(self.candidates))

    def test_expected_conclusions(self):
        for verdict in self.result["verdicts"]:
            conclusion, screen, score, depth = EXPECTED[verdict["target"]]
            scored = next(s for s in self.result["scored"] if s["domain"] == verdict["target"])
            self.assertEqual(scored["screen_score"], screen, verdict["target"])
            self.assertEqual(verdict["heuristic_score"], score, verdict["target"])
            self.assertEqual(verdict["conclusion"], conclusion, verdict["target"])
            self.assertEqual(verdict["depth"], depth, verdict["target"])

    def test_verdicts_match_schema(self):
        for verdict in self.result["verdicts"]:
            errors = validate_file(verdict, "verdict")
            self.assertEqual(errors, [], f"{verdict['target']} 不符合 schema: {errors}")

    def test_request_budget_respected(self):
        # 只有 level>=2 的目标才发请求：4 个
        self.assertEqual(self.result["summary"]["requests_used"], 4)
        self.assertLess(self.result["summary"]["requests_used"],
                        self.result["summary"]["requests_limit"])

    def test_evidence_index_saved(self):
        index = json.loads((self.out / "evidence" / "index.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(index), 6)
        for record in index.values():
            self.assertEqual(validate_file(record, "evidence"), [])

    def test_audit_has_all_event_types(self):
        events = [json.loads(line)["event"]
                  for line in (self.out / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
        for expected in ("tool_call", "score_calc", "verify_result", "verdict"):
            self.assertIn(expected, events)

    def test_fixture_mode_is_marked(self):
        for verdict in self.result["verdicts"]:
            self.assertEqual(verdict["run_mode"], "offline_fixture")
            self.assertEqual(verdict["decision_mode"], "degraded")
            self.assertEqual(verdict["disclaimer"], "本报告为技术风险提示，不构成法律定性")


if __name__ == "__main__":
    unittest.main()
