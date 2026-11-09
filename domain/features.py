"""域名侧特征提取。

只做确定性计算，**不做判定**：输出 raw_value + 权重，结论由 core.decide 出。
对应白皮书 §2.4.1：这里只产出 screen_score（初筛分），它不是风险标签。
"""

from __future__ import annotations

import ipaddress

RULE_VERSION = "rules-2026.11.05-a"

MAX_SCORE = 100
FETCH_THRESHOLD = 40   # D4：<40 不发任何网络请求
DEEP_THRESHOLD = 70    # D4：>=70 才做结构比对 + Self-Loop

# 编辑距离 → 风险贡献。距离 1 是最典型的"看一眼就中招"档位。
EDIT_WEIGHTS = {0: 0, 1: 35, 2: 25, 3: 12}
HOMOGLYPH_BONUS = 20
TLD_MISMATCH_WEIGHT = 15
TLD_HIGH_RISK_EXTRA = 5
SUSPICIOUS_AFFIX_WEIGHT = 20
BRAND_TOKEN_WEIGHT = 25

# 同形字表（白皮书 §2.1）。比较前统一小写，因此 I/l、O/0 这类大小写混淆也在此覆盖。
HOMOGLYPH_PAIRS = (
    ("0", "o"),
    ("1", "l"),
    ("1", "i"),
    ("i", "l"),
    ("5", "s"),
    ("3", "e"),
    ("2", "z"),
    ("rn", "m"),
    ("vv", "w"),
    ("cl", "d"),
    ("nn", "m"),
)

# 分发站常用词根。弱线索，仅用于初筛分，不单独构成判定。
SUSPICIOUS_AFFIXES = (
    "download", "down", "soft", "free", "crack", "patch",
    "keygen", "setup", "install", "update", "driver",
    "official", "online", "mianfei", "green",
)

# 常见低成本/高滥用注册局。**启发式名单，未做统计验证**，只作弱线索加分。
HIGH_RISK_TLDS = frozenset(
    {"top", "xyz", "cc", "tk", "ml", "ga", "cf", "gq", "buzz", "icu", "cyou", "rest", "monster"}
)


def levenshtein(a: str, b: str) -> int:
    """标准编辑距离（插入/删除/替换各计 1）。"""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def homoglyph_hits(a: str, b: str) -> list[dict]:
    """逐位比对同形字。长度不等时不做逐位比对，返回空列表并在调用处说明。"""
    if len(a) != len(b):
        return []
    hits = []
    for pos, (ca, cb) in enumerate(zip(a, b)):
        if ca == cb:
            continue
        for left, right in HOMOGLYPH_PAIRS:
            if {ca, cb} == {left, right} and len(left) == len(right) == 1:
                hits.append({"position": pos, "candidate_char": ca, "official_char": cb})
                break
    return hits


def split_domain(domain: str) -> tuple[str, str]:
    """返回 (可注册标签, 顶级域)。只取最后一段作为 TLD，不处理二级公共后缀（够用即可）。"""
    d = domain.strip().lower().rstrip(".")
    if d.startswith("www."):
        d = d[4:]
    parts = d.split(".")
    if len(parts) < 2:
        return d, ""
    return parts[0], parts[-1]


def analyze(candidate: str, official: str | None = None, brand_label: str | None = None) -> dict:
    """域名特征分析。返回 raw_value 级事实 + 分项贡献 + screen_score。"""
    official = (official or "").strip().lower().rstrip(".")
    baseline_known = bool(official)
    brand_label = (brand_label or (split_domain(official)[0] if official else "")).lower()
    try:
        ipaddress.ip_address(candidate)
    except ValueError:
        pass
    else:
        return {
            "candidate": candidate,
            "official": official,
            "brand_label": brand_label,
            "candidate_label": candidate,
            "candidate_tld": "",
            "official_tld": split_domain(official)[1],
            "baseline_known": baseline_known,
            "breakdown": [],
            "screen_score_raw": 0,
            "screen_score": 0,
            "capped": False,
            "level": 1 if baseline_known else 2,
            "rule_version": RULE_VERSION,
        }
    cand_label, cand_tld = split_domain(candidate)
    off_label, off_tld = split_domain(official)

    distance = levenshtein(cand_label, off_label) if baseline_known else None
    hits = homoglyph_hits(cand_label, off_label) if baseline_known else []
    same_label = baseline_known and cand_label == off_label

    breakdown: list[dict] = []

    def add(name: str, raw, weight: int, reason: str) -> None:
        breakdown.append({"name": name, "raw_value": raw, "weight": weight,
                          "weighted": weight, "reason": reason})

    edit_weight = EDIT_WEIGHTS.get(distance, 0) if distance is not None else 0
    if edit_weight:
        add("domain_edit_distance", {"official_label": off_label, "candidate_label": cand_label,
                                     "distance": distance}, edit_weight,
            f"编辑距离 {distance}，按权重表记 {edit_weight} 分")

    if hits:
        add("homoglyph_substitution", hits, HOMOGLYPH_BONUS,
            f"差异位置命中同形字表：{', '.join(h['official_char'] + '↔' + h['candidate_char'] for h in hits)}")

    affix_hits = [a for a in SUSPICIOUS_AFFIXES if a in cand_label]
    brand_token = bool(baseline_known and brand_label and brand_label in cand_label and not same_label)

    # 换 TLD 只在与品牌存在关联时才算线索：否则任何 .cn/.org 站点都会凭空得 15 分。
    related = baseline_known and (distance <= 3 or brand_token or bool(affix_hits))
    tld_mismatch = cand_tld != off_tld
    if tld_mismatch and related:
        extra = TLD_HIGH_RISK_EXTRA if cand_tld in HIGH_RISK_TLDS else 0
        add("tld_mismatch", {"candidate_tld": cand_tld, "official_tld": off_tld,
                             "in_high_risk_list": cand_tld in HIGH_RISK_TLDS},
            TLD_MISMATCH_WEIGHT + extra,
            f"顶级域由 .{off_tld} 变为 .{cand_tld}" + ("，且命中高风险 TLD 启发式名单" if extra else ""))

    if affix_hits:
        add("suspicious_affix", affix_hits, SUSPICIOUS_AFFIX_WEIGHT,
            f"标签含分发站词根：{', '.join(affix_hits)}")

    if brand_token:
        add("brand_token_present", {"brand_label": brand_label, "candidate_label": cand_label},
            BRAND_TOKEN_WEIGHT, "标签完整包含品牌词但不是官方标签，常见于分发/镜像站")

    raw_total = sum(item["weighted"] for item in breakdown)
    score = min(raw_total, MAX_SCORE)

    return {
        "candidate": candidate,
        "official": official,
        "brand_label": brand_label,
        "candidate_label": cand_label,
        "candidate_tld": cand_tld,
        "official_tld": off_tld,
        "baseline_known": baseline_known,
        "breakdown": breakdown,
        "screen_score_raw": raw_total,
        "screen_score": score,
        "capped": raw_total > MAX_SCORE,
        "level": level_from_score(score) if baseline_known else max(2, level_from_score(score)),
        "rule_version": RULE_VERSION,
    }


def level_from_score(score: int) -> int:
    """三级调度档位。1=只做域名特征，2=抓 head，3=结构比对 + Self-Loop。"""
    if score < FETCH_THRESHOLD:
        return 1
    if score < DEEP_THRESHOLD:
        return 2
    return 3
