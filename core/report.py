"""Professional report projection built from verified scan outputs."""

from __future__ import annotations

from datetime import datetime, timezone

SIGNAL_LABELS = {
    "domain_edit_distance": "域名编辑距离异常",
    "homoglyph_substitution": "同形字符替换",
    "tld_mismatch": "顶级域不一致",
    "brand_token_present": "非官方域名包含品牌词",
    "suspicious_affix": "可疑分发词根",
    "page_keyword": "页面诱导性关键词",
}

FUNCTION_TERMS = ("下载", "安装", "解压", "网盘", "立即", "高速", "按钮", "注册")
AD_TERMS = ("广告", "推广", "弹窗", "高速下载", "立即下载", "网盘", "破解版", "免安装")


def _dimension(key: str, title: str, value: str, tone: str, basis: str, advice: str) -> dict:
    return {
        "key": key, "title": title, "value": value, "tone": tone,
        "basis": basis, "advice": advice,
    }


def _page_evidence(evidence: list[dict]) -> dict | None:
    return next((item for item in evidence if item.get("note") == "page_text"), None)


def _overall(verdict: dict) -> dict:
    if verdict["conclusion"] == "suspect":
        return {
            "value": "高风险，建议停止操作", "tone": "danger",
            "summary": "已验证的风险信号达到警戒阈值，建议停止下载、登录或授权。",
        }
    if verdict["conclusion"] == "undetermined":
        return {
            "value": "证据不足，需要人工复核", "tone": "warning",
            "summary": "当前证据无法支持安全或恶意定性，不应将“无法判断”理解为安全。",
        }
    return {
        "value": "未触发高风险阈值", "tone": "neutral",
        "summary": "初筛未触发深度风险阈值，但仍需核对来源、下载内容和授权行为。",
    }


def build_report(scan_result: dict) -> dict:
    verdict = scan_result["verdicts"][0]
    scored = scan_result["scored"][0] if scan_result.get("scored") else {}
    evidence = scan_result.get("evidence", [])
    signals = verdict.get("signals", [])
    signal_names = {signal["name"] for signal in signals}
    page = _page_evidence(evidence)
    page_text = (page or {}).get("content") or ""
    function_hits = sorted({term for term in FUNCTION_TERMS if term in page_text})
    ad_hits = sorted({term for term in AD_TERMS if term in page_text})
    keyword_signal = next((signal for signal in signals if signal["name"] == "page_keyword"), None)
    identity_names = signal_names & {
        "domain_edit_distance", "homoglyph_substitution", "tld_mismatch",
        "brand_token_present",
    }

    if page:
        function_value = "强" if len(function_hits) >= 3 else "一般" if function_hits else "弱"
        function_basis = (f"页面样本可读取，识别到 {len(function_hits)} 类功能或操作词："
                          + ("、".join(function_hits) if function_hits else "未发现明确操作入口"))
        function_advice = "功能呈现完整不等于来源可信，下载前仍需核对域名、签名与文件来源。"
    else:
        function_value = "未验证"
        function_basis = "本次未取得可读取的页面样本，无法判断网站功能是否真实可用。"
        function_advice = "请人工打开页面核对核心功能，避免仅凭页面外观作判断。"

    keyword_hits = len(keyword_signal.get("raw_value", [])) if keyword_signal else 0
    if page and (keyword_hits >= 2 or len(ad_hits) >= 2):
        ad_value, ad_tone = "是，高风险", "danger"
        ad_basis = f"页面样本命中 {max(keyword_hits, len(ad_hits))} 处广告、破解或下载诱导线索。"
        ad_advice = "不要点击高速下载、弹窗或推广按钮，优先返回官方渠道。"
    elif page and (keyword_hits or ad_hits):
        ad_value, ad_tone = "存在诱导线索", "warning"
        ad_basis = "页面存在弱诱导词，但单独不足以完成风险定性。"
        ad_advice = "区分真实下载入口与推广入口，不要关闭安全软件或授予额外权限。"
    elif page:
        ad_value, ad_tone = "未见高危线索", "neutral"
        ad_basis = "已读取的页面样本未命中当前规则库中的高危广告或诱导词。"
        ad_advice = "规则未命中不等于无广告风险，仍需观察跳转、弹窗和下载目标。"
    else:
        ad_value, ad_tone = "未验证", "warning"
        ad_basis = "缺少页面样本，无法检查广告、弹窗或下载诱导。"
        ad_advice = "建议在隔离环境中人工检查页面跳转和按钮去向。"

    if not verdict["baseline_known"]:
        identity_value, identity_tone = "未建立官方基准", "warning"
        identity_basis = "未提供官方参考域名，因此未执行品牌仿冒与相似域名比对。"
        identity_advice = "找到官网后补充官方域名，再进行一次品牌一致性核验。"
    elif identity_names:
        identity_value, identity_tone = "存在异常", "danger"
        identity_basis = f"命中 {len(identity_names)} 类域名或品牌一致性风险。"
        identity_advice = "不要依赖页面 Logo 或标题，直接从官方渠道重新进入。"
    else:
        identity_value, identity_tone = "未见明显异常", "neutral"
        identity_basis = "域名初筛未命中编辑距离、同形字、品牌词或 TLD 异常。"
        identity_advice = "继续核对证书主体、下载签名和最终跳转域名。"

    download_risk = bool(signal_names & {"page_keyword", "suspicious_affix"})
    if verdict["conclusion"] == "suspect" or (keyword_signal and keyword_signal["weighted"] >= 38):
        download_value, download_tone = "高", "danger"
        download_basis = "已验证的下载诱导或分发线索达到高风险区间。"
        download_advice = "停止下载和运行文件；若已下载，先隔离并校验数字签名与哈希。"
    elif download_risk:
        download_value, download_tone = "中", "warning"
        download_basis = "存在可疑分发词根或页面弱线索，但证据尚不足。"
        download_advice = "不要直接运行下载文件，先核对发布者、签名与官方哈希。"
    elif page:
        download_value, download_tone = "低触发", "neutral"
        download_basis = "当前规则未识别到明确的下载内容风险信号。"
        download_advice = "仍需使用本地安全工具检查文件，报告不替代文件检测。"
    else:
        download_value, download_tone = "未验证", "warning"
        download_basis = "未取得页面或文件样本，无法验证实际下载内容。"
        download_advice = "不要在缺少来源与签名信息时运行任何下载文件。"

    evidence_map = {
        "complete": ("完整", "neutral", "证据引用与指纹校验完成。"),
        "incomplete": ("不完整", "warning", "部分页面或验证材料未取得。"),
        "conflicting": ("存在冲突", "danger", "至少一条证据复算或指纹校验不一致。"),
    }
    evidence_value, evidence_tone, evidence_basis = evidence_map[verdict["evidence_status"]]
    evidence_advice = ("可以追溯每条信号的来源和指纹。" if verdict["evidence_status"] == "complete"
                       else "在补齐证据前保持审慎，不要把当前结果当作安全证明。")

    agent = scan_result.get("agent", {})
    if agent.get("status") == "active":
        agent_value, agent_tone = "模型规划已参与", "neutral"
        agent_basis = "规划 Agent 已生成 team_plan，四类规则 Agent 完成检索、取证、判定与报告。"
    elif agent.get("status") == "fallback":
        agent_value, agent_tone = "已降级协作", "warning"
        agent_basis = (agent.get("message") or "模型规划不可用") + "，规则 Agent 仍完成全部护栏流程。"
    else:
        agent_value, agent_tone = "规则协作完成", "neutral"
        agent_basis = "模型规划未启用，检索、取证、判定与报告由确定性规则 Agent 完成。"

    assessment = [
        _dimension("functionality", "网站功能性", function_value, "neutral", function_basis, function_advice),
        _dimension("advertising", "广告与诱导风险", ad_value, ad_tone, ad_basis, ad_advice),
        _dimension("identity", "域名与品牌一致性", identity_value, identity_tone, identity_basis, identity_advice),
        _dimension("download", "下载与内容风险", download_value, download_tone, download_basis, download_advice),
        _dimension("evidence", "证据完整度", evidence_value, evidence_tone, evidence_basis, evidence_advice),
        _dimension("agents", "多 Agent 协作", agent_value, agent_tone, agent_basis, "风险结论仍由证据护栏决定，模型建议不能绕过验证。"),
    ]

    recommendations = []
    if verdict["conclusion"] == "suspect":
        recommendations.extend([
            "立即停止登录、支付、下载和授权操作。",
            "从官方应用商店、官网书签或可信搜索结果重新进入。",
            "若已下载文件，先隔离并核验发布者签名、哈希和安全扫描结果。",
        ])
    else:
        recommendations.extend([
            "不要把“未触发”或“证据不足”理解为安全证明。",
            "核对域名、证书主体、下载文件发布者和最终跳转地址。",
        ])
    if not verdict["baseline_known"]:
        recommendations.append("补充官方参考域名后重新核验品牌仿冒风险。")
    if verdict["evidence_status"] != "complete":
        recommendations.append("补充页面、跳转或文件证据后再做最终判断。")

    report_evidence = [{
        "id": item.get("id"), "kind": item.get("kind"),
        "source_url": item.get("source_url"), "fetched_at": item.get("fetched_at"),
        "sha256": item.get("sha256"), "note": item.get("note"),
        "excerpt": (item.get("content") or "")[:280],
    } for item in evidence]
    report_signals = [{
        **signal, "label": SIGNAL_LABELS.get(signal["name"], signal["name"]),
    } for signal in signals]

    return {
        "report_id": scan_result["scan_id"],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target": verdict["target"],
        "overall": _overall(verdict),
        "assessment": assessment,
        "recommendations": recommendations,
        "technical": {
            "screen_score": scored.get("screen_score", 0),
            "heuristic_score": verdict["heuristic_score"],
            "conclusion": verdict["conclusion"],
            "evidence_status": verdict["evidence_status"],
            "depth": verdict["depth"],
            "self_loop_rounds": verdict["self_loop_rounds"],
            "baseline_known": verdict["baseline_known"],
            "official": verdict["official"],
            "run_mode": verdict["run_mode"],
            "decision_mode": verdict["decision_mode"],
            "rule_version": verdict["rule_version"],
            "requests_used": scan_result["summary"]["requests_used"],
            "requests_limit": scan_result["summary"]["requests_limit"],
        },
        "signals": report_signals,
        "evidence": report_evidence,
        "audit": scan_result.get("audit", []),
        "agent": scan_result.get("agent", {}),
        "disclaimer": verdict["disclaimer"],
    }
