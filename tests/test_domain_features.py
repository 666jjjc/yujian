from __future__ import annotations

import unittest

from domain import features


class LevenshteinTest(unittest.TestCase):
    def test_equal(self):
        self.assertEqual(features.levenshtein("example", "example"), 0)

    def test_single_substitution(self):
        self.assertEqual(features.levenshtein("exampie", "example"), 1)

    def test_insert_delete(self):
        self.assertEqual(features.levenshtein("", "abc"), 3)
        self.assertEqual(features.levenshtein("abc", ""), 3)

    def test_far(self):
        self.assertGreaterEqual(features.levenshtein("unrelated", "example"), 4)


class HomoglyphTest(unittest.TestCase):
    def test_i_vs_l(self):
        hits = features.homoglyph_hits("exampie", "example")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["position"], 5)

    def test_length_diff_skips(self):
        self.assertEqual(features.homoglyph_hits("examplle", "example"), [])

    def test_no_hit(self):
        self.assertEqual(features.homoglyph_hits("shop", "shop"), [])


class AnalyzeTest(unittest.TestCase):
    official = "example.com"

    def test_official_gets_zero(self):
        result = features.analyze("example.com", self.official)
        self.assertEqual(result["screen_score"], 0)
        self.assertEqual(result["level"], 1)
        self.assertEqual(result["breakdown"], [])

    def test_ip_literal_is_not_scored_as_a_brand_domain(self):
        result = features.analyze("127.0.0.1", self.official)
        self.assertEqual(result["screen_score"], 0)
        self.assertEqual(result["level"], 1)
        self.assertEqual(result["breakdown"], [])

    def test_ipv6_literal_is_not_scored_as_a_brand_domain(self):
        result = features.analyze("2001:db8::1", self.official)
        self.assertEqual(result["screen_score"], 0)
        self.assertEqual(result["breakdown"], [])

    def test_homoglyph_variant_reaches_level_two(self):
        result = features.analyze("examp1e.com", self.official)
        self.assertEqual(result["screen_score"], 55)
        self.assertEqual(result["level"], 2)
        names = [item["name"] for item in result["breakdown"]]
        self.assertIn("domain_edit_distance", names)
        self.assertIn("homoglyph_substitution", names)

    def test_distribution_site(self):
        result = features.analyze("example-download.com", self.official)
        self.assertEqual(result["screen_score"], 45)
        names = [item["name"] for item in result["breakdown"]]
        self.assertIn("suspicious_affix", names)
        self.assertIn("brand_token_present", names)

    def test_missing_baseline_skips_comparative_signals_and_requests_evidence(self):
        result = features.analyze("example-download.com")
        names = {item["name"] for item in result["breakdown"]}
        self.assertFalse(result["baseline_known"])
        self.assertEqual(result["level"], 2)
        self.assertIn("suspicious_affix", names)
        self.assertNotIn("domain_edit_distance", names)
        self.assertNotIn("homoglyph_substitution", names)
        self.assertNotIn("brand_token_present", names)
        self.assertNotIn("tld_mismatch", names)

    def test_tld_mismatch_needs_brand_relation(self):
        # 与品牌无关的 .org 站点不该因为"换了 TLD"就得分
        result = features.analyze("unrelated-news.org", self.official)
        self.assertEqual(result["screen_score"], 0)

    def test_tld_mismatch_counts_when_related(self):
        result = features.analyze("example-shop.cn", self.official)
        names = [item["name"] for item in result["breakdown"]]
        self.assertIn("tld_mismatch", names)
        self.assertEqual(result["screen_score"], 40)

    def test_score_is_capped(self):
        result = features.analyze("example-download-free-crack-official.top", self.official)
        self.assertLessEqual(result["screen_score"], features.MAX_SCORE)

    def test_level_thresholds(self):
        self.assertEqual(features.level_from_score(39), 1)
        self.assertEqual(features.level_from_score(40), 2)
        self.assertEqual(features.level_from_score(69), 2)
        self.assertEqual(features.level_from_score(70), 3)


if __name__ == "__main__":
    unittest.main()
