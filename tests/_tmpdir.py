"""临时目录工具。

两处踩过的坑，记在这里：
1. 系统临时目录在沙箱下可能不可写 → 统一放到项目内的 `_tmp/`。
2. `tempfile.mkdtemp()` 会用 0o700 建目录，沙箱下这种目录里的子目录会 PermissionError →
   改成自己生成名字 + 默认权限 mkdir。
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP_ROOT = ROOT / "_tmp"
TMP_ROOT.mkdir(exist_ok=True)


def make_tmp() -> Path:
    path = TMP_ROOT / f"t_{uuid.uuid4().hex[:8]}"
    path.mkdir()
    return path


def drop_tmp(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
