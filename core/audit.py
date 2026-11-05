"""审计日志：逐行追加的 audit.jsonl（白皮书 §2.7.3）。

只承诺"轨迹重放"与"冻结证据重算"，不承诺"实时重跑结果相同"。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


class AuditLog:
    def __init__(self, path: Path | str, truncate: bool = True):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.seq = 0
        if truncate or not self.path.exists():
            self.path.write_text("", encoding="utf-8")

    def log(self, event: str, **fields) -> None:
        self.seq += 1
        record = {
            "seq": self.seq,
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "event": event,
            **fields,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
