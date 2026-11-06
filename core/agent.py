"""OpenAI-compatible planner call with schema validation and bounded fallback."""

from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from core.schema_lite import load_schema, validate


def _endpoint(base_url: str) -> str:
    parsed = urlparse(base_url.strip())
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise ValueError("模型服务地址必须是有效的 http(s) URL")
    if parsed.scheme != "https" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("非本机模型服务必须使用 HTTPS")
    return base_url.rstrip("/") + "/chat/completions"


def plan_team(api_key: str, base_url: str, model: str, official_domain: str,
              brand_label: str, candidates: list[str], timeout: float = 30) -> dict:
    if not api_key.strip():
        raise ValueError("启用 Agent 时必须填写 API Key")
    if not model.strip():
        raise ValueError("启用 Agent 时必须填写模型名称")
    endpoint = _endpoint(base_url)
    payload = {
        "model": model.strip(),
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": (
                "你是域鉴核验平台的团队规划 Agent。仅根据输入生成 JSON 对象，不调用工具、不作风险结论。"
                "按 team_plan schema 返回：type 固定 team_plan；task 为 brand_scan:<brand>；"
                "members 从 retriever, collector, judge, reporter 中选择；rationale 简短说明。"
                "不得添加其他字段。"
            )},
            {"role": "user", "content": json.dumps({
                "brand": brand_label, "official_domain": official_domain,
                "candidate_domains": candidates,
            }, ensure_ascii=False)},
        ],
    }
    request = Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers={
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(f"模型服务返回 HTTP {exc.code}") from exc
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"模型服务连接失败：{exc}") from exc

    try:
        content = body["choices"][0]["message"]["content"]
        plan = json.loads(content)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("模型未返回有效 JSON 对象") from exc
    errors = validate(plan, load_schema("team_plan"))
    if errors:
        raise ValueError("模型 team_plan 不符合 schema: " + "; ".join(errors))
    if plan["task"] != f"brand_scan:{brand_label}":
        raise ValueError("模型 team_plan task 与本次品牌不匹配")
    return plan
