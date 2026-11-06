from __future__ import annotations

import json
import unittest
from pathlib import Path

from core.audit import AuditLog
from core.evidence import EvidenceStore
from core.pipeline import Budget, fixture_page_provider, load_brand, load_candidates, run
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
        # 高风险候选读取离线样本；缺失样本触发一次受预算约束的重试。
        self.assertEqual(self.result["summary"]["requests_used"], 5)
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
        records = [json.loads(line) for line in
                   (self.out / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
        roles = {record["agent"] for record in records if record["event"] == "agent_handoff"}
        self.assertEqual(roles, {"retriever", "collector", "judge", "reporter"})

    def test_fixture_mode_is_marked(self):
        for verdict in self.result["verdicts"]:
            self.assertEqual(verdict["run_mode"], "offline_fixture")
            self.assertEqual(verdict["decision_mode"], "degraded")
            self.assertEqual(verdict["disclaimer"], "本报告为技术风险提示，不构成法律定性")

    def test_feedback_retry_recovers_after_first_page_sample_failure(self):
        out = self.tmp / "retry"
        audit = AuditLog(out / "audit.jsonl")
        samples = iter((None, "页面样本恢复后仍无强风险词"))
        result = run(self.brand, [{"domain": "examp1e.com"}], EvidenceStore(out / "evidence"),
                     out, lambda _domain: next(samples), audit)
        verdict = result["verdicts"][0]
        events = [json.loads(line) for line in (out / "audit.jsonl").read_text(
            encoding="utf-8").splitlines()]
        self.assertEqual(verdict["self_loop_rounds"], 1)
        self.assertEqual(verdict["evidence_status"], "complete")
        self.assertEqual(result["summary"]["requests_used"], 2)
        self.assertIn("feedback_retry", [event["event"] for event in events])

    def test_feedback_retry_keeps_conclusion_cautious_when_sample_stays_missing(self):
        out = self.tmp / "retry-missing"
        audit = AuditLog(out / "audit.jsonl")
        result = run(self.brand, [{"domain": "examp1e.com"}], EvidenceStore(out / "evidence"),
                     out, lambda _domain: None, audit)
        verdict = result["verdicts"][0]
        self.assertEqual(verdict["self_loop_rounds"], 1)
        self.assertEqual(verdict["evidence_status"], "incomplete")
        self.assertEqual(verdict["conclusion"], "undetermined")
        self.assertEqual(result["summary"]["requests_used"], 2)

    def test_budget_exhaustion_blocks_retry_without_aborting_scan(self):
        out = self.tmp / "retry-budget"
        audit = AuditLog(out / "audit.jsonl")
        budget = Budget(limit=1)
        result = run(self.brand, [{"domain": "examp1e.com"}], EvidenceStore(out / "evidence"),
                     out, lambda _domain: None, audit, budget=budget)
        verdict = result["verdicts"][0]
        events = [json.loads(line) for line in (out / "audit.jsonl").read_text(
            encoding="utf-8").splitlines()]
        self.assertEqual(verdict["self_loop_rounds"], 0)
        self.assertEqual(verdict["evidence_status"], "incomplete")
        self.assertEqual(result["summary"]["requests_used"], 1)
        self.assertIn("budget_blocked", [event["event"] for event in events])


if __name__ == "__main__":
    unittest.main()
