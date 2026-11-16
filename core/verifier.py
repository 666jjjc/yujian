"""独立验证器（纯代码，不是 Agent）。

白皮书 §2.7.2 三条硬规则：
1. verified 字段只由这里写入，模型无权修改；
2. 报告只能引用已存在的 evidence_ref；
3. 任何一条 signal 验证失败 → 从评分中剔除，不许"修补"后重试。
"""

from __future__ import annotations

import json

from core.evidence import EvidenceStore
from domain.features import homoglyph_hits, levenshtein, split_domain


class Unverifiable(Exception):
    """证据不存在 / 哈希不匹配 —— 属于"根本没资格验证"，与"验证不通过"不同。"""


def _load_facts(store: EvidenceStore, ev_id: str) -> dict:
    """从证据里读出域名事实。标签与 TLD 一律从证据重新切分，不采用 signal 里的说法。"""
    text = store.read_text(ev_id)
    if text is None:
        raise Unverifiable(f"证据 {ev_id} 不存在")
    try:
        facts = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Unverifiable(f"证据 {ev_id} 不是合法事实 JSON: {exc}") from exc
    for key in ("candidate", "official", "brand_label"):
        if key not in facts:
            raise Unverifiable(f"证据 {ev_id} 缺少字段 {key}")
    facts["candidate_label"], facts["candidate_tld"] = split_domain(facts["candidate"])
    facts["official_label"], facts["official_tld"] = split_domain(facts["official"])
    return facts


def _check_domain_edit_distance(raw_value, facts) -> tuple[bool, str]:
    actual = levenshtein(facts["candidate_label"], facts["official_label"])
    if actual != raw_value["distance"]:
        return False, f"距离无法复算：复算 {actual} ≠ 信号 {raw_value['distance']}"
    return True, "ok"


def _check_homoglyph_substitution(raw_value, facts) -> tuple[bool, str]:
    actual = homoglyph_hits(facts["candidate_label"], facts["official_label"])
    key = lambda h: (h["position"], h["candidate_char"], h["official_char"])
    if {key(h) for h in actual} != {key(h) for h in raw_value}:
        return False, "同形字命中位置不符"
    return True, "ok"


def _check_tld_mismatch(raw_value, facts) -> tuple[bool, str]:
    if facts["candidate_tld"] != raw_value["candidate_tld"]:
        return False, "候选 TLD 与证据不符"
    if facts["official_tld"] != raw_value["official_tld"]:
        return False, "官方 TLD 与证据不符"
    return True, "ok"


def _check_brand_token_present(raw_value, facts) -> tuple[bool, str]:
    brand = facts["brand_label"]
    cand_label, _ = split_domain(facts["candidate"])
    off_label, _ = split_domain(facts["official"])
    expected = brand in cand_label and cand_label != off_label
    if expected is not True:
        return False, "品牌词包含关系与证据不符"
    return True, "ok"


def _check_suspicious_affix(raw_value, facts) -> tuple[bool, str]:
    from domain.features import SUSPICIOUS_AFFIXES
    cand_label, _ = split_domain(facts["candidate"])
    actual = [a for a in SUSPICIOUS_AFFIXES if a in cand_label]
    if sorted(actual) != sorted(raw_value):
        return False, "词根命中与证据不符"
    return True, "ok"


def _check_page_keyword(raw_value, store: EvidenceStore, ev_id: str) -> tuple[bool, str]:
    text = store.read_text(ev_id)
    if text is None:
        raise Unverifiable(f"证据 {ev_id} 不存在")
    for hit in raw_value:
        chunk = text[hit["offset"]: hit["offset"] + hit["length"]]
        if chunk != hit["word"]:
            return False, f"关键词位置不符：{hit['word']!r} 在 offset {hit['offset']} 处实为 {chunk!r}"
    return True, "ok"


_DOMAIN_CHECKS = {
    "domain_edit_distance": _check_domain_edit_distance,
    "homoglyph_substitution": _check_homoglyph_substitution,
    "tld_mismatch": _check_tld_mismatch,
    "brand_token_present": _check_brand_token_present,
    "suspicious_affix": _check_suspicious_affix,
}


def verify_signal(signal: dict, store: EvidenceStore) -> tuple[bool, str]:
    ev_id = signal["evidence_ref"]
    if store.read(ev_id) is None:
        raise Unverifiable(f"证据 {ev_id} 不存在")
    if not store.hash_ok(ev_id):
        return False, "哈希不匹配（内容被改动过）"

    name = signal["name"]
    if name in ("html_external_form", "html_hidden_form"):
        from core.hearing import HTML_WEIGHTS, html_signal_values
        ref = store.records[ev_id]
        if ref.get("note") != "raw_html":
            return False, "HTML 信号没有引用原始 HTML"
        actual = html_signal_values(store.read_text(ev_id), ref["source_url"])[name]
        if not actual or actual != signal["raw_value"]:
            return False, "HTML 特征无法复算"
        if signal["weight"] != HTML_WEIGHTS[name] or signal["weighted"] != HTML_WEIGHTS[name]:
            return False, "HTML 风险贡献不符合规则版本"
        return True, "ok"
    if name == "page_keyword":
        return _check_page_keyword(signal["raw_value"], store, ev_id)
    check = _DOMAIN_CHECKS.get(name)
    if check is None:
        raise Unverifiable(f"没有针对 {name} 的验证规则")
    facts = _load_facts(store, ev_id)
    return check(signal["raw_value"], facts)


def verify_chain(chain: dict, store: EvidenceStore, depth: int = 2,
                 fetch_failed: bool = False) -> dict:
    """就地校验每条 signal，并把 verified 写回。返回统计。

    depth / fetch_failed 参与状态判定：只做了域名特征（depth=1）、或页面抓取失败时，
    页面证据根本没取到，不能叫 complete（白皮书 §2.8）。
    """
    results = []
    score = 0
    failed = 0
    unverifiable = 0

    for signal in chain["signals"]:
        try:
            ok, note = verify_signal(signal, store)
        except Unverifiable as exc:
            ok, note = False, f"unverifiable: {exc}"
            unverifiable += 1
        else:
            if not ok:
                failed += 1
        signal["verified"] = ok
        signal["verify_note"] = note
        results.append({"name": signal["name"], "verified": ok, "note": note})
        if ok:
            score += signal["weighted"]

    chain["heuristic_score"] = min(score, 100)
    if failed:
        chain["evidence_status"] = "conflicting"
    elif unverifiable or depth < 2 or fetch_failed:
        chain["evidence_status"] = "incomplete"
    else:
        chain["evidence_status"] = "complete"
    return {"results": results, "verified_score": chain["heuristic_score"]}
