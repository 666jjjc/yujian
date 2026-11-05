from __future__ import annotations

import json
import unittest

from core.evidence import EvidenceStore
from core.pipeline import build_chain
from core.verifier import verify_chain
from domain import features
from tests._tmpdir import drop_tmp, make_tmp

OFFICIAL = "example.com"
BRAND = "example"
PAGE = "Example 绿色版下载\n免安装，附激活工具。\n"


def make_chain(store: EvidenceStore, target: str = "examp1e.com", page: str | None = PAGE):
    analysis = features.analyze(target, OFFICIAL, BRAND)
    facts_ref = store.add_facts(
        {"official": OFFICIAL, "candidate": target, "brand_label": BRAND},
        source_url=f"domain:{target}")["id"]
    page_ref = None
    if page is not None:
        page_ref = store.add_text(page, source_url=f"https://{target}/")["id"]
    depth = 2 if page is not None else 1
    chain = build_chain(target, OFFICIAL, analysis, facts_ref, page, page_ref,
                        depth, "degraded", "offline_fixture")
    return chain, facts_ref, page_ref


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tmp()
        self.addCleanup(drop_tmp, self.tmp)
        self.store = EvidenceStore(self.tmp / "ev")


class VerifyHappyPathTest(StoreCase):
    def test_all_signals_verified(self):
        chain, _, _ = make_chain(self.store)
        verify_chain(chain, self.store, depth=2)
        self.assertTrue(all(s["verified"] for s in chain["signals"]))
        self.assertEqual(chain["evidence_status"], "complete")
        # 55（编辑距离 35 + 同形字 20）+ 38（2 处弱线索词上限）
        self.assertEqual(chain["heuristic_score"], 93)

    def test_verify_is_repeatable(self):
        """冻结证据重算：同一份证据 + 同一规则版本，重算必然同分（白皮书 §1.3）。"""
        chain, _, _ = make_chain(self.store)
        verify_chain(chain, self.store, depth=2)
        first = chain["heuristic_score"]
        verify_chain(chain, self.store, depth=2)
        self.assertEqual(chain["heuristic_score"], first)


class VerifyTamperTest(StoreCase):
    def test_tampered_content_fails(self):
        chain, facts_ref, _ = make_chain(self.store)
        path = self.store.root / self.store.records[facts_ref]["content_path"]
        facts = json.loads(path.read_text(encoding="utf-8"))
        facts["candidate_label"] = "example"      # 偷偷把候选改成官方标签
        path.write_text(json.dumps(facts, ensure_ascii=False), encoding="utf-8")

        verify_chain(chain, self.store, depth=2)
        self.assertEqual(chain["evidence_status"], "conflicting")
        domain_signals = [s for s in chain["signals"] if s["evidence_ref"] == facts_ref]
        self.assertTrue(domain_signals)
        self.assertFalse(any(s["verified"] for s in domain_signals))
        self.assertTrue(any("哈希不匹配" in s["verify_note"] for s in domain_signals))
        # 页面证据没被动过，只剩它的 38 分
        self.assertEqual(chain["heuristic_score"], 38)

    def test_wrong_distance_fails(self):
        chain, _, _ = make_chain(self.store)
        distance_signal = next(s for s in chain["signals"] if s["name"] == "domain_edit_distance")
        distance_signal["raw_value"]["distance"] = 0   # 让信号看起来"完全没问题"

        verify_chain(chain, self.store, depth=2)
        self.assertFalse(distance_signal["verified"])
        self.assertIn("无法复算", distance_signal["verify_note"])
        self.assertEqual(chain["evidence_status"], "conflicting")

    def test_keyword_offset_mismatch_fails(self):
        chain, _, _ = make_chain(self.store)
        keyword_signal = next(s for s in chain["signals"] if s["name"] == "page_keyword")
        keyword_signal["raw_value"][0]["offset"] += 1

        verify_chain(chain, self.store, depth=2)
        self.assertFalse(keyword_signal["verified"])
        self.assertIn("位置不符", keyword_signal["verify_note"])

    def test_missing_evidence_is_incomplete_not_conflicting(self):
        chain, _, _ = make_chain(self.store)
        for signal in chain["signals"]:
            signal["evidence_ref"] = "ev_999"

        verify_chain(chain, self.store, depth=2)
        self.assertEqual(chain["evidence_status"], "incomplete")
        self.assertTrue(all(not s["verified"] for s in chain["signals"]))

    def test_fetch_failure_is_incomplete(self):
        chain, _, _ = make_chain(self.store, page=None)
        verify_chain(chain, self.store, depth=2, fetch_failed=True)
        self.assertEqual(chain["evidence_status"], "incomplete")


if __name__ == "__main__":
    unittest.main()
