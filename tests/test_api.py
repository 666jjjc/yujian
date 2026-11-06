from __future__ import annotations

import json
import re
import unittest
from unittest.mock import patch
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread

from backend.app import ReviewServer, execute_scan, friendly_error, validate_scan_request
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

    def test_request_validation_accepts_ip_literal_candidates(self):
        _, _, candidates = validate_scan_request({
            "official_domain": "example.com", "candidates": ["127.0.0.1", "2001:db8::1"],
        })
        self.assertEqual([row["domain"] for row in candidates], ["127.0.0.1", "2001:db8::1"])

    def test_errors_are_translated_to_plain_chinese_guidance(self):
        self.assertEqual(friendly_error("candidate is not a valid ASCII domain"),
                         "这个网址暂时无法识别，请检查网址后重试。")
        self.assertIn("官方参考域名", friendly_error("official_domain is required"))
        self.assertIn("API Key", friendly_error("missing api_key"))
        self.assertNotIn("Traceback", friendly_error("Traceback at internal.module:42"))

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

    def test_execute_scan_reports_eight_ordered_pipeline_stages(self):
        events = []
        execute_scan({"official_domain": "example.com", "candidates": ["examp1e.com"]},
                     self.tmp / "runs", progress=events.append)
        self.assertEqual([event["step"] for event in events], list(range(8)))
        self.assertEqual(events[-1]["label"], "核验报告已生成")

    @patch("backend.app.plan_team")
    def test_enabled_agent_calls_planner_and_audits_schema_output(self, planner):
        expected = {"type": "team_plan", "task": "brand_scan:example",
                    "members": ["retriever", "judge"], "rationale": "域名需交叉核验"}
        planner.return_value = expected
        result = execute_scan({
            "official_domain": "example.com", "candidates": ["examp1e.com"],
            "agent_enabled": True, "api_key": "secret-test-key",
            "api_base_url": "https://api.example.test/v1", "model": "unit-test-model",
        }, self.tmp / "runs")
        planner.assert_called_once()
        self.assertEqual(result["agent"]["status"], "active")
        self.assertEqual(result["agent"]["team_plan"], expected)
        self.assertIn("model_decision", {event["event"] for event in result["audit"]})
        self.assertNotIn("secret-test-key", json.dumps(result["audit"]))

    @patch("backend.app.plan_team", side_effect=RuntimeError("provider unavailable"))
    def test_agent_provider_error_falls_back_to_rules(self, _planner):
        result = execute_scan({
            "official_domain": "example.com", "candidates": ["examp1e.com"],
            "agent_enabled": True, "api_key": "secret-test-key",
            "api_base_url": "https://api.example.test/v1", "model": "unit-test-model",
        }, self.tmp / "runs")
        self.assertEqual(result["agent"]["status"], "fallback")
        self.assertEqual(result["verdicts"][0]["run_mode"], "offline_fixture")

    def test_enabled_agent_requires_credentials_and_model(self):
        with self.assertRaisesRegex(ValueError, "api_key"):
            execute_scan({"official_domain": "example.com", "candidates": ["examp1e.com"],
                          "agent_enabled": True}, self.tmp / "runs")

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
        self.assertIn("域鉴", page.read().decode("utf-8"))

        body = json.dumps({"official_domain": "example.com", "candidates": ["examp1e.com"]})
        conn.request("POST", "/api/scans", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        result = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertEqual(result["summary"]["candidates"], 1)

        conn.request("POST", "/api/scans/stream", body, {"Content-Type": "application/json"})
        stream = conn.getresponse()
        content = stream.read().decode("utf-8")
        self.assertEqual(stream.status, 200)
        self.assertIn("text/event-stream", stream.getheader("Content-Type"))
        self.assertIn('"step": 0', content)
        self.assertIn('"done": true', content)

    def test_frontend_has_single_url_entry_canvas_and_eight_nodes(self):
        root = Path(__file__).resolve().parents[1] / "frontend"
        markup = (root / "index.html").read_text(encoding="utf-8")
        script = (root / "app.js").read_text(encoding="utf-8")
        self.assertIn('id="target-url"', markup)
        probe_form = markup.split('<form id="scan-form" class="probe-form">', 1)[1].split("</form>", 1)[0]
        self.assertNotIn("<svg", probe_form)
        self.assertIn('id="sky"', markup)
        self.assertEqual(markup.count('class="agent-node"'), 8)
        self.assertEqual(markup.count("<section"), 9)
        self.assertIn('id="verify-chain"', markup)
        self.assertIn('id="tamper-evidence"', markup)
        self.assertIn('id="settings-dialog"', markup)
        self.assertIn('id="agent-enabled"', markup)
        self.assertIn('id="api-key"', markup)
        self.assertIn('id="api-base-url"', markup)
        self.assertIn('id="model-name"', markup)
        self.assertIn("Math.random() < .11", script)
        self.assertIn("s: .16 + Math.random() * .72", script)
        self.assertIn("const twinkle = .58 + .42 * Math.sin", script)
        self.assertEqual(markup.count('class="hero-subtitle"'), 1)
        self.assertIn("一个帮你鉴别网站的网站", markup)
        self.assertIn('id="overlay-kicker"', markup)
        self.assertIn('aria-labelledby="verification-settings-title"', markup)
        self.assertIn('aria-labelledby="model-settings-title"', markup)
        markup_ids = set(re.findall(r'\bid="([^"]+)"', markup))
        script_ids = set(re.findall(r'document\.querySelector\("#([a-zA-Z0-9_-]+)"\)', script))
        self.assertEqual(script_ids - markup_ids, set())
        self.assertIn("localStorage.setItem(settingsKey", script)
        for role in ("retriever", "collector", "judge", "reporter"):
            self.assertIn(role, markup)
        self.assertIn("agent_handoff", script)

    def test_frontend_styles_define_desktop_tablet_mobile_and_short_viewport_layouts(self):
        styles = (Path(__file__).resolve().parents[1] / "frontend" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("@media (max-width: 720px)", styles)
        self.assertIn("@media (max-width: 420px)", styles)
        self.assertIn("@media (max-width: 360px)", styles)
        self.assertIn("@media (max-height: 600px)", styles)
        self.assertIn("@media (min-width: 721px) and (max-width: 1100px)", styles)
        self.assertIn("@media (min-width: 721px) and (max-height: 760px)", styles)
        self.assertIn("@media (min-width: 721px) and (max-width: 900px) and (max-height: 650px)", styles)
        self.assertIn("overflow-y: auto", styles)
        self.assertIn("width: min(520px, 100vw)", styles)
        self.assertIn("--surface-1:", styles)
        self.assertIn("background: linear-gradient(180deg, var(--surface-1), var(--surface-2))", styles)
        self.assertIn("0 0 0 2px rgba(199, 217, 237, .1)", styles)
        self.assertIn(".setting-group { border-top:", styles)
        self.assertIn("text-wrap: pretty", styles)
        self.assertIn(".setting-grid { grid-template-columns: 1fr; }", styles)
        self.assertIn(".settings-dialog::-webkit-scrollbar { display: none; }", styles)
        self.assertIn("scrollbar-width: none", styles)
        self.assertIn("transform: translateX(100%)", styles)
        self.assertIn("transform: translateX(0)", styles)
        self.assertIn("width: min(540px, 100vw)", styles)
        self.assertIn("background: rgba(2, 5, 9, .42)", styles)
        self.assertIn("rgba(31, 48, 64, .24)", styles)
        self.assertIn("backdrop-filter: blur(28px) saturate(1.18)", styles)
        self.assertIn("background: rgba(8, 13, 21, .55)", styles)
        self.assertIn("border-radius: 999px", styles)
        self.assertIn("border: 1px solid rgba(177, 196, 220, .24)", styles)
        self.assertIn(".veil.is-visible .verdict-overlay", styles)


if __name__ == "__main__":
    unittest.main()
