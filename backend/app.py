"""Standard-library HTTP API and static frontend server."""

from __future__ import annotations

import json
import ipaddress
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from core.audit import AuditLog
from core.agent import plan_team, test_model_connection, validate_agent_config
from core.evidence import EvidenceStore
from core.pipeline import fixture_page_provider, run
from core.report import build_report
from core.hearing import execute_hearing, validate_hearing_request

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
DEFAULT_PAGES = ROOT / "fixtures" / "pages"
DEFAULT_DATA = ROOT / "data" / "scans"
COURT_DIST = ROOT / "court" / "dist"
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
MAX_CANDIDATES = 200
PLANNER_TIMEOUT_SECONDS = 15
MODEL_TEST_TIMEOUT_SECONDS = 30


def friendly_error(error: Exception | str) -> str:
    """Translate validation/provider failures into actions a normal user can take."""
    detail = str(error).lower()
    if "official_domain" in detail:
        return "官方参考域名格式不正确；请修正，或在不知道官网时留空。"
    if "candidate" in detail or "candidates" in detail:
        return "这个网址暂时无法识别，请检查网址后重试。"
    if "brand_label" in detail:
        return "品牌名称格式不正确，请修改设置后重试。"
    if "api key" in detail and ("空格" in detail or "换行" in detail):
        return "API Key 格式不正确，请移除其中的空格或换行。"
    if any(key in detail for key in ("api_key", "api_base_url", "model", "agent_enabled")):
        return "Agent 设置还不完整，请检查服务地址、模型名称和 API Key。"
    if "https" in detail or "http(s) url" in detail:
        return "模型服务地址无效；远程服务请使用 HTTPS。"
    if "http 401" in detail or "http 403" in detail or "unauthorized" in detail:
        return "模型服务没有接受这组 API Key，请检查密钥是否正确。"
    if "http 429" in detail or "rate limit" in detail:
        return "模型服务目前请求繁忙，请稍等片刻再试。"
    if "http 400" in detail or "http 404" in detail:
        return "模型服务不接受这个模型名称或请求，请核对模型 ID 后重试。"
    if "http 5" in detail:
        return "模型服务暂时不可用，请稍后重试。"
    if "winerror 10060" in detail or "连接尝试失败" in detail:
        return "无法连接模型服务地址，请检查 API 地址、代理或防火墙设置。"
    if "winerror 10061" in detail or "积极拒绝" in detail:
        return "模型服务拒绝了连接，请确认服务已启动且端口填写正确。"
    if "响应上限" in detail or "timed out" in detail or "timeout" in detail:
        return "模型服务响应超时，请检查网络、服务地址或稍后重试。"
    if "模型服务" in detail or "provider" in detail or "urlopen" in detail:
        return "暂时无法连接模型服务，请检查服务地址和网络后重试。"
    if "json" in detail or "request body" in detail:
        return "提交内容无法读取，请刷新页面后重新输入。"
    return "这次核验没有完成，请稍后重试。若问题持续，请联系维护者。"


def _domain(value: object, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a domain string")
    normalized = value.strip().lower().rstrip(".")
    try:
        ipaddress.ip_address(normalized)
        return normalized
    except ValueError:
        pass
    if not DOMAIN_RE.fullmatch(normalized):
        raise ValueError(f"{label} is not a valid ASCII domain or IP address: {value!r}")
    return normalized


def validate_scan_request(payload: object) -> tuple[str, str, list[dict]]:
    if not isinstance(payload, dict):
        raise ValueError("Request body must be a JSON object")
    raw_official = payload.get("official_domain", "")
    if raw_official is None:
        raw_official = ""
    if not isinstance(raw_official, str):
        raise ValueError("official_domain must be a domain string or empty")
    official = _domain(raw_official, "official_domain") if raw_official.strip() else ""
    brand_label = payload.get("brand_label", "")
    if not isinstance(brand_label, str):
        raise ValueError("brand_label must be a string")
    brand_label = brand_label.strip().lower() or (official.split(".")[0] if official else "")
    if brand_label and (len(brand_label) > 63 or not re.fullmatch(r"[a-z0-9-]+", brand_label)):
        raise ValueError("brand_label must contain only letters, digits, and hyphens")

    raw_candidates = payload.get("candidates")
    if not isinstance(raw_candidates, list) or not raw_candidates:
        raise ValueError("candidates must be a non-empty array")
    if len(raw_candidates) > MAX_CANDIDATES:
        raise ValueError(f"candidates cannot exceed {MAX_CANDIDATES}")
    candidates = []
    seen = set()
    for item in raw_candidates:
        domain = _domain(item.get("domain") if isinstance(item, dict) else item, "candidate")
        if domain not in seen:
            candidates.append({"domain": domain, "source": "manual_import", "note": ""})
            seen.add(domain)
    if not candidates:
        raise ValueError("candidates must contain at least one unique domain")
    return official, brand_label, candidates


def execute_scan(payload: object, data_root: Path | str = DEFAULT_DATA,
                 pages_dir: Path | str = DEFAULT_PAGES, progress=None) -> dict:
    official, brand_label, candidates = validate_scan_request(payload)
    use_agent = payload.get("agent_enabled", False)
    if not isinstance(use_agent, bool):
        raise ValueError("agent_enabled must be a boolean")
    agent_result = {"enabled": use_agent, "status": "disabled", "team_plan": None}
    if use_agent:
        for key in ("api_key", "api_base_url", "model"):
            if not isinstance(payload.get(key), str) or not payload[key].strip():
                raise ValueError(f"启用 Agent 时必须填写 {key}")
        validate_agent_config(payload["api_key"], payload["api_base_url"], payload["model"])
    scan_id = uuid.uuid4().hex
    out_dir = Path(data_root) / scan_id
    out_dir.mkdir(parents=True, exist_ok=False)
    store = EvidenceStore(out_dir / "evidence")
    audit = AuditLog(out_dir / "audit.jsonl")
    planner_executor = None
    planner_future = None
    planner_deadline = None
    if use_agent:
        baseline_detail = (
            f"读取官方域名、品牌标识和 {len(candidates)} 个候选网址，建立角色、输入和交接约束"
            if official else
            f"未提供官方域名；以 {len(candidates)} 个候选网址建立无基准取证、验证与人工复核约束"
        )
        if progress:
            progress({"kind": "agent", "agent": "planner",
                      "status": "connecting", "phase": "intake",
                      "label": "规划 Agent 正在拆解核验目标",
                      "detail": baseline_detail})
        planner_deadline = time.monotonic() + PLANNER_TIMEOUT_SECONDS
        planner_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="domain-planner")
        planner_future = planner_executor.submit(
            plan_team, payload["api_key"], payload["api_base_url"], payload["model"],
            official, brand_label, [row["domain"] for row in candidates],
            timeout=PLANNER_TIMEOUT_SECONDS,
        )
        if progress:
            progress({"kind": "agent", "agent": "planner",
                      "status": "coordinating", "phase": "dispatch",
                      "label": "规划 Agent 已发布四路协作任务",
                      "detail": "模型 team_plan 在后台生成；检索 Agent 立即执行，其余角色按证据交接条件并行准备",
                      "assignments": {
                          "retriever": "先行比较候选域名、官方域名与品牌词" if official
                          else "先行分析候选域名结构，不执行品牌仿冒比对",
                          "collector": "等待风险档位，准备事实证据与页面样本通道",
                          "judge": "预装复算规则，等待证据链进入护栏校验",
                          "reporter": "预建报告骨架，等待结论、分数与审计轨迹",
                      }})
    result = run(
        {"brand": brand_label or candidates[0]["domain"], "brand_label": brand_label,
         "official_domains": [official] if official else []},
        candidates, store, out_dir, fixture_page_provider(pages_dir), audit,
        decision_mode="degraded", run_mode="offline_fixture",
        progress=progress,
    )
    if use_agent:
        if progress and planner_future and not planner_future.done():
            progress({"kind": "agent", "agent": "planner",
                      "status": "validating", "phase": "validation",
                      "label": "规划 Agent 正在收束协作方案",
                      "detail": "四个规则 Agent 已完成执行；正在校验模型返回的角色集合、任务标识与 JSON 结构"})
        try:
            remaining = max(0, planner_deadline - time.monotonic())
            if remaining == 0 and not planner_future.done():
                raise FutureTimeout()
            team_plan = planner_future.result(timeout=remaining)
            agent_result.update(status="active", team_plan=team_plan)
            audit.log("model_decision", decision_type="team_plan", model=payload["model"],
                      output=team_plan, fallback=False)
        except (ValueError, RuntimeError, FutureTimeout) as exc:
            if isinstance(exc, FutureTimeout):
                exc = RuntimeError(f"规划 Agent 超过 {PLANNER_TIMEOUT_SECONDS} 秒响应上限")
            agent_result.update(status="fallback", reason=str(exc), message=friendly_error(exc))
            audit.log("model_decision", decision_type="team_plan", model=payload["model"],
                      error=str(exc), fallback=True)
        finally:
            planner_executor.shutdown(wait=False, cancel_futures=True)
        if progress:
            progress({"kind": "agent", "agent": "planner",
                      "status": agent_result["status"],
                      "phase": "complete" if agent_result["status"] == "active" else "fallback",
                      "label": "规划 Agent 已提交结构化 team_plan" if agent_result["status"] == "active"
                      else "规划 Agent 超时或不可用，本地编排继续",
                      "detail": "模型建议已写入审计；最终风险结论仍由证据护栏决定"
                      if agent_result["status"] == "active"
                      else f"{agent_result['message']} 本地规则 Agent 已继续完成核验。"})
    audit_records = [json.loads(line) for line in (out_dir / "audit.jsonl").read_text(
        encoding="utf-8").splitlines() if line]
    response = {
        "scan_id": scan_id,
        "summary": result["summary"],
        "scored": result["scored"],
        "verdicts": result["verdicts"],
        "evidence": [
            {**record, "content": store.read_text(record["id"])}
            for record in store.records.values()
        ],
        "audit": audit_records,
        "agent": agent_result,
    }
    report = build_report(response)
    response["assessment"] = report["assessment"]
    response["report_url"] = f"/report.html?scan={scan_id}"
    (out_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return response


class Handler(SimpleHTTPRequestHandler):
    server_version = "DomainReview/0.1"
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".mjs": "text/javascript",
                      ".css": "text/css", ".svg": "image/svg+xml"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(COURT_DIST if COURT_DIST.exists() else FRONTEND), **kwargs)

    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def end_headers(self):
        if not urlparse(self.path).path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _json(self, status: int, body: dict) -> None:
        encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/health":
            self._json(200, {"ok": True, "run_mode": "offline_fixture",
                             "court": {"roles": ["url", "html", "semantic", "brand", "moderator", "judge"],
                                       "run_modes": ["offline_fixture", "live"], "max_rounds": 2}})
            return
        hearing_match = re.fullmatch(r"/api/hearings/([0-9a-f]{32})", path)
        if hearing_match:
            hearing_path = self.server.data_root / hearing_match.group(1) / "hearing.json"
            if not hearing_path.exists():
                self._json(404, {"error": "庭审记录不存在或尚未完成。"})
                return
            self._json(200, json.loads(hearing_path.read_text(encoding="utf-8")))
            return
        report_match = re.fullmatch(r"/api/reports/([0-9a-f]{32})", path)
        if report_match:
            report_path = self.server.data_root / report_match.group(1) / "report.json"
            if not report_path.exists():
                self._json(404, {"error": "报告不存在或已被清理。"})
                return
            self._json(200, json.loads(report_path.read_text(encoding="utf-8")))
            return
        if path.startswith("/api/"):
            self._json(404, {"error": "API route not found"})
            return
        self.directory = str(COURT_DIST if COURT_DIST.exists() else FRONTEND)
        if path.startswith("/legacy/"):
            self.directory = str(FRONTEND)
            self.path = self.path.replace("/legacy/", "/", 1)
        elif path in ("/report.html", "/report.js", "/report.css", "/styles.css", "/app.js"):
            self.directory = str(FRONTEND)
        elif path in ("/court", "/court/") and COURT_DIST.exists():
            self.path = "/index.html"
        if path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ("/api/scans", "/api/scans/stream", "/api/agent/test",
                        "/api/hearings", "/api/hearings/stream"):
            self._json(404, {"error": "API route not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1_000_000:
                raise ValueError("Request body must be between 1 byte and 1 MB")
            payload = json.loads(self.rfile.read(length))
            if path.startswith("/api/hearings"):
                validate_hearing_request(payload)
                if path.endswith("/stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache, no-transform")
                    self.send_header("X-Accel-Buffering", "no")
                    self.end_headers()

                    def emit_hearing(event):
                        self.wfile.write(("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8"))
                        self.wfile.flush()

                    try:
                        result = execute_hearing(payload, self.server.data_root,
                                                 self.server.pages_dir, progress=emit_hearing)
                        emit_hearing({"done": True, "result": result})
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    except Exception as exc:
                        print(f"[{self.log_date_time_string()}] hearing failed: {type(exc).__name__}")
                        emit_hearing({"error": "本次庭审未完成，请重试。"})
                    self.close_connection = True
                    return
                result = execute_hearing(payload, self.server.data_root, self.server.pages_dir)
                self._json(200, result)
                return
            if path == "/api/agent/test":
                if not isinstance(payload, dict):
                    raise ValueError("Request body must be a JSON object")
                for key in ("api_key", "api_base_url", "model"):
                    if not isinstance(payload.get(key), str) or not payload[key].strip():
                        raise ValueError(f"启用 Agent 时必须填写 {key}")
                started = time.monotonic()
                try:
                    checked = test_model_connection(
                        payload["api_key"], payload["api_base_url"], payload["model"],
                        timeout=MODEL_TEST_TIMEOUT_SECONDS,
                    )
                except ValueError as exc:
                    self._json(400, {"error": friendly_error(exc)})
                    return
                except RuntimeError as exc:
                    self._json(502, {"error": friendly_error(exc)})
                    return
                self._json(200, {"ok": True, **checked,
                                 "latency_ms": round((time.monotonic() - started) * 1000)})
                return
            if path.endswith("/stream"):
                validate_scan_request(payload)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache, no-transform")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()

                def emit(event):
                    frame = f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode("utf-8")
                    self.wfile.write(frame)
                    self.wfile.flush()

                try:
                    result = execute_scan(payload, self.server.data_root, self.server.pages_dir,
                                          progress=emit)
                    emit({"done": True, "result": result})
                except Exception as exc:
                    print(f"[{self.log_date_time_string()}] stream scan failed: {exc}")
                    emit({"error": friendly_error(exc)})
                return
            result = execute_scan(payload, self.server.data_root, self.server.pages_dir)
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(400, {"error": friendly_error(exc)})
            return
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            print(f"[{self.log_date_time_string()}] scan failed: {exc}")
            self._json(500, {"error": friendly_error(exc)})
            return
        self._json(200, result)


class ReviewServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, data_root=DEFAULT_DATA, pages_dir=DEFAULT_PAGES):
        self.data_root = Path(data_root)
        self.pages_dir = Path(pages_dir)
        super().__init__(address, Handler)


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="域鉴前后端分离演示服务")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--pages", type=Path, default=DEFAULT_PAGES)
    args = parser.parse_args(argv)
    with ReviewServer((args.host, args.port), args.data, args.pages) as server:
        print(f"域鉴 API 与前端已启动：http://{args.host}:{args.port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n服务已停止")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
