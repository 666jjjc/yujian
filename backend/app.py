"""Standard-library HTTP API and static frontend server."""

from __future__ import annotations

import json
import ipaddress
import re
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from core.audit import AuditLog
from core.agent import plan_team
from core.evidence import EvidenceStore
from core.pipeline import fixture_page_provider, run

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
DEFAULT_PAGES = ROOT / "fixtures" / "pages"
DEFAULT_DATA = ROOT / "data" / "scans"
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
MAX_CANDIDATES = 200


def friendly_error(error: Exception | str) -> str:
    """Translate validation/provider failures into actions a normal user can take."""
    detail = str(error).lower()
    if "official_domain" in detail:
        return "请先打开设置，填写有效的官方参考域名。"
    if "candidate" in detail or "candidates" in detail:
        return "这个网址暂时无法识别，请检查网址后重试。"
    if "brand_label" in detail:
        return "品牌名称格式不正确，请修改设置后重试。"
    if any(key in detail for key in ("api_key", "api_base_url", "model", "agent_enabled")):
        return "Agent 设置还不完整，请检查服务地址、模型名称和 API Key。"
    if "https" in detail or "http(s) url" in detail:
        return "模型服务地址无效；远程服务请使用 HTTPS。"
    if "http 401" in detail or "http 403" in detail or "unauthorized" in detail:
        return "模型服务没有接受这组 API Key，请检查密钥是否正确。"
    if "http 429" in detail or "rate limit" in detail:
        return "模型服务目前请求繁忙，请稍等片刻再试。"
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
    official = _domain(payload.get("official_domain"), "official_domain")
    brand_label = payload.get("brand_label", "")
    if not isinstance(brand_label, str):
        raise ValueError("brand_label must be a string")
    brand_label = brand_label.strip().lower() or official.split(".")[0]
    if len(brand_label) > 63 or not re.fullmatch(r"[a-z0-9-]+", brand_label):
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
    scan_id = uuid.uuid4().hex
    out_dir = Path(data_root) / scan_id
    out_dir.mkdir(parents=True, exist_ok=False)
    store = EvidenceStore(out_dir / "evidence")
    audit = AuditLog(out_dir / "audit.jsonl")
    if use_agent:
        if progress:
            progress({"kind": "agent", "status": "connecting", "label": "Agent 正在规划核验团队"})
        try:
            team_plan = plan_team(
                payload["api_key"], payload["api_base_url"], payload["model"],
                official, brand_label, [row["domain"] for row in candidates],
            )
            agent_result.update(status="active", team_plan=team_plan)
            audit.log("model_decision", decision_type="team_plan", model=payload["model"],
                      output=team_plan, fallback=False)
        except (ValueError, RuntimeError) as exc:
            agent_result.update(status="fallback", reason=str(exc))
            audit.log("model_decision", decision_type="team_plan", model=payload["model"],
                      error=str(exc), fallback=True)
        if progress:
            progress({"kind": "agent", "status": agent_result["status"],
                      "label": "Agent 规划完成" if agent_result["status"] == "active"
                      else "Agent 不可用，切换规则模式"})
    result = run(
        {"brand": brand_label, "brand_label": brand_label, "official_domains": [official]},
        candidates, store, out_dir, fixture_page_provider(pages_dir), audit,
        decision_mode="degraded", run_mode="offline_fixture",
        progress=progress,
    )
    audit_records = [json.loads(line) for line in (out_dir / "audit.jsonl").read_text(
        encoding="utf-8").splitlines() if line]
    return {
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


class Handler(SimpleHTTPRequestHandler):
    server_version = "DomainReview/0.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(FRONTEND), **kwargs)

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
            self._json(200, {"ok": True, "run_mode": "offline_fixture"})
            return
        if path.startswith("/api/"):
            self._json(404, {"error": "API route not found"})
            return
        if path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ("/api/scans", "/api/scans/stream"):
            self._json(404, {"error": "API route not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1_000_000:
                raise ValueError("Request body must be between 1 byte and 1 MB")
            payload = json.loads(self.rfile.read(length))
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
