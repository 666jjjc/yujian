from __future__ import annotations

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from threading import Barrier, Thread
from unittest.mock import patch

from backend.app import ReviewServer
from backend.app import Handler
from core.court_models import validate_model_output
from core.evidence import EvidenceStore
from core.hearing import execute_hearing, validate_hearing_request
from core.schema_lite import load_schema, validate
from core.verifier import verify_chain
from tests._tmpdir import drop_tmp, make_tmp

PAGES = Path(__file__).resolve().parents[1] / "fixtures" / "pages"
CONFIG = {"agent_enabled": True, "api_key": "court-test-secret",
          "api_base_url": "https://models.example.test/v1", "model": "court-test-model"}


def valid_model(role, context, _config):
    if role == "moderator":
        tool = "inspect_footer" if "inspect_footer" in context["allowed_tools"] else "none"
        return {"summary": "核对页面末尾的身份声明", "action": "supplement" if tool != "none" else "conclude",
                "tool": tool, "reason": "区分资料索引与官方身份声明"}
    if role == "judge":
        return {"summary": "按已验证线索保留人工复核边界",
                "conclusion": context["guardrail"]["conclusion"], "evidence_refs": []}
    item = context["evidence"][0]
    return {"summary": "已核对所给原始材料，保留风险线索解释",
            "assessment": "suspicious", "citations": [
                {"evidence_ref": item["id"], "quote": item["content"][:35]}]}


class CourtOrchestrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tmp()
        self.addCleanup(drop_tmp, self.tmp)

    def run_hearing(self, payload=None, **kwargs):
        return execute_hearing(payload or {"url": "court-demo.test", "official_domain": "example.com"},
                               self.tmp / "runs", PAGES, **kwargs)

    def test_rule_hearing_emits_six_roles_and_persists_identical_events(self):
        events = []
        result = self.run_hearing(progress=events.append)
        self.assertEqual(set(event["agent"] for event in events),
                         {"url", "html", "semantic", "brand", "moderator", "judge"})
        self.assertEqual([event["seq"] for event in events], list(range(1, len(events) + 1)))
        self.assertEqual(events[-1]["type"], "verdict")
        self.assertEqual(result["events"], events)
        saved = json.loads((self.tmp / "runs" / result["hearing_id"] / "hearing.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, result)
        self.assertEqual(validate(result["chain"], load_schema("verdict")), [])
        self.assertEqual(result["requests_used"], 0)
        self.assertEqual(result["decision_mode"], "degraded")
        self.assertTrue(all(item["source"] == "rule" for item in result["findings"]))

    def test_disagreement_executes_supplement_before_second_round(self):
        result = self.run_hearing()
        self.assertEqual(len(result["supplements"]), 1)
        supplement = result["supplements"][0]
        self.assertEqual(supplement["tool"], "inspect_links")
        index = {item["id"]: item for item in result["evidence"]}
        self.assertIn("external_forms", index[supplement["evidence_ref"]]["content"])
        self.assertTrue(all(finding["round"] == 2 for finding in result["findings"]))
        self.assertEqual(result["chain"]["self_loop_rounds"], 1)
        events = result["events"]
        supplemented = next(event["seq"] for event in events if supplement["evidence_ref"] in event.get("evidence_refs", []))
        second_round = min(event["seq"] for event in events if event["round"] == 2)
        self.assertLess(supplemented, second_round)

    def test_plain_text_does_not_invent_html_findings(self):
        result = self.run_hearing({"url": "examp1e.com", "official_domain": "example.com"})
        html = next(item for item in result["findings"] if item["agent"] == "html")
        self.assertEqual(html["assessment"], "insufficient")
        self.assertFalse(html["evidence_refs"])
        self.assertFalse(result["supplements"])

    def test_unknown_sample_abstains_and_missing_brand_stays_unverified(self):
        result = self.run_hearing({"url": "https://unknown.test/path"})
        self.assertEqual(result["verdict"]["conclusion"], "undetermined")
        self.assertEqual(result["verdict"]["evidence_status"], "incomplete")
        self.assertTrue(result["fetch_error"])
        brand = next(item for item in result["findings"] if item["agent"] == "brand")
        self.assertEqual(brand["status"], "未验证")

    def test_model_moderator_choice_controls_real_tool_and_feedback(self):
        calls = []

        def record(role, context, config):
            calls.append((role, context))
            return valid_model(role, context, config)

        result = self.run_hearing({"url": "court-demo.test", "official_domain": "example.com", **CONFIG}, model_call=record)
        self.assertEqual(result["supplements"][0]["tool"], "inspect_footer")
        self.assertEqual(result["decision_mode"], "online")
        self.assertTrue(all(item["source"] == "model" for item in result["findings"]))
        for role in ("url", "html", "semantic", "brand"):
            second = next(context for agent, context in calls if agent == role and context["round"] == 2)
            self.assertEqual(second["moderator_feedback"][0]["tool"], "inspect_footer")
        self.assertEqual({role for role, _ in calls}, {"url", "html", "semantic", "brand", "moderator", "judge"})
        self.assertNotIn(CONFIG["api_key"], json.dumps(result))
        self.assertNotIn(CONFIG["api_key"], (self.tmp / "runs" / result["hearing_id"] / "audit.jsonl").read_text(encoding="utf-8"))

    def test_specialists_execute_concurrently(self):
        barrier = Barrier(4, timeout=3)

        def parallel_model(role, context, config):
            if role in ("url", "html", "semantic", "brand") and context["round"] == 1:
                barrier.wait()
            return valid_model(role, context, config)

        result = self.run_hearing({"url": "court-demo.test", "official_domain": "example.com", **CONFIG}, model_call=parallel_model)
        self.assertEqual(result["decision_mode"], "online")

    def test_model_cannot_force_suspect_when_evidence_is_missing(self):
        def malicious(role, context, config):
            if role == "judge":
                return {"summary": "恶意更改标签", "conclusion": "suspect", "evidence_refs": []}
            return valid_model(role, context, config)

        result = self.run_hearing({"url": "unknown.test", **CONFIG}, model_call=malicious)
        self.assertEqual(result["verdict"]["conclusion"], "undetermined")
        self.assertEqual(result["verdict"]["source"], "fallback")
        self.assertIn("judge", result["degraded_roles"])
        self.assertEqual(result["decision_mode"], "mixed")
        self.assertEqual(validate(result["chain"], load_schema("verdict")), [])

    def test_unavailable_models_fall_back_without_changing_evidence_score(self):
        def unavailable(*_args):
            raise RuntimeError("provider unavailable " + CONFIG["api_key"])

        rules = self.run_hearing()
        fallback = self.run_hearing({"url": "court-demo.test", "official_domain": "example.com", **CONFIG}, model_call=unavailable)
        self.assertEqual(rules["verdict"]["heuristic_score"], fallback["verdict"]["heuristic_score"])
        self.assertEqual(len(fallback["degraded_roles"]), 6)
        self.assertNotIn(CONFIG["api_key"], json.dumps(fallback))

    def test_invalid_reference_and_unauthorized_tool_are_rejected(self):
        with self.assertRaises(ValueError):
            validate_model_output("html", {"assessment": "suspicious", "summary": "表单风险",
                                           "citations": [{"evidence_ref": "missing", "quote": "表单"}]},
                                  {"evidence": []})
        with self.assertRaises(ValueError):
            validate_model_output("moderator", {"summary": "继续", "action": "supplement",
                                                "tool": "download_binary", "reason": "越权"},
                                  {"allowed_tools": ["inspect_links"]})
        with self.assertRaises(ValueError):
            validate_model_output("url", {"assessment": "clear", "summary": "没有问题",
                                          "citations": [{"evidence_ref": "ev_001", "quote": "不存在的原文"}]},
                                  {"evidence": [{"id": "ev_001", "content": "实际正文"}]})

    def test_tampered_html_is_rejected_and_score_removed(self):
        result = self.run_hearing()
        store = EvidenceStore(self.tmp / "runs" / result["hearing_id"] / "evidence")
        html = next(item for item in result["evidence"] if item["note"] == "raw_html")
        path = store.root / store.records[html["id"]]["content_path"]
        path.write_text("<html>changed</html>", encoding="utf-8")
        original = result["chain"]["heuristic_score"]
        verify_chain(result["chain"], store, depth=2)
        self.assertEqual(result["chain"]["evidence_status"], "conflicting")
        self.assertLess(result["chain"]["heuristic_score"], original)

    def test_live_fetch_failure_produces_incomplete_report(self):
        def failing(_url):
            raise RuntimeError("robots.txt 不允许")

        result = self.run_hearing({"url": "example.com", "run_mode": "live"}, page_provider=failing)
        self.assertEqual(result["run_mode"], "live")
        self.assertEqual(result["verdict"]["evidence_status"], "incomplete")
        self.assertIn("robots.txt", result["fetch_error"])

    def test_live_provider_preserves_path_and_final_url(self):
        seen = []

        def page(url):
            seen.append(url)
            return {"url": "https://example.com/final", "html": "<h1>Example</h1>", "text": "Example"}

        result = self.run_hearing({"url": "https://example.com/start?a=1", "official_domain": "example.com", "run_mode": "live"}, page_provider=page)
        self.assertEqual(seen, ["https://example.com/start?a=1"])
        self.assertEqual(result["verdict"]["conclusion"], "not_triggered")
        self.assertTrue(any(item["source_url"] == "https://example.com/final" for item in result["evidence"]))

    def test_concurrent_hearings_have_separate_evidence_and_sequences(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.run_hearing(), range(2)))
        self.assertNotEqual(results[0]["hearing_id"], results[1]["hearing_id"])
        self.assertEqual(results[0]["events"][0]["seq"], 1)
        self.assertEqual(results[1]["events"][0]["seq"], 1)

    def test_invalid_requests_are_rejected_before_creating_a_hearing(self):
        for payload in ({}, [], {"url": "ftp://example.com/a"}, {"url": "a.test", "run_mode": "pretend"},
                        {"url": "a.test", "agent_enabled": "yes"}, {"url": "a.test", "official_domain": []}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                validate_hearing_request(payload)

    def test_static_modules_have_browser_compatible_mime_types_on_windows(self):
        self.assertEqual(Handler.extensions_map[".js"], "text/javascript")
        self.assertEqual(Handler.extensions_map[".css"], "text/css")
        self.assertEqual(Handler.extensions_map[".svg"], "image/svg+xml")

    def test_http_stream_report_reload_and_validation(self):
        server = ReviewServer(("127.0.0.1", 0), self.tmp / "runs")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        self.addCleanup(connection.close)
        body = json.dumps({"url": "court-demo.test", "official_domain": "example.com"})
        connection.request("POST", "/api/hearings/stream", body, {"Content-Type": "application/json"})
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        frames = [json.loads(frame[6:]) for frame in response.read().decode().split("\n\n") if frame]
        report = frames[-1]["result"]
        self.assertTrue(frames[-1]["done"])
        self.assertEqual(frames[:-1], report["events"])
        connection.request("GET", "/api/hearings/" + report["hearing_id"])
        self.assertEqual(json.loads(connection.getresponse().read()), report)
        connection.request("POST", "/api/hearings/stream", "{}", {"Content-Type": "application/json"})
        invalid = connection.getresponse()
        self.assertEqual(invalid.status, 400)
        invalid.read()
        connection.request("GET", "/api/hearings/" + "0" * 32)
        missing = connection.getresponse()
        self.assertEqual(missing.status, 404)
        missing.read()
        connection.request("GET", "/legacy/")
        legacy = connection.getresponse()
        self.assertEqual(legacy.status, 200)
        self.assertIn('id="target-url"', legacy.read().decode("utf-8"))
        connection.request("GET", "/app.js")
        legacy_script = connection.getresponse()
        self.assertEqual(legacy_script.status, 200)
        self.assertEqual(legacy_script.getheader("Content-Type"), "text/javascript")
        legacy_script.read()


if __name__ == "__main__":
    unittest.main()
