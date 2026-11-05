from __future__ import annotations

import unittest

from core.decide import GuardrailViolation, check, finalize


def chain(status: str = "complete", conclusion: str = "suspect", score: int = 93) -> dict:
    return {"evidence_status": status, "conclusion": conclusion, "heuristic_score": score}


class GuardrailTest(unittest.TestCase):
    def test_ok(self):
        check(chain(), depth=2, requests_used=3, screen_score=55)

    def test_incomplete_cannot_be_suspect(self):
        with self.assertRaises(GuardrailViolation):
            check(chain(status="incomplete"), depth=2, requests_used=3, screen_score=55)

    def test_conflicting_cannot_be_suspect(self):
        with self.assertRaises(GuardrailViolation):
            check(chain(status="conflicting"), depth=2, requests_used=3, screen_score=55)

    def test_request_budget(self):
        with self.assertRaises(GuardrailViolation):
            check(chain(), depth=2, requests_used=201, screen_score=55)

    def test_depth_limit(self):
        with self.assertRaises(GuardrailViolation):
            check(chain(), depth=4, requests_used=3, screen_score=55)

    def test_not_triggered_after_fetch_rejected(self):
        with self.assertRaises(GuardrailViolation):
            check(chain(conclusion="not_triggered", score=0), depth=2,
                  requests_used=3, screen_score=55)

    def test_high_screen_without_fetch_rejected(self):
        with self.assertRaises(GuardrailViolation):
            check(chain(conclusion="not_triggered", score=0), depth=1,
                  requests_used=0, screen_score=55)


class FinalizeTest(unittest.TestCase):
    def test_low_depth_is_not_triggered(self):
        result = finalize(chain(status="incomplete", conclusion="undetermined", score=0), depth=1)
        self.assertEqual(result["conclusion"], "not_triggered")

    def test_complete_high_score_is_suspect(self):
        result = finalize(chain(score=93), depth=2)
        self.assertEqual(result["conclusion"], "suspect")

    def test_complete_low_score_is_undetermined(self):
        result = finalize(chain(score=40), depth=2)
        self.assertEqual(result["conclusion"], "undetermined")

    def test_incomplete_high_score_is_undetermined(self):
        result = finalize(chain(status="incomplete", score=93), depth=2)
        self.assertEqual(result["conclusion"], "undetermined")

    def test_score_clamped(self):
        result = finalize(chain(score=1000), depth=2)
        self.assertLessEqual(result["heuristic_score"], 100)


if __name__ == "__main__":
    unittest.main()
