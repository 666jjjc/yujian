"""结论生成与护栏（纯代码，模型不可介入）。

白皮书 §2.4 三条护栏 + §2.4.1 四分数分离。这里是"代码有权推翻模型"的落点。
"""

from __future__ import annotations

from domain.features import DEEP_THRESHOLD, FETCH_THRESHOLD, MAX_SCORE

REQUEST_LIMIT = 200   # 护栏 1：总请求数
MAX_DEPTH = 3         # 护栏 2：单目标取证深度


class GuardrailViolation(Exception):
    """护栏被突破时直接抛错，不做"打个警告继续跑"。"""


def check(chain: dict, depth: int, requests_used: int, screen_score: int) -> None:
    errors: list[str] = []
    if requests_used > REQUEST_LIMIT:
        errors.append(f"请求数 {requests_used} 超过上限 {REQUEST_LIMIT}（护栏 1）")
    if depth > MAX_DEPTH:
        errors.append(f"取证深度 {depth} 超过上限 {MAX_DEPTH}（护栏 2）")
    if chain["evidence_status"] != "complete" and chain["conclusion"] == "suspect":
        errors.append("证据状态非 complete 时不许给 suspect 标签（护栏 3）")
    if chain["conclusion"] == "not_triggered" and depth > 1:
        errors.append("已取证却标 not_triggered，等于用初筛分代替结论（§2.4.1）")
    if depth <= 1 and screen_score >= FETCH_THRESHOLD:
        errors.append(f"初筛分 {screen_score} ≥ {FETCH_THRESHOLD} 却没取证，违反三级调度（D4）")
    if errors:
        raise GuardrailViolation("；".join(errors))


def finalize(chain: dict, depth: int) -> dict:
    """给出 conclusion。只依赖代码算出的分数与验证器给出的状态。"""
    if depth <= 1:
        chain["conclusion"] = "not_triggered"
    elif chain["evidence_status"] == "complete" and chain["heuristic_score"] >= DEEP_THRESHOLD:
        chain["conclusion"] = "suspect"
    else:
        # 分数不够、或证据不完整 / 冲突 → 一律判不了，转人工
        chain["conclusion"] = "undetermined"
    chain["heuristic_score"] = max(0, min(chain["heuristic_score"], MAX_SCORE))
    return chain
