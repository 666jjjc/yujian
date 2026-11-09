from __future__ import annotations

import json
import re
import unittest
from unittest.mock import patch
from http.client import HTTPConnection
from pathlib import Path
from threading import Event, Thread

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

    def test_request_validation_allows_missing_official_baseline(self):
        official, brand, candidates = validate_scan_request({
            "candidates": ["example-download.com"],
        })
        self.assertEqual(official, "")
        self.assertEqual(brand, "")
        self.assertEqual(candidates[0]["domain"], "example-download.com")

    def test_errors_are_translated_to_plain_chinese_guidance(self):
        self.assertEqual(friendly_error("candidate is not a valid ASCII domain"),
                         "这个网址暂时无法识别，请检查网址后重试。")
        self.assertIn("官方参考域名", friendly_error("official_domain is required"))
        self.assertIn("API Key", friendly_error("missing api_key"))
        self.assertIn("移除", friendly_error("API Key 不能包含空格或换行"))
        self.assertIn("模型 ID", friendly_error("模型服务返回 HTTP 400"))
        self.assertIn("模型 ID", friendly_error("模型服务返回 HTTP 404"))
        self.assertIn("稍后", friendly_error("模型服务返回 HTTP 503"))
        self.assertNotIn("网络", friendly_error("模型服务返回 HTTP 400"))
        self.assertIn("代理或防火墙", friendly_error("urlopen error WinError 10060 连接尝试失败"))
        self.assertIn("端口", friendly_error("urlopen error WinError 10061 积极拒绝"))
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
        self.assertTrue((self.tmp / "runs" / first["scan_id"] / "report.json").exists())
        self.assertEqual(len(first["assessment"]), 6)
        self.assertEqual(first["report_url"], f"/report.html?scan={first['scan_id']}")

    def test_execute_scan_without_official_uses_cautious_independent_analysis(self):
        result = execute_scan({"candidates": ["example-download.com"]}, self.tmp / "runs")
        verdict = result["verdicts"][0]
        self.assertFalse(result["summary"]["baseline_known"])
        self.assertEqual(result["summary"]["official"], "")
        self.assertFalse(verdict["baseline_known"])
        self.assertEqual(verdict["conclusion"], "undetermined")
        self.assertEqual(verdict["depth"], 2)
        signal_names = {signal["name"] for signal in verdict["signals"]}
        self.assertNotIn("domain_edit_distance", signal_names)
        self.assertNotIn("brand_token_present", signal_names)

    def test_execute_scan_reports_eight_ordered_pipeline_stages(self):
        events = []
        execute_scan({"official_domain": "example.com", "candidates": ["examp1e.com"]},
                     self.tmp / "runs", progress=events.append)
        self.assertEqual([event["step"] for event in events], list(range(8)))
        self.assertEqual([event["agent"] for event in events],
                         ["retriever", "retriever", "collector", "collector",
                          "judge", "judge", "reporter", "reporter"])
        self.assertEqual(events[-1]["label"], "核验报告已生成并完成交接")

    @patch("backend.app.plan_team")
    def test_enabled_agent_calls_planner_and_audits_schema_output(self, planner):
        expected = {"type": "team_plan", "task": "brand_scan:example",
                    "members": ["retriever", "judge"], "rationale": "域名需交叉核验"}
        planner.return_value = expected
        events = []
        result = execute_scan({
            "official_domain": "example.com", "candidates": ["examp1e.com"],
            "agent_enabled": True, "api_key": "secret-test-key",
            "api_base_url": "https://api.example.test/v1", "model": "unit-test-model",
        }, self.tmp / "runs", progress=events.append)
        planner.assert_called_once_with(
            "secret-test-key", "https://api.example.test/v1", "unit-test-model",
            "example.com", "example", ["examp1e.com"], timeout=15,
        )
        self.assertEqual(result["agent"]["status"], "active")
        self.assertEqual(result["agent"]["team_plan"], expected)
        self.assertIn("model_decision", {event["event"] for event in result["audit"]})
        self.assertNotIn("secret-test-key", json.dumps(result["audit"]))
        planner_events = [event for event in events if event.get("agent") == "planner"]
        self.assertEqual(planner_events[0]["phase"], "intake")
        self.assertEqual(planner_events[1]["phase"], "dispatch")
        self.assertIn("候选网址", planner_events[0]["detail"])
        self.assertEqual(set(planner_events[1]["assignments"]),
                         {"retriever", "collector", "judge", "reporter"})
        self.assertEqual(planner_events[-1]["phase"], "complete")

    @patch("backend.app.plan_team")
    def test_slow_planner_does_not_block_rule_agents(self, planner):
        planner_started = Event()
        release_planner = Event()
        pipeline_started = Event()
        result_box = {}

        def slow_plan(*_args, **_kwargs):
            planner_started.set()
            release_planner.wait(2)
            return {"type": "team_plan", "task": "brand_scan:example",
                    "members": ["retriever", "collector", "judge", "reporter"],
                    "rationale": "并行规划测试"}

        def record_progress(event):
            if event.get("step") == 0:
                pipeline_started.set()

        def scan():
            result_box["result"] = execute_scan({
                "official_domain": "example.com", "candidates": ["examp1e.com"],
                "agent_enabled": True, "api_key": "secret-test-key",
                "api_base_url": "https://api.example.test/v1", "model": "unit-test-model",
            }, self.tmp / "runs", progress=record_progress)

        planner.side_effect = slow_plan
        worker = Thread(target=scan, daemon=True)
        worker.start()
        self.assertTrue(planner_started.wait(1), "规划线程未启动")
        self.assertTrue(pipeline_started.wait(1), "规则 Agent 被规划模型阻塞")
        release_planner.set()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result_box["result"]["agent"]["status"], "active")

    @patch("backend.app.plan_team", side_effect=RuntimeError("provider unavailable"))
    def test_agent_provider_error_falls_back_to_rules(self, _planner):
        result = execute_scan({
            "official_domain": "example.com", "candidates": ["examp1e.com"],
            "agent_enabled": True, "api_key": "secret-test-key",
            "api_base_url": "https://api.example.test/v1", "model": "unit-test-model",
        }, self.tmp / "runs")
        self.assertEqual(result["agent"]["status"], "fallback")
        self.assertIn("模型服务", result["agent"]["message"])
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

        conn.request("GET", f"/api/reports/{result['scan_id']}")
        report_response = conn.getresponse()
        report = json.loads(report_response.read())
        self.assertEqual(report_response.status, 200)
        self.assertEqual(report["report_id"], result["scan_id"])
        self.assertEqual(len(report["assessment"]), 6)

        conn.request("POST", "/api/scans/stream", body, {"Content-Type": "application/json"})
        stream = conn.getresponse()
        content = stream.read().decode("utf-8")
        self.assertEqual(stream.status, 200)
        self.assertIn("text/event-stream", stream.getheader("Content-Type"))
        self.assertIn('"step": 0', content)
        self.assertIn('"done": true', content)

    @patch("backend.app.test_model_connection",
           return_value={"model": "test-model", "reply": "OK"})
    def test_http_server_tests_agent_connection_without_starting_scan(self, tester):
        server = ReviewServer(("127.0.0.1", 0), self.tmp / "runs")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        conn = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        self.addCleanup(conn.close)
        body = json.dumps({"api_key": "test-key",
                           "api_base_url": "https://api.example.test/v1",
                           "model": "test-model"})
        conn.request("POST", "/api/agent/test", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        result = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertTrue(result["ok"])
        self.assertEqual(result["reply"], "OK")
        tester.assert_called_once_with(
            "test-key", "https://api.example.test/v1", "test-model", timeout=30)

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
        self.assertIn('id="settings-feedback"', markup)
        self.assertIn('id="test-agent-connection"', markup)
        self.assertNotIn('value="https://api.openai.com/v1"', markup)
        self.assertIn("Key 本身无法识别服务商", markup)
        official_field = markup.split('id="official-domain"', 1)[1].split(">", 1)[0]
        self.assertNotIn("required", official_field)
        self.assertIn("不知道可留空", markup)
        self.assertNotIn("if (!officialDomain)", script)
        self.assertIn("Math.random() < .11", script)
        self.assertIn("s: .16 + Math.random() * .72", script)
        self.assertIn("const twinkle = .58 + .42 * Math.sin", script)
        self.assertEqual(markup.count('class="hero-subtitle"'), 1)
        self.assertIn("一个帮你鉴别网站的网站", markup)
        self.assertIn('id="overlay-kicker"', markup)
        self.assertIn('id="overlay-assessment"', markup)
        self.assertIn('id="open-full-report"', markup)
        self.assertIn('aria-labelledby="verification-settings-title"', markup)
        self.assertIn('aria-labelledby="model-settings-title"', markup)
        markup_ids = set(re.findall(r'\bid="([^"]+)"', markup))
        script_ids = set(re.findall(r'document\.querySelector\("#([a-zA-Z0-9_-]+)"\)', script))
        self.assertEqual(script_ids - markup_ids, set())
        self.assertIn("localStorage.setItem(settingsKey", script)
        self.assertIn('id="agent-live"', markup)
        self.assertIn('id="agent-live-current"', markup)
        self.assertEqual(markup.count("data-live-agent="), 4)
        self.assertIn("updateLiveAgentActivity", script)
        self.assertIn("await onProgress(event)", script)
        self.assertIn("validateAgentSettings", script)
        self.assertIn("Agent 开关未开启", script)
        self.assertIn('/api/agent/test', script)
        self.assertIn("agentEndpointHost", script)
        self.assertIn("result.report_url", script)
        report_markup = (root / "report.html").read_text(encoding="utf-8")
        report_script = (root / "report.js").read_text(encoding="utf-8")
        self.assertIn('id="report-assessment"', report_markup)
        self.assertIn('id="report-evidence"', report_markup)
        self.assertIn('id="report-audit"', report_markup)
        self.assertIn("/api/reports/", report_script)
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
        self.assertIn(".agent-live.is-visible", styles)
        self.assertIn("@keyframes agent-pulse", styles)
        self.assertIn("-webkit-line-clamp: 2", styles)
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr))", styles)
        self.assertIn(".agent-live-track li strong { background:", styles)


if __name__ == "__main__":
    unittest.main()
