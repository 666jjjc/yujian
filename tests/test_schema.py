from __future__ import annotations

import unittest

from core.schema_lite import load_schema, validate, validate_file

TEAM_PLAN = {
    "type": "team_plan",
    "task": "brand_scan:example",
    "members": ["retriever", "collector", "judge", "reporter"],
    "rationale": "品牌名明确，需候选池 → 需取证 → 需判定；报告供人工复核，启用",
}

EXEC_PLAN = {
    "type": "exec_plan",
    "steps": [
        {"stage": "domain_features", "tool": "edit_distance", "reason": "同形字风险高"},
        {"stage": "fetch_head", "targets": ["examp1e.com"], "reason": "控制请求数"},
    ],
    "budget": {"requests_used": 0, "requests_limit": 200},
}

HYPOTHESIS = {
    "type": "hypothesis",
    "round": 1,
    "question": "仿冒站常无 ICP 备案，页面底部是否存在备案号？",
    "tool": "fetch_head",
    "tool_args": {"url": "https://examp1e.com/", "depth": 1},
    "expected_signal": "no_icp_record",
    "rationale": "知识库检索到'仿冒站常无备案'，当前证据不足，补一条可验证线索",
}


class SchemaSampleTest(unittest.TestCase):
    def test_team_plan(self):
        self.assertEqual(validate_file(TEAM_PLAN, "team_plan"), [])

    def test_exec_plan(self):
        self.assertEqual(validate_file(EXEC_PLAN, "exec_plan"), [])

    def test_hypothesis(self):
        self.assertEqual(validate_file(HYPOTHESIS, "hypothesis"), [])

    def test_verifier_is_not_vacuous(self):
        """反例必须被拦住，否则 schema 等于没写。"""
        broken = dict(TEAM_PLAN)
        broken.pop("rationale")
        self.assertTrue(validate_file(broken, "team_plan"))

        bad_role = dict(TEAM_PLAN, members=["retriever", "hacker"])
        self.assertTrue(validate_file(bad_role, "team_plan"))

        over_budget = dict(EXEC_PLAN, budget={"requests_used": 0, "requests_limit": 500})
        self.assertTrue(validate_file(over_budget, "exec_plan"))

        too_many_rounds = dict(HYPOTHESIS, round=4)
        self.assertTrue(validate_file(too_many_rounds, "hypothesis"))

    def test_ref_resolution(self):
        schema = load_schema("exec_plan")
        errors = validate(dict(EXEC_PLAN, steps=[{"reason": "缺 stage"}]), schema)
        self.assertTrue(any("stage" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
