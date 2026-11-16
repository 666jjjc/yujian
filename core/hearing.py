"""Court orchestration: four specialists, bounded supplements, guarded judgement."""

from __future__ import annotations

import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

from core.agent import validate_agent_config
from core.audit import AuditLog
from core.court_models import call_court_model, validate_model_output
from core.decide import finalize
from core.evidence import EvidenceStore
from core.pipeline import DISCLAIMER, build_chain
from core.verifier import verify_chain
from core.web_evidence import PublicPageFetcher, normalize_url, parse_page
from domain import features

SPECIALISTS = ("url", "html", "semantic", "brand")
NAMES = {"url": "URL 分析", "html": "HTML 结构", "semantic": "内容语义",
         "brand": "品牌仿冒", "moderator": "Moderator", "judge": "Judge"}
STATUS = {"suspicious": "可疑", "clear": "未见异常", "insufficient": "未验证"}
HTML_WEIGHTS = {"html_external_form": 25, "html_hidden_form": 10}


def validate_hearing_request(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("请求必须是 JSON 对象")
    url = normalize_url(payload.get("url"))
    official = payload.get("official_domain", "")
    if not isinstance(official, str):
        raise ValueError("官方参考域名格式错误")
    if official.strip():
        official = urlsplit(normalize_url(official)).hostname
    mode = payload.get("run_mode", "offline_fixture")
    if mode not in ("offline_fixture", "live"):
        raise ValueError("无效的取证模式")
    enabled = payload.get("agent_enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError("agent_enabled 必须为布尔值")
    config = None
    if enabled:
        config = {key: payload.get(key) for key in ("api_key", "api_base_url", "model")}
        if any(not isinstance(value, str) for value in config.values()):
            raise ValueError("模型设置不完整")
        validate_agent_config(**{key: config[key] for key in ("api_key", "model")},
                              base_url=config["api_base_url"])
    return {"url": url, "official": official.strip(), "run_mode": mode, "config": config}


def html_signal_values(html: str, url: str) -> dict:
    facts = parse_page(html, url)
    return {"html_external_form": facts["external_forms"],
            "html_hidden_form": facts["hidden_forms"]}


def _rule_finding(role: str, chain: dict, refs: dict, page: dict | None) -> dict:
    domain_signals = [signal for signal in chain["signals"]
                      if signal["name"] not in ("page_keyword", *HTML_WEIGHTS)]
    selected = {
        "url": domain_signals,
        "html": [signal for signal in chain["signals"] if signal["name"] in HTML_WEIGHTS],
        "semantic": [signal for signal in chain["signals"] if signal["name"] == "page_keyword"],
        "brand": [signal for signal in domain_signals if signal["name"] != "suspicious_affix"],
    }[role]
    missing = ((role == "html" and "html" not in refs)
               or (role == "semantic" and "page" not in refs)
               or (role == "brand" and not chain["baseline_known"]))
    if missing:
        summary = {"html": "没有取得原始 HTML，无法检查表单和页面结构。",
                   "semantic": "没有取得页面正文，无法分析内容话术。",
                   "brand": "未提供官方参考域名，无法核对品牌身份；未做视觉分析。"}[role]
        return {"assessment": "insufficient", "summary": summary, "evidence_refs": []}
    if selected:
        return {"assessment": "suspicious",
                "summary": "；".join(signal["judge"] for signal in selected)[:450]
                + "。这些是风险线索，不能单独证明仿冒。",
                "evidence_refs": list(dict.fromkeys(signal["evidence_ref"] for signal in selected))}
    summary = {
        "url": "当前域名规则未发现异常；没有官方基准时不作相似品牌判定。",
        "html": "当前 HTML 规则未命中隐藏表单或跨域提交，未执行脚本或登录。",
        "semantic": "已取得的正文未命中当前下载诱导词表，未命中不代表安全。",
        "brand": "未见域名侧品牌异常；没有验证授权关系或 Logo。",
    }[role]
    ref = refs.get("html" if role == "html" else "page" if role == "semantic" else "facts")
    return {"assessment": "clear", "summary": summary, "evidence_refs": [ref] if ref else []}


def execute_hearing(payload: object, data_root: Path, pages_dir: Path,
                    progress=None, page_provider=None, model_call=None) -> dict:
    request = validate_hearing_request(payload)
    model_call = model_call or call_court_model
    hearing_id = uuid.uuid4().hex
    out_dir = Path(data_root) / hearing_id
    out_dir.mkdir(parents=True, exist_ok=False)
    audit = AuditLog(out_dir / "audit.jsonl")
    store = EvidenceStore(out_dir / "evidence")
    events: list[dict] = []
    degraded_roles: set[str] = set()
    started = time.monotonic()
    config = request["config"]
    refs: dict[str, str] = {}

    def emit(kind: str, agent: str, phase: str, text: str, round_number=1, **extra):
        event = {"seq": len(events) + 1, "type": kind, "agent": agent, "phase": phase,
                 "text": text, "round": round_number, **extra}
        events.append(event)
        audit.log("court_event", payload=event)
        if progress:
            progress(event)

    def model(role: str, context: dict) -> tuple[dict | None, str | None]:
        if not config:
            return None, None
        try:
            output = model_call(role, context, config)
            validate_model_output(role, output, context)
            return output, None
        except (ValueError, RuntimeError, OSError, TypeError, KeyError) as exc:
            # Do not persist provider exception bodies, credentials, or request headers.
            return None, "模型输出不合规" if isinstance(exc, (ValueError, TypeError, KeyError)) else "模型服务不可用"

    def record_model(role: str, output: dict | None, error: str | None, round_number: int):
        if config:
            audit.log("model_decision", agent=role, round=round_number,
                      model=config["model"], output=output, fallback=output is None, error=error)
            if error:
                degraded_roles.add(role)
                emit("fallback", role, role if role != "judge" else "verdict",
                     f"{NAMES[role]}：{error}，使用证据规则完成本环节。", round_number)

    emit("speech", "judge", "opening", "开庭。先收集可核验材料，请四位专家分别检查证据。",
         run_mode=request["run_mode"], model_enabled=bool(config))
    target = urlsplit(request["url"]).hostname
    official = request["official"]
    brand_label = features.split_domain(official)[0] if official else ""
    analysis = features.analyze(target, official, brand_label)
    refs["facts"] = store.add_facts(
        {"official": official, "candidate": target, "brand_label": brand_label},
        request["url"], "domain_facts")["id"]
    page = None
    fetch_error = None
    fetcher = None
    if request["run_mode"] == "live":
        emit("tool_start", "moderator", "opening", "正在检查公网地址、robots.txt 并读取受限页面。")
        fetcher = PublicPageFetcher()
        try:
            page = (page_provider or fetcher)(request["url"])
        except (ValueError, RuntimeError, OSError, HTTPException) as exc:
            fetch_error = str(exc)[:200]
    else:
        emit("tool_start", "moderator", "opening", "读取离线样本；本次不会访问目标网站。")
        html_path = Path(pages_dir) / f"{target}.html"
        text_path = Path(pages_dir) / f"{target}.txt"
        if html_path.exists():
            html = html_path.read_text(encoding="utf-8")
            page = {"url": request["url"], "html": html,
                    "text": parse_page(html, request["url"])["text"]}
        elif text_path.exists():
            page = {"url": request["url"], "text": text_path.read_text(encoding="utf-8")}
        else:
            fetch_error = "没有匹配该域名的离线页面样本"
    if page:
        refs["page"] = store.add_text(page["text"], page["url"], "page_text")["id"]
        if page.get("html") is not None:
            refs["html"] = store.add_text(page["html"], page["url"], "raw_html")["id"]
    emit("tool_result", "moderator", "opening",
         "页面材料已冻结，四位专家将共享同一份证据。" if page
         else f"页面取证未完成：{fetch_error}。相关专家将保留判断。",
         evidence_refs=list(refs.values()))
    audit.log("tool_call", tool="collect_page", args={"url": request["url"], "mode": request["run_mode"]},
              result={"ok": page is not None, "error": fetch_error, "evidence_refs": list(refs.values())})

    chain = build_chain(target, official, analysis, refs["facts"],
                        page["text"] if page else None, refs.get("page"), 2,
                        "online" if config else "degraded", request["run_mode"])
    chain["rule_version"] += "+court-1"
    if "html" in refs:
        values = html_signal_values(page["html"], page["url"])
        for name, raw in values.items():
            if raw:
                chain["signals"].append({
                    "name": name, "raw_value": raw, "weight": HTML_WEIGHTS[name],
                    "weighted": HTML_WEIGHTS[name], "verified": False,
                    "judge": "HTML 存在跨域表单提交目标" if name == "html_external_form" else "HTML 存在隐藏表单",
                    "evidence_ref": refs["html"],
                })

    def evidence_context(role: str) -> list[dict]:
        keys = {"url": ("facts",), "html": ("html", "links"),
                "semantic": ("page", "footer"), "brand": ("facts", "page", "links", "footer")}.get(role, tuple(refs))
        return [{"id": refs[key], "content": (store.read_text(refs[key]) or "")[:16000]}
                for key in keys if key in refs]

    findings: dict[str, dict] = {}
    moderator_history: list[dict] = []
    supplements: list[dict] = []
    used_tools: set[str] = set()
    for round_number in (1, 2):
        contexts = {role: {"url": request["url"], "official_domain": official,
                           "round": round_number, "evidence": evidence_context(role),
                           "previous_findings": list(findings.values()),
                           "moderator_feedback": moderator_history[-1:]}
                    for role in SPECIALISTS}
        outputs = {}
        for role in SPECIALISTS:
            emit("agent_start", role, role, f"{NAMES[role]}正在核验第 {round_number} 轮材料。", round_number)
        if config:
            with ThreadPoolExecutor(max_workers=4, thread_name_prefix="court-expert") as pool:
                futures = {}
                for role in SPECIALISTS:
                    missing = ((role == "html" and "html" not in refs)
                               or (role == "semantic" and "page" not in refs)
                               or (role == "brand" and not official))
                    if not missing:
                        futures[pool.submit(model, role, contexts[role])] = role
                for future in as_completed(futures):
                    role = futures[future]
                    outputs[role] = future.result()
        for role in SPECIALISTS:
            output, error = outputs.get(role, (None, None))
            if role in outputs:
                record_model(role, output, error, round_number)
            rule = _rule_finding(role, chain, refs, page)
            if output:
                finding = {**output, "evidence_refs": list(dict.fromkeys(
                    citation["evidence_ref"] for citation in output["citations"]))}
            else:
                finding = rule
            finding.update(agent=role, name=NAMES[role], status=STATUS[finding["assessment"]],
                           source="model" if output else "fallback" if error else "rule", round=round_number)
            findings[role] = finding
            emit("finding", role, role, finding["summary"], round_number, finding=finding)

        allowed_tools = ([tool for tool in ("inspect_links", "inspect_footer") if tool not in used_tools]
                         if "html" in refs and round_number < 2 else [])
        context = {"findings": list(findings.values()), "allowed_tools": allowed_tools,
                   "evidence": evidence_context("moderator"), "round": round_number}
        emit("agent_start", "moderator", "moderator", "Moderator 正在检查分歧与证据缺口。", round_number)
        output, error = model("moderator", context)
        record_model("moderator", output, error, round_number)
        assessments = {item["assessment"] for item in findings.values()}
        needs_supplement = len(assessments) > 1 and bool(allowed_tools)
        decision = output or {
            "summary": ("不同视角存在分歧，补充表单与链接事实后再核验。" if needs_supplement else
                        "会审完成；未验证项继续保留，意见一致也不能替代证据校验。"),
            "action": "supplement" if needs_supplement else "conclude",
            "tool": allowed_tools[0] if needs_supplement else "none",
            "reason": "按证据缺口和最多两轮的预算选择后续动作",
        }
        decision = {**decision, "round": round_number,
                    "source": "model" if output else "fallback" if error else "rule"}
        moderator_history.append(decision)
        emit("speech", "moderator", "moderator", decision["summary"], round_number,
             decision=decision)
        if decision["action"] != "supplement":
            break
        tool = decision["tool"]
        used_tools.add(tool)
        emit("tool_start", "moderator", "moderator", f"执行补证：{tool}。", round_number)
        parsed = parse_page(page["html"], page["url"])
        if tool == "inspect_links":
            content = json.dumps({key: parsed[key] for key in ("links", "forms", "external_forms")},
                                 ensure_ascii=False, sort_keys=True)
            ref_key = "links"
        else:
            content = parsed["text"][-6000:] or "页面没有可提取的正文"
            ref_key = "footer"
        refs[ref_key] = store.add_text(content, page["url"], tool)["id"]
        supplement = {"tool": tool, "round": round_number, "evidence_ref": refs[ref_key],
                      "source_ref": refs["html"], "reason": decision["reason"]}
        supplements.append(supplement)
        audit.log("tool_call", tool=tool, args={"source_ref": refs["html"]}, result=supplement)
        emit("tool_result", "moderator", "moderator", "补充证据已保存，进入下一轮交叉核验。",
             round_number, evidence_refs=[refs[ref_key]])

    emit("agent_start", "judge", "verdict", "Judge 等待独立验证器复算证据与风险分。", round_number)
    stats = verify_chain(chain, store, depth=2, fetch_failed=page is None)
    finalize(chain, 2)
    if page and chain["evidence_status"] == "complete" and chain["heuristic_score"] == 0:
        chain["conclusion"] = "not_triggered"
    chain["self_loop_rounds"] = len(supplements)
    audit.log("verify_result", target=target, results=stats["results"], evidence_status=chain["evidence_status"])
    audit.log("score_calc", target=target, rule_version=chain["rule_version"],
              signals=chain["signals"], score=chain["heuristic_score"])
    guardrail = {key: chain[key] for key in ("conclusion", "evidence_status", "heuristic_score")}
    context = {"guardrail": guardrail, "findings": list(findings.values()),
               "moderator": moderator_history, "evidence": evidence_context("judge")}
    output, error = model("judge", context)
    record_model("judge", output, error, round_number)
    conclusion = chain["conclusion"]
    titles = {"suspect": "发现风险线索，建议人工复核", "undetermined": "证据不足，暂不能判断",
              "not_triggered": "当前规则未触发明显风险"}
    reason = {"suspect": "已验证的风险线索达到启发式阈值；不构成仿冒或恶意的法律定性。",
              "undetermined": "材料不完整或线索未达到判定阈值，不能据此认定网站安全。",
              "not_triggered": "已取得的证据未触发当前规则；不代表网站或下载文件安全。"}[conclusion]
    if output:
        reason += " " + output["summary"]
    decision_mode = "online" if config and not degraded_roles else "mixed" if config else "degraded"
    chain["decision_mode"] = decision_mode
    verdict = {**guardrail, "result": titles[conclusion], "reasoning": reason,
               "source": "model" if output else "fallback" if error else "rule"}
    emit("verdict", "judge", "verdict", reason, round_number, verdict=verdict)
    store.save()
    result = {
        "hearing_id": hearing_id, "url": request["url"], "official_domain": official,
        "run_mode": request["run_mode"], "decision_mode": decision_mode,
        "model_enabled": bool(config), "degraded_roles": sorted(degraded_roles),
        "findings": [findings[role] for role in SPECIALISTS], "moderator": moderator_history,
        "supplements": supplements, "verdict": verdict, "chain": chain,
        "evidence": [{**item, "content": store.read_text(item["id"])} for item in store.records.values()],
        "events": events, "disclaimer": DISCLAIMER, "fetch_error": fetch_error,
        "requests_used": fetcher.used if fetcher else 0,
        "duration_ms": round((time.monotonic() - started) * 1000),
    }
    (out_dir / "hearing.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
