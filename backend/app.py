"""Standard-library HTTP API and static frontend server."""

from __future__ import annotations

import json
import re
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from core.audit import AuditLog
from core.evidence import EvidenceStore
from core.pipeline import fixture_page_provider, run

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
DEFAULT_PAGES = ROOT / "fixtures" / "pages"
DEFAULT_DATA = ROOT / "data" / "scans"
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
MAX_CANDIDATES = 200


def _domain(value: object, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a domain string")
    normalized = value.strip().lower().rstrip(".")
    if not DOMAIN_RE.fullmatch(normalized):
        raise ValueError(f"{label} is not a valid ASCII domain: {value!r}")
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
                 pages_dir: Path | str = DEFAULT_PAGES) -> dict:
    official, brand_label, candidates = validate_scan_request(payload)
    scan_id = uuid.uuid4().hex
    out_dir = Path(data_root) / scan_id
    out_dir.mkdir(parents=True, exist_ok=False)
    store = EvidenceStore(out_dir / "evidence")
    audit = AuditLog(out_dir / "audit.jsonl")
    result = run(
        {"brand": brand_label, "brand_label": brand_label, "official_domains": [official]},
        candidates, store, out_dir, fixture_page_provider(pages_dir), audit,
        decision_mode="degraded", run_mode="offline_fixture",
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
    }


class Handler(SimpleHTTPRequestHandler):
    server_version = "DomainReview/0.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(FRONTEND), **kwargs)

    def log_message(self, fmt, *args):
        print(f"[{self.log_date_time_string()}] {fmt % args}")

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
        if urlparse(self.path).path != "/api/scans":
            self._json(404, {"error": "API route not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1_000_000:
                raise ValueError("Request body must be between 1 byte and 1 MB")
            payload = json.loads(self.rfile.read(length))
            result = execute_scan(payload, self.server.data_root, self.server.pages_dir)
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(400, {"error": str(exc)})
            return
        except Exception as exc:
            self._json(500, {"error": f"Scan failed: {exc}"})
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
