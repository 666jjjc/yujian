"""最小闭环 CLI。

用法（在项目根目录执行）：
    python scripts/run_minimal_loop.py
    python scripts/run_minimal_loop.py --out out --candidates fixtures/candidates.csv

产物：
    out/candidates_scored.csv   候选池 + 初筛分
    out/verdicts.json           证据链（含 summary）
    out/audit.jsonl             审计日志
    out/evidence/               证据对象 + index.json
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.audit import AuditLog  # noqa: E402
from core.evidence import EvidenceStore  # noqa: E402
from core.pipeline import fixture_page_provider, load_brand, load_candidates, run  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="域鉴最小闭环")
    parser.add_argument("--brand", default=str(ROOT / "config" / "brand.json"))
    parser.add_argument("--candidates", default=str(ROOT / "fixtures" / "candidates.csv"))
    parser.add_argument("--pages", default=str(ROOT / "fixtures" / "pages"))
    parser.add_argument("--out", default=str(ROOT / "out"))
    parser.add_argument("--decision-mode", default="degraded", choices=["online", "degraded"])
    parser.add_argument("--run-mode", default="offline_fixture",
                        choices=["live", "offline_fixture"])
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    brand = load_brand(args.brand)
    candidates = load_candidates(args.candidates)
    store = EvidenceStore(out_dir / "evidence")
    audit = AuditLog(out_dir / "audit.jsonl")

    result = run(brand, candidates, store, out_dir,
                 fixture_page_provider(args.pages), audit,
                 decision_mode=args.decision_mode, run_mode=args.run_mode)

    summary = result["summary"]
    print(f"候选 {summary['candidates']} 个 | 请求 {summary['requests_used']}/{summary['requests_limit']}")
    print(f"结论 {summary['conclusions']}")
    print(f"规则版本 {summary['rule_version']} | run_mode {summary['run_mode']}")
    print()
    for row in result["scored"]:
        verdict = next(v for v in result["verdicts"] if v["target"] == row["domain"])
        print(f"{row['domain']:<24} screen={row['screen_score']:>3} "
              f"depth={verdict['depth']} score={verdict['heuristic_score']:>3} "
              f"{verdict['evidence_status']:<11} {verdict['conclusion']}")
    print(f"\n产物目录：{out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
