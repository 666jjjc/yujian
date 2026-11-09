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


def validate_agent_config(api_key: str, base_url: str, model: str) -> tuple[str, str, str]:
    """Validate local configuration before starting the rule pipeline."""
    key = api_key.strip()
    model_name = model.strip()
    if not key:
        raise ValueError("启用 Agent 时必须填写 API Key")
    if any(char.isspace() for char in key):
        raise ValueError("API Key 不能包含空格或换行")
    if not model_name:
        raise ValueError("启用 Agent 时必须填写模型名称")
    return key, _endpoint(base_url), model_name


def plan_team(api_key: str, base_url: str, model: str, official_domain: str,
              brand_label: str, candidates: list[str], timeout: float = 30) -> dict:
    api_key, endpoint, model = validate_agent_config(api_key, base_url, model)
    expected_task = (f"brand_scan:{brand_label}" if brand_label
                     else f"site_scan:{candidates[0]}")
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": 300,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": (
                "你是域鉴核验平台的团队规划 Agent。仅根据输入生成 JSON 对象，不调用工具、不作风险结论。"
                "按 team_plan schema 返回：type 固定 team_plan；task 必须等于输入中的 expected_task；"
                "members 从 retriever, collector, judge, reporter 中选择；rationale 简短说明。"
                "不得添加其他字段。"
            )},
            {"role": "user", "content": json.dumps({
                "brand": brand_label, "official_domain": official_domain,
                "candidate_domains": candidates, "expected_task": expected_task,
            }, ensure_ascii=False)},
        ],
    }
    request = Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers={
        "Authorization": f"Bearer {api_key}",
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
    if plan["task"] != expected_task:
        raise ValueError("模型 team_plan task 与本次核验任务不匹配")
    return plan


def test_model_connection(api_key: str, base_url: str, model: str, timeout: float = 10) -> dict:
    """Send a minimal chat request to verify credentials and model availability."""
    api_key, endpoint, model = validate_agent_config(api_key, base_url, model)
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": 16,
        "messages": [
            {"role": "system", "content": "You are a connection check. Reply with OK only."},
            {"role": "user", "content": "OK"},
        ],
    }
    request = Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers={
        "Authorization": f"Bearer {api_key}",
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
        reply = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("模型服务返回格式无法识别") from exc
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("模型服务没有返回文字响应")
    return {"model": model, "reply": reply.strip()[:120]}
