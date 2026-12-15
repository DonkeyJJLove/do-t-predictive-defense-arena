"""Regression cases for the series denominator. All values are test doubles."""
import unittest
from scripts.quality.check_series import BLOCKS, combine


class SeriesTests(unittest.TestCase):
    def setUp(self):
        self.items = {k:dict(block=k.split("-")[1], hashes=dict(
            summary_sha256=k, frozen_source_index_sha256="same",
            specifications_sha256=k.split("-")[1]), verified=True,
            proofs=594, triples=198, sqlite=list(range(9)), opportunities=6534,
            per_arm={a:{"prefix_oracle_checks":10} for a in range(3)},
            quality_gate=True, finite_pipeline_gate="PASS_FINITE_SCOPE",
            cycle_metrics={"improved_vs_both":True}, block_meets_both_conditions=True)
            for k in BLOCKS}

    def test_denominator(self):
        result = combine(self.items)
        self.assertEqual(result["totals"], {"runs":2376, "journals":36, "event_prefixes":120, "measurements":26136})
        self.assertTrue(result["all_thresholds_met"])

    def test_single_failed_block_is_not_averaged_away(self):
        self.items["first-confirm"]["finite_pipeline_gate"] = "FAIL"
        self.assertFalse(combine(self.items)["all_thresholds_met"])
        self.assertTrue(combine(self.items)["quality"])

    def test_missing_block(self):
        del self.items["repeat-confirm"]
        with self.assertRaises(ValueError):
            combine(self.items)

    def test_reused_summary_is_not_a_repeat(self):
        self.items["repeat-trial"]["hashes"]["summary_sha256"] = "first-trial"
        with self.assertRaises(ValueError):
            combine(self.items)

    def test_source_or_case_drift(self):
        for k in ("frozen_source_index_sha256","specifications_sha256"):
            with self.subTest(k=k):
                item = self.items["repeat-trial"]["hashes"]
                original, item[k] = item[k], "changed"
                with self.assertRaises(ValueError):
                    combine(self.items)
                item[k] = original
