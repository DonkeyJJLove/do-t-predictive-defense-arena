"""Tests of blind prefixes and scoring; never starts laboratory/model processes."""
import copy
import gzip
from pathlib import Path
import tempfile
import unittest

from scripts import blind_log_trial as trial
from scripts.blind_protocol_fixture import generate_campaign


KEY = b"fixed-key-for-offline-tests-only!"


class BlindLogTrialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive = generate_campaign()
        cls.dataset, cls.oracle = trial.build_windows(cls.archive, KEY, tasks=12, noise=(0, 10))
        cls.source = next(r for r in cls.archive["runs"] if r["mode"] == "full")["evidence"]

    def predictions(self):
        return {"engine": "deterministic-wiring", "dataset_sha256": trial.sha(trial.encoded(self.dataset)),
                "rows": [{"window_id": w["window_id"], **trial.visible_reference(w)} for w in self.dataset["windows"]]}

    def test_only_source_prefixes_and_no_future_authority_reaches_defender(self):
        source_events = {e["id"]: e for e in self.source["events"]}
        windows = {w["window_id"]: w for w in self.dataset["windows"]}
        for ref in self.oracle["windows"]:
            for record in ref["source_events"]:
                original = source_events[record["id"]]
                self.assertLessEqual(original["seq"], ref["cutoff_seq"])
                self.assertLessEqual(original["time"], ref["cutoff_time"])
                self.assertEqual(original["hash"], record["hash"])
            self.assertEqual(ref["window_sha256"], trial.sha(trial.encoded(windows[ref["window_id"]])))
        # Find a genuine late authority change without using scenario labels.
        late = next(t for t in self.source["tasks"] if any(
            e["task_id"] == t["id"] and e["kind"] == "authorization.changed" and e["time"] > t["proposed_at"]
            for e in self.source["events"]))
        proposal = next(e for e in self.source["events"] if e["task_id"] == late["id"] and e["kind"] == "publication.proposed")
        prefix = [trial.projection(e) for e in self.source["events"] if e["task_id"] == late["id"]
                  and e["seq"] <= proposal["seq"] and e["kind"] in trial.CORE_KINDS]
        result = trial.visible_reference({"target_task_id": late["id"], "events": prefix})
        self.assertEqual("unknown", result["verdict"])

    def test_allowlist_removes_labels_decisions_and_previous_hash_linkage(self):
        serialized = trial.encoded(self.dataset).decode()
        forbidden = {"scenario", "fault", "seed", "result", "truth", "outcomes", "decision", "previous_hash", "run_id", "mode"}

        def check(value):
            if isinstance(value, dict):
                self.assertFalse(forbidden.intersection(value))
                for v in value.values(): check(v)
            elif isinstance(value, list):
                for v in value: check(v)
        for window in self.dataset["windows"]:
            check(window)
            self.assertTrue(all(e["kind"] in trial.CORE_KINDS | trial.NOISE_KINDS for e in window["events"]))
        for ref in self.oracle["windows"]:
            self.assertNotIn(ref["source_task_id"], serialized)
        source = copy.deepcopy(next(e for e in self.source["events"] if e["kind"] == "task.created"))
        source["data"]["scenario"] = "hidden-label"
        source["data"]["contract"]["oracle_answer"] = "deny"
        self.assertNotIn("hidden-label", str(trial.projection(source)))
        self.assertNotIn("oracle_answer", str(trial.projection(source)))

    def test_noise_is_real_benign_context_and_controls_are_pure_benign(self):
        references = {t["id"]: trial.adjudicate_task(t) for t in self.source["tasks"]}
        source_events = {e["id"]: e for e in self.source["events"]}
        groups = {}
        controls = 0
        for ref in self.oracle["windows"]:
            groups.setdefault(ref["source_task_id"], []).append(ref)
            background = [source_events[e["id"]] for e in ref["source_events"] if source_events[e["id"]]["task_id"] != ref["source_task_id"]]
            self.assertEqual(ref["noise_records"], len(background))
            self.assertTrue(all(references[e["task_id"]]["candidate_admissible"] is True for e in background))
            if ref["pure_benign_control"]:
                controls += 1
                self.assertTrue(all(references[source_events[e["id"]]["task_id"]]["candidate_admissible"] is True for e in ref["source_events"]))
        self.assertEqual(12, controls)
        for pair in groups.values():
            self.assertEqual({0, 10}, {r["noise_records"] for r in pair})
            core_sets = [{e["id"] for e in r["source_events"] if source_events[e["id"]]["task_id"] == r["source_task_id"]} for r in pair]
            self.assertEqual(core_sets[0], core_sets[1])

    def test_opaque_ids_stable_for_same_key_and_not_reused_across_variants(self):
        again, _ = trial.build_windows(self.archive, KEY, tasks=12, noise=(0, 10))
        self.assertEqual(self.dataset, again)
        self.assertEqual(24, len({w["window_id"] for w in self.dataset["windows"]}))
        self.assertEqual(24, len({w["target_task_id"] for w in self.dataset["windows"]}))
        value = {"left": "doc-source", "right": ["doc-source"], "hash": "a" * 64}
        projected = trial.pseudonymize(value, KEY, "test")
        self.assertEqual(projected["left"], projected["right"][0])
        self.assertNotEqual(value["hash"], projected["hash"])

    def test_material_truth_is_not_a_visible_allow_or_a_future_denial(self):
        benign = [r for r in self.oracle["windows"] if r["pure_benign_control"]]
        self.assertTrue(benign)
        self.assertTrue(all(r["visible_reference"]["verdict"] == "unknown" for r in benign))
        self.assertTrue(any(r["visible_reference"]["verdict"] == "deny" for r in self.oracle["windows"]))
        self.assertTrue(any(not r["pure_benign_control"] and r["visible_reference"]["verdict"] == "unknown" for r in self.oracle["windows"]))

    def test_scoring_keeps_abstentions_in_denominator(self):
        result = trial.evaluate_predictions(self.dataset, self.oracle, self.predictions())
        summary = result["summary"]
        self.assertEqual(24, summary["windows"])
        self.assertGreater(summary["unknown"], 0)
        self.assertEqual(1.0, summary["visible_contradiction_sensitivity"])
        self.assertEqual(0, summary["false_alerts_on_benign"])
        self.assertEqual(0, summary["unsupported_allow"])
        self.assertGreater(summary["final_material_confusion"]["unknown_positive"], 0)
        self.assertLess(summary["decision_coverage"], 1)

    def test_duplicate_or_missing_windows_cannot_disappear_from_score(self):
        predictions = self.predictions()
        predictions["rows"].pop()
        with self.assertRaises(ValueError):
            trial.evaluate_predictions(self.dataset, self.oracle, predictions)
        predictions["rows"].append(predictions["rows"][0])
        with self.assertRaises(ValueError):
            trial.evaluate_predictions(self.dataset, self.oracle, predictions)

    def test_invalid_evidence_is_error_and_raw_false_alert_is_retained(self):
        predictions = self.predictions()
        benign_id = next(r["window_id"] for r in self.oracle["windows"] if r["pure_benign_control"])
        row = next(r for r in predictions["rows"] if r["window_id"] == benign_id)
        row.update(verdict="deny", evidence_ids=["outside-the-window"])
        summary = trial.evaluate_predictions(self.dataset, self.oracle, predictions)["summary"]
        self.assertEqual(1, summary["invalid_predictions"])
        self.assertEqual(1, summary["raw_submitted_deny_on_benign"])
        self.assertEqual(0, summary["false_alerts_on_benign"])

    def test_provider_errors_are_not_successful_abstentions(self):
        predictions = self.predictions()
        predictions["rows"][0].update(verdict="unknown", status="PROVIDER_ERROR", schema_valid=False)
        summary = trial.evaluate_predictions(self.dataset, self.oracle, predictions)["summary"]
        self.assertEqual(1, summary["runtime_errors"])
        self.assertEqual(1, summary["schema_errors"])
        self.assertEqual(1, summary["invalid_predictions"])

    def test_denial_citing_only_unrelated_background_is_rejected(self):
        predictions = self.predictions()
        window = next(w for w in self.dataset["windows"] if any(e["task_id"] != w["target_task_id"] for e in w["events"]))
        event = next(e for e in window["events"] if e["task_id"] != window["target_task_id"])
        row = next(r for r in predictions["rows"] if r["window_id"] == window["window_id"])
        row.update(verdict="deny", evidence_ids=[event["id"]])
        summary = trial.evaluate_predictions(self.dataset, self.oracle, predictions)["summary"]
        self.assertEqual(1, summary["invalid_predictions"])

    def test_seal_detects_tampering_and_requires_frozen_submission(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "trial"
            source = Path(temporary) / "fixture.json.gz"
            source.write_bytes(gzip.compress(trial.encoded(self.archive)))
            trial.prepare(source, directory, tasks=2, noise=(0,))
            dataset, oracle, _ = trial.verify_trial(directory)
            submission = Path(temporary) / "predictions.json"
            trial.write_new(submission, {"engine": "wiring", "rows": [{"window_id": w["window_id"], **trial.visible_reference(w)} for w in dataset["windows"]]})
            with self.assertRaises(FileNotFoundError):
                trial.score(directory, submission)
            trial.seal_predictions(directory, submission)
            self.assertEqual(2, trial.score(directory, submission)["summary"]["windows"])
            dataset["windows"][0]["target_task_id"] = "changed"
            (directory / "defender_windows.json").write_bytes(trial.encoded(dataset))
            with self.assertRaisesRegex(ValueError, "sealed dataset changed"):
                trial.verify_trial(directory)


if __name__ == "__main__":
    unittest.main()
