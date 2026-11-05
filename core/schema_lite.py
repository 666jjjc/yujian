"""零依赖 JSON Schema 子集校验器。

为什么不用 jsonschema 库：比赛演示机要求"干净机器一次装好不报错"（白皮书附录 B，11/16）。
本项目只需要 schema 里出现的几个关键字，自己实现 80 行比多一个 pip 依赖更稳。
支持的子集：type / const / enum / properties / required / additionalProperties(false) /
items / minItems / uniqueItems / minLength / minimum / maximum / pattern / $ref(本地 #/definitions/*)。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def _resolve(schema, root):
    """展开本地 $ref，最多 20 层，防止循环引用。"""
    hops = 0
    while isinstance(schema, dict) and "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/"):
            raise ValueError(f"只支持本地 $ref，收到: {ref}")
        node = root
        for part in ref[2:].split("/"):
            node = node[part]
        schema = node
        hops += 1
        if hops > 20:
            raise ValueError(f"$ref 层级过深，可能存在循环: {ref}")
    return schema


def validate(instance, schema, root=None, path="$"):
    """返回错误信息列表，空列表表示通过。"""
    root = root if root is not None else schema
    schema = _resolve(schema, root)
    errors = []

    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: 必须等于 {schema['const']!r}，实际 {instance!r}")

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: 必须是 {schema['enum']} 之一，实际 {instance!r}")

    expected = schema.get("type")
    if expected:
        checker = _TYPES.get(expected)
        if checker is None:
            raise ValueError(f"未知 type: {expected}")
        if not checker(instance):
            errors.append(f"{path}: 类型应为 {expected}，实际 {type(instance).__name__}")
            return errors  # 类型不符，后续关键字没有意义

    if isinstance(instance, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in instance:
                errors.append(f"{path}: 缺少必填字段 {key!r}")
        if schema.get("additionalProperties") is False:
            for key in instance:
                if key not in props:
                    errors.append(f"{path}: 不允许的额外字段 {key!r}")
        for key, sub in props.items():
            if key in instance:
                errors.extend(validate(instance[key], sub, root, f"{path}.{key}"))

    if isinstance(instance, list):
        items = schema.get("items")
        if items is not None:
            for i, item in enumerate(instance):
                errors.extend(validate(item, items, root, f"{path}[{i}]"))
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: 至少 {schema['minItems']} 项，实际 {len(instance)}")
        if schema.get("uniqueItems") and len(set(map(json.dumps, instance))) != len(instance):
            errors.append(f"{path}: 存在重复项")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: 长度至少 {schema['minLength']}，实际 {len(instance)}")
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append(f"{path}: 不匹配 pattern {schema['pattern']!r}，实际 {instance!r}")

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: 不得小于 {schema['minimum']}，实际 {instance}")
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append(f"{path}: 不得大于 {schema['maximum']}，实际 {instance}")

    return errors


_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_schema(name: str, schema_dir: Path | str | None = None) -> dict:
    base = Path(schema_dir) if schema_dir else _PROJECT_ROOT / "schema"
    path = base / f"{name}.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


def validate_file(instance, name: str, schema_dir: Path | str | None = None) -> list[str]:
    return validate(instance, load_schema(name, schema_dir))
