"""Regression checks for the offline protocol and explicit bundle modes."""
from contextlib import redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

from scripts import verify_blind_evidence as verifier


class BlindVerificationTests(unittest.TestCase):
    def test_default_checks_campaign_without_model_claims(self):
        output = StringIO()
        with redirect_stdout(output):
            status = verifier.main([])
        result = json.loads(output.getvalue())
        self.assertEqual(0, status, result)
        self.assertEqual("protocol_replay", result["mode"])
        self.assertIs(False, result["model_evaluated"])
        self.assertEqual(24, result["windows_rebuilt"])
        self.assertEqual(364, result["source_prefix_record_checks"])
        self.assertEqual(24, result["scoring_rows_checked"])
        self.assertNotIn("scores_reproduced", result)

    def test_explicit_bundle_failure_never_falls_back_to_protocol(self):
        output = StringIO()
        with patch.object(verifier, "verify_protocol") as replay, redirect_stdout(output):
            status = verifier.main(["--bundle", str(verifier.CAMPAIGN)])
        replay.assert_not_called()
        result = json.loads(output.getvalue())
        self.assertEqual(1, status)
        self.assertEqual("FAIL", result["status"])
        self.assertEqual("recorded_bundle", result["mode"])

    def test_corrupt_archive_stops_before_window_generation(self):
        bad_manifest = {"files": {verifier.CAMPAIGN.name: {"bytes": 1, "sha256": "wrong"}}}
        with patch.object(verifier.Path, "read_bytes", side_effect=[b"x", json.dumps(bad_manifest)]), \
                self.assertRaisesRegex(ValueError, "bundle_manifest_integrity_mismatch"):
            verifier.verify_protocol()

    def test_label_and_cutoff_regressions_are_rejected(self):
        build = verifier.trial.build_windows

        def leak_label(*args, **kwargs):
            dataset, oracle = build(*args, **kwargs)
            dataset["windows"][0]["events"][0]["data"]["truth"] = True
            return dataset, oracle

        def move_cutoff(*args, **kwargs):
            dataset, oracle = build(*args, **kwargs)
            oracle["windows"][0]["cutoff_seq"] += 1
            return dataset, oracle

        for replacement, reason in ((leak_label, "label_or_outcome_in_defender_window"),
                                    (move_cutoff, "cutoff_not_at_proposal")):
            with self.subTest(reason=reason), patch.object(verifier.trial, "build_windows", replacement), \
                    self.assertRaisesRegex(ValueError, reason):
                verifier.verify_protocol()

    def test_changed_score_is_rejected(self):
        evaluate = verifier.trial.evaluate_predictions

        def drop_row(*args):
            result = evaluate(*args)
            result["windows"].pop()
            return result

        with patch.object(verifier.trial, "evaluate_predictions", drop_row), \
                self.assertRaisesRegex(ValueError, "protocol_score_changed"):
            verifier.verify_protocol()
