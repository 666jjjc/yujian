"""证据存储。

一条证据 = 一个落盘对象 + 一条带 SHA-256 的索引记录。
白皮书 §2.7.1：文本证据存原始文本，图像证据存文件哈希 + 坐标框；引用用字符偏移，不用行号。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EvidenceStore:
    def __init__(self, root: Path | str):
        self.root = Path(root)
        self.objects = self.root / "objects"
        self.objects.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "index.json"
        self.records: dict[str, dict] = {}
        if self.index_path.exists():
            self.records = json.loads(self.index_path.read_text(encoding="utf-8"))

    # ---- 写入 ----
    def _next_id(self) -> str:
        return f"ev_{len(self.records) + 1:03d}"

    def _put(self, data: bytes, kind: str, source_url: str, note: str) -> dict:
        ev_id = self._next_id()
        suffix = ".txt" if kind == "text" else ".bin"
        path = self.objects / f"{ev_id}{suffix}"
        path.write_bytes(data)
        record = {
            "id": ev_id,
            "kind": kind,
            "source_url": source_url,
            "fetched_at": _now(),
            "content_path": str(path.relative_to(self.root)).replace("\\", "/"),
            "sha256": sha256_bytes(data),
            "note": note,
        }
        self.records[ev_id] = record
        return record

    def add_text(self, content: str, source_url: str, note: str = "") -> dict:
        return self._put(content.encode("utf-8"), "text", source_url, note)

    def add_facts(self, facts: dict, source_url: str, note: str = "domain_facts") -> dict:
        """域名事实也落盘：验证器从这份内容重算，而不是相信 signal 里的 raw_value。"""
        return self.add_text(json.dumps(facts, ensure_ascii=False, sort_keys=True),
                             source_url, note)

    def add_image(self, data: bytes, source_url: str, note: str = "") -> dict:
        return self._put(data, "image", source_url, note)

    # ---- 读取 ----
    def read(self, ev_id: str) -> bytes | None:
        record = self.records.get(ev_id)
        if record is None:
            return None
        path = self.root / record["content_path"]
        if not path.exists():
            return None
        return path.read_bytes()

    def read_text(self, ev_id: str) -> str | None:
        data = self.read(ev_id)
        return None if data is None else data.decode("utf-8")

    def hash_ok(self, ev_id: str) -> bool:
        data = self.read(ev_id)
        record = self.records.get(ev_id)
        if data is None or record is None:
            return False
        return sha256_bytes(data) == record["sha256"]

    def save(self) -> None:
        self.index_path.write_text(
            json.dumps(self.records, ensure_ascii=False, indent=2), encoding="utf-8")
