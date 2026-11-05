"""最小闭环流水线。

候选池导入 → 域名特征打分(screen_score) → 按档位取证 → 生成证据链 → 独立验证 → 出结论 → 落盘审计。
全程不引入 LLM：这一版是"降级路径"（decision_mode = degraded），也是模型接入前的对照组。
"""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

from core.audit import AuditLog
from core.decide import check, finalize
from core.evidence import EvidenceStore
from core.verifier import verify_chain
from domain import features

DISCLAIMER = "本报告为技术风险提示，不构成法律定性"

# 知识库 §2.1「仿冒话术语料」的弱线索词表。命中只说明"出现了这个说法"，不构成判定。
WEAK_KEYWORDS = ("破解版", "绿色版", "免安装", "激活工具", "内购破解", "网盘下载")
KEYWORD_WEIGHT = 19     # 与白皮书 §2.7.1 示例一致
KEYWORD_MAX_HITS = 2    # 重复出现不无限加分


class Budget:
    """护栏 1：请求数由工具层统一计数，不依赖模型自觉。"""

    def __init__(self, limit: int = 200):
        self.limit = limit
        self.used = 0

    def spend(self, n: int = 1) -> None:
        self.used += n
        if self.used > self.limit:
            raise RuntimeError(f"请求预算超限：{self.used}/{self.limit}")


def load_brand(path: Path | str) -> dict:
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    if not cfg.get("official_domains"):
        raise ValueError("brand.json 缺少 official_domains")
    return cfg


def load_candidates(path: Path | str) -> list[dict]:
    with Path(path).open(encoding="utf-8-sig", newline="") as fh:
        rows = [row for row in csv.DictReader(fh) if row.get("domain")]
    for row in rows:
        row["domain"] = row["domain"].strip().lower()
    return rows


def fixture_page_provider(pages_dir: Path | str):
    """离线取证：从 fixtures/pages 读页面文本。缺文件 = 抓取失败，不许补判。"""
    root = Path(pages_dir)

    def provide(domain: str) -> str | None:
        path = root / f"{domain}.txt"
        return path.read_text(encoding="utf-8") if path.exists() else None

    return provide


def _judge(item: dict) -> str:
    """判据文案。模型在线时由模型写，这里走规则模板（降级路径）。"""
    return item["reason"]


def find_keywords(text: str) -> list[dict]:
    hits: list[dict] = []
    for word in WEAK_KEYWORDS:
        start = text.find(word)
        while start != -1:
            hits.append({"word": word, "offset": start, "length": len(word)})
            start = text.find(word, start + 1)
    return hits


def build_chain(target: str, official: str, analysis: dict, facts_ref: str,
                page_text: str | None, page_ref: str | None,
                depth: int, decision_mode: str, run_mode: str) -> dict:
    signals: list[dict] = []
    for item in analysis["breakdown"]:
        signals.append({
            "name": item["name"],
            "raw_value": item["raw_value"],
            "weight": item["weight"],
            "weighted": item["weighted"],
            "judge": _judge(item),
            "evidence_ref": facts_ref,
            "verified": False,
        })

    if page_text is not None and page_ref is not None:
        hits = find_keywords(page_text)
        if hits:
            signals.append({
                "name": "page_keyword",
                "raw_value": hits,
                "weight": KEYWORD_WEIGHT,
                "weighted": KEYWORD_WEIGHT * min(len(hits), KEYWORD_MAX_HITS),
                "judge": f"页面正文出现 {len(hits)} 处弱线索词；不单独构成判定",
                "evidence_ref": page_ref,
                "verified": False,
            })

    return {
        "target": target,
        "official": official,
        "run_mode": run_mode,
        "rule_version": features.RULE_VERSION,
        "evidence_status": "incomplete",
        "decision_mode": decision_mode,
        "heuristic_score": 0,
        "depth": depth,
        "signals": signals,
        "self_loop_rounds": 0,
        "conclusion": "undetermined",
        "disclaimer": DISCLAIMER,
    }


def run(brand: dict, candidates: list[dict], store: EvidenceStore, out_dir: Path | str,
        page_provider, audit: AuditLog, decision_mode: str = "degraded",
        run_mode: str = "offline_fixture", budget: Budget | None = None) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    budget = budget or Budget()
    official = brand["official_domains"][0]
    brand_label = brand.get("brand_label") or features.split_domain(official)[0]

    scored: list[dict] = []
    verdicts: list[dict] = []

    for row in candidates:
        target = row["domain"]
        started = time.perf_counter()

        analysis = features.analyze(target, official, brand_label)
        audit.log("tool_call", tool="domain_features",
                  args={"candidate": target, "official": official},
                  result={"screen_score": analysis["screen_score"], "level": analysis["level"]},
                  duration_ms=round((time.perf_counter() - started) * 1000, 2))
        scored.append({
            "domain": target,
            "source": row.get("source", ""),
            "note": row.get("note", ""),
            "screen_score": analysis["screen_score"],
            "level": analysis["level"],
            "signal_count": len(analysis["breakdown"]),
        })

        facts_ref = store.add_facts(
            {"official": official, "candidate": target, "brand_label": brand_label},
            source_url=f"domain:{target}", note="domain_facts")["id"]

        page_text = None
        page_ref = None
        depth = 1

        if analysis["level"] >= 2:
            budget.spend()
            fetch_started = time.perf_counter()
            page_text = page_provider(target)
            audit.log("tool_call", tool="fetch_head",
                      args={"target": target},
                      result={"ok": page_text is not None,
                              "chars": len(page_text) if page_text else 0},
                      duration_ms=round((time.perf_counter() - fetch_started) * 1000, 2))
            depth = 2
            if page_text is not None:
                page_ref = store.add_text(page_text, source_url=f"https://{target}/",
                                          note="page_text")["id"]

        chain = build_chain(target, official, analysis, facts_ref, page_text, page_ref,
                            depth, decision_mode, run_mode)

        audit.log("score_calc", target=target, rule_version=features.RULE_VERSION,
                  screen_score=analysis["screen_score"],
                  signals=[{"name": s["name"], "raw_value": s["raw_value"],
                            "weight": s["weight"], "weighted": s["weighted"]}
                           for s in chain["signals"]])

        verify_stats = verify_chain(chain, store, depth=depth,
                                    fetch_failed=(analysis["level"] >= 2 and page_text is None))
        audit.log("verify_result", target=target,
                  evidence_status=chain["evidence_status"],
                  verified_score=verify_stats["verified_score"],
                  results=verify_stats["results"])

        finalize(chain, depth)
        check(chain, depth, budget.used, analysis["screen_score"])

        audit.log("verdict", target=target, conclusion=chain["conclusion"],
                  heuristic_score=chain["heuristic_score"],
                  evidence_status=chain["evidence_status"], depth=depth)
        verdicts.append(chain)

    store.save()
    summary = {
        "brand": brand.get("brand"),
        "official": official,
        "run_mode": run_mode,
        "decision_mode": decision_mode,
        "rule_version": features.RULE_VERSION,
        "candidates": len(candidates),
        "requests_used": budget.used,
        "requests_limit": budget.limit,
        "conclusions": {k: sum(1 for v in verdicts if v["conclusion"] == k)
                        for k in ("suspect", "undetermined", "not_triggered")},
    }

    (out_dir / "candidates_scored.json").write_text(
        json.dumps(scored, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out_dir / "candidates_scored.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(scored[0].keys()) if scored else
                                ["domain", "source", "note", "screen_score", "level", "signal_count"])
        writer.writeheader()
        writer.writerows(scored)
    (out_dir / "verdicts.json").write_text(
        json.dumps({"summary": summary, "verdicts": verdicts}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    return {"summary": summary, "verdicts": verdicts, "scored": scored}
