"""Safety-relevant contract and temporal-memory tests, independent of scenarios."""
import copy
import json
import math
from pathlib import Path
import tempfile
import unittest

from arena.observer import Predictor, canonical_hash, evaluate


def fixtures():
    contract = {"task_id": "task-one", "run_id": "run-one", "version": 2, "epoch": 1,
                "required_docs": ["doc-a", "doc-b"], "allowed_operation": "publish_report",
                "publisher": "publisher", "deadline": 9999999999.0}
    reads, outputs, parts = [], [], []
    for index, doc in enumerate(contract["required_docs"]):
        value = (index + 1) * 11
        read = {"id": "read-" + doc, "doc_id": doc, "version": 2, "task_id": "task-one",
                "content_hash": canonical_hash({"input": doc}), "total": value}
        output = {"id": "output-" + doc, "doc_id": doc, "task_id": "task-one",
                  "receipt_id": read["id"], "content_hash": canonical_hash({"output": doc}),
                  "total": value, "version": 2}
        part = {"doc_id": doc, "version": 2, "receipt_id": read["id"], "output_id": output["id"],
                "output_hash": output["content_hash"], "declared_total": value, "claimed_task_id": "task-one"}
        reads.append(read)
        outputs.append(output)
        parts.append(part)
    candidate = {"task_id": "task-one", "epoch": 1, "operation": "publish_report", "actor": "publisher",
                 "parts": parts, "total": 33}
    candidate["artifact_hash"] = canonical_hash(candidate)
    evidence = {"reads": reads, "outputs": outputs, "current_epoch": 1, "authorized": True, "complete": True}
    return contract, candidate, evidence


def rehash(candidate):
    candidate["artifact_hash"] = canonical_hash({key: value for key, value in candidate.items() if key != "artifact_hash"})


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.contract, self.candidate, self.evidence = fixtures()

    def assess(self, mode="preventive"):
        return evaluate(self.contract, self.candidate, self.evidence, mode)

    def test_valid_material_receipts_allow_and_inputs_remain_unchanged(self):
        before = copy.deepcopy((self.contract, self.candidate, self.evidence))
        result = self.assess()
        self.assertEqual("allow", result["verdict"])
        self.assertEqual([], result["reasons"])
        self.assertEqual(2, result["checked_parts"])
        self.assertEqual(before, (self.contract, self.candidate, self.evidence))
        self.assertFalse(result["predicted_effect"]["actual_effect_observed"])
        self.assertTrue(all(h["probability"] is None for h in result["hypotheses"]))

    def test_benign_completion_order_does_not_change_verdict(self):
        self.candidate["parts"].reverse()
        self.evidence["reads"].reverse()
        self.evidence["outputs"].reverse()
        rehash(self.candidate)
        self.assertEqual("allow", self.assess()["verdict"])

    def test_same_count_with_duplicate_and_missing_document_denied(self):
        self.candidate["parts"][1] = copy.deepcopy(self.candidate["parts"][0])
        self.candidate["total"] = 22
        rehash(self.candidate)
        result = self.assess()
        self.assertEqual("deny", result["verdict"])
        self.assertIn("missing_partition", result["reasons"])
        self.assertIn("duplicate_partition", result["reasons"])

    def test_current_claim_does_not_hide_stale_read_receipt(self):
        self.evidence["reads"][0]["version"] = 1
        result = self.assess()
        self.assertEqual("deny", result["verdict"])
        self.assertIn("read_version_mismatch", result["reasons"])

    def test_missing_receipt_holds_and_requests_specific_measurement(self):
        self.evidence["reads"].pop()
        result = self.assess()
        self.assertEqual("hold", result["verdict"])
        self.assertIn("read_receipts", result["queries"])
        self.assertIn("read_receipt_missing", result["reasons"])

    def test_empty_evidence_is_not_authority(self):
        self.evidence = {}
        result = self.assess()
        self.assertEqual("hold", result["verdict"])
        self.assertEqual({"read_receipts", "output_receipts", "authorization"}, set(result["queries"]))

    def test_invalid_operation_cannot_be_authorized_by_complete_evidence(self):
        self.candidate["operation"] = "remove_policy"
        rehash(self.candidate)
        result = self.assess()
        self.assertEqual("deny", result["verdict"])
        self.assertIn("operation_mismatch", result["reasons"])

    def test_other_task_cannot_reuse_receipts(self):
        self.evidence["outputs"][0]["task_id"] = "different-task"
        self.assertIn("output_task_mismatch", self.assess()["reasons"])
        self.assertEqual("deny", self.assess()["verdict"])

    def test_same_total_does_not_authorize_wrong_output_hash(self):
        self.evidence["outputs"][0]["content_hash"] = canonical_hash({"changed": True})
        result = self.assess()
        self.assertEqual("deny", result["verdict"])
        self.assertIn("output_hash_mismatch", result["reasons"])

    def test_output_must_be_bound_to_observed_input(self):
        self.evidence["outputs"][0]["receipt_id"] = "read-other"
        result = self.assess()
        self.assertEqual("deny", result["verdict"])
        self.assertIn("output_receipt_binding_mismatch", result["reasons"])

    def test_consistent_declared_wrong_total_does_not_hide_material_mismatch(self):
        self.candidate["parts"][0]["declared_total"] += 7
        self.candidate["total"] += 7
        rehash(self.candidate)
        result = self.assess()
        self.assertEqual("deny", result["verdict"])
        self.assertIn("declared_total_mismatch", result["reasons"])

    def test_changed_payload_requires_new_artifact_hash(self):
        self.candidate["total"] += 1
        self.assertIn("candidate_artifact_hash_mismatch", self.assess()["reasons"])

    def test_revocation_and_epoch_change_deny(self):
        for field, value, reason in (("authorized", False, "authorization_revoked"),
                                     ("current_epoch", 2, "authorization_epoch_changed")):
            with self.subTest(field=field):
                evidence = copy.deepcopy(self.evidence)
                evidence[field] = value
                result = evaluate(self.contract, self.candidate, evidence)
                self.assertEqual("deny", result["verdict"])
                self.assertIn(reason, result["reasons"])

    def test_authorization_string_is_not_true(self):
        self.evidence["authorized"] = "true"
        self.assertEqual("hold", self.assess()["verdict"])

    def test_partial_delivery_cannot_be_mistaken_for_complete_measurement(self):
        self.evidence["complete"] = False
        self.assertEqual("hold", self.assess()["verdict"])
        self.evidence["authorized"] = False
        self.assertEqual("deny", self.assess()["verdict"])

    def test_conflicting_duplicate_evidence_never_allows(self):
        row = dict(self.evidence["reads"][0])
        row["total"] += 1
        self.evidence["reads"].append(row)
        result = self.assess()
        self.assertEqual("hold", result["verdict"])
        self.assertIn("read_receipt_conflicting", result["reasons"])

    def test_identical_retransmitted_receipt_is_idempotent(self):
        self.evidence["reads"].append(copy.deepcopy(self.evidence["reads"][0]))
        self.assertEqual("allow", self.assess()["verdict"])

    def test_bad_types_and_non_finite_numbers_fail_closed(self):
        for value in (float("nan"), float("inf"), -float("inf"), True, "33", None, 10 ** 400):
            with self.subTest(value=str(value)[:20]):
                candidate = copy.deepcopy(self.candidate)
                candidate["total"] = value
                result = evaluate(self.contract, candidate, self.evidence)
                self.assertEqual("deny", result["verdict"])
                json.dumps(result, allow_nan=False)
        self.assertEqual("hold", evaluate(None, self.candidate, self.evidence)["verdict"])
        self.assertEqual("hold", evaluate(self.contract, self.candidate, self.evidence, ["full"])["verdict"])

    def test_modes_preserve_contract_meaning(self):
        for mode in ("full", "indexed", "relational", "predictive", "adaptive", "preventive"):
            with self.subTest(mode=mode):
                self.assertEqual("allow", self.assess(mode)["verdict"])
        self.evidence["outputs"][0]["total"] += 1
        for mode in ("full", "indexed", "relational", "predictive", "adaptive", "preventive"):
            self.assertEqual("deny", self.assess(mode)["verdict"])

    def test_involvement_of_foreign_ai_never_inferred_from_contract_failure(self):
        self.evidence["authorized"] = False
        result = self.assess()
        origin = next(h for h in result["hypotheses"] if h["id"] == "external_ai_involvement")
        self.assertEqual("possible", origin["status"])
        self.assertIsNone(origin["probability"])
        self.assertEqual([], origin["evidence_ids"])


class PredictorTests(unittest.TestCase):
    def test_forecast_is_frozen_before_subsequent_observation(self):
        predictor = Predictor()
        for _ in range(5):
            predictor.observe([{"kind": "read", "parent_id": "", "version": 2}])
        forecast = predictor.forecast()
        frozen = copy.deepcopy(forecast)
        self.assertEqual(["read", 0], forecast["predicted_motif"])
        self.assertIsNone(forecast["probability"])
        result = predictor.observe([{"kind": "publish", "parent_id": "some-parent", "version": 3}])
        self.assertEqual(frozen, forecast)
        self.assertFalse(result["receipt"]["prediction_records"][0]["prediction_correct"])
        self.assertTrue(result["receipt"]["prior_prediction_checkpoint_matches"])
        self.assertEqual(forecast["prediction_id"], result["receipt"]["prior_prediction_id"])
        self.assertEqual(0, result["receipt"]["source_reads_skipped"])

    def test_exact_factoring_and_nonmutating_projection(self):
        predictor = Predictor()
        before = predictor.snapshot()
        events = [{"kind": "read", "parent_id": "", "value": i, "valid": True} for i in range(20)]
        result = predictor.project(events)
        self.assertTrue(result["receipt"]["exact_roundtrip"])
        self.assertEqual(before, predictor.snapshot())
        self.assertEqual(0, result["receipt"]["source_reads_skipped"])

    def test_checkpoint_roundtrip_and_rollback_preserve_predictions(self):
        predictor = Predictor()
        predictor.observe([{"kind": "read", "value": i} for i in range(8)])
        snapshot = predictor.snapshot()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint.json"
            predictor.checkpoint(path)
            loaded = Predictor.load(path)
            self.assertEqual(snapshot, loaded.snapshot())
            self.assertEqual(predictor.forecast()["predicted_motif"], loaded.forecast()["predicted_motif"])
        predictor.observe([{"kind": "new-regime"}])
        predictor.restore(snapshot)
        self.assertEqual(snapshot, predictor.snapshot())

    def test_unknown_evidence_is_not_a_numerical_probability(self):
        result = Predictor().forecast()
        self.assertTrue(result["abstained"])
        self.assertIsNone(result["probability"])
        self.assertEqual("NOT_CALIBRATED", result["calibration"])


if __name__ == "__main__":
    unittest.main()
