import copy
import hashlib
import json
import unittest

from scripts.r21_manifest_validator import BUDGET_KEYS, validate_manifest


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def make_manifest():
    dev = [f"dev-{i:03}" for i in range(10)]
    val = [f"val-{i:03}" for i in range(10)]
    final = [f"final-{i:03}" for i in range(400)]
    ids = dev + val + final
    arms = {
        name: {"repository": f"public/{name}", "commit": "a" * 40,
               "entrypoint": "run", "config_sha256": sha(name + "config"),
               "image_digest": "sha256:" + sha(name + "image"),
               "input_grouping_sha256": sha("frozen input grouping")}
        for name in ("grouped_planner", "cycler_no_reinvestment", "r21_reinvestment", "otel_full_path")
    }
    manifest = {
        "schema_version": 1,
        "protocol": {"version": "0.3", "path": "R21-protokol-v0.3.md", "sha256": sha("protocol")},
        "source": {"repository": "public/repo", "commit": "b" * 40, "tree_sha256": sha("tree")},
        "dataset": {"development": {"ids": dev}, "validation": {"ids": val}, "final": {"ids": final},
                    "grouping": {"unit_definition": "one independently adjudicated session",
                                 "event_schema_sha256": sha("event schema"),
                                 "sequence_construction_sha256": sha("frozen input grouping"),
                                 "boundary_rule_sha256": sha("session boundaries"),
                                 "temporal_order_rule_sha256": sha("event availability order"),
                                 "dependence_cluster_rule_sha256": sha("dependence clusters"),
                                 "split_exclusivity_evidence_sha256": sha("group split audit")},
                    "checksums": {sid: sha(sid) for sid in ids},
                    "label_arbiter": {"name": "independent-adjudicator", "method": "sealed material-state readback",
                                      "isolated_from_decision_system": True,
                                      "separation_evidence_sha256": sha("separation")}},
        "splits": {"random_seeds": {"development": 20261217, "validation": 20261218, "final": 20261219}},
        "execution": {"order_seed": 1217, "ordering_rule": "fixed randomized paired order",
                      "deadline_seconds": 5, "exclusion_rules": ["none after freeze"],
                      "exclusion_log_location": "evidence/exclusions.jsonl"},
        "competitor": {"selected_on_validation": "otel_full_path",
                       "validation_summary_sha256": sha("validation"),
                       "validation_metrics": {
                           "grouped_planner": {"correct_resolution_share": 0.60, "budget_pass": True, "error_limits_pass": True},
                           "otel_full_path": {"correct_resolution_share": 0.70, "budget_pass": True, "error_limits_pass": True}},
                       "tie_breaker": "higher_correct_share_then_lexical"},
        "criteria": {"minimum_effect_pp": 10, "one_sided_alpha": 0.01, "fpr_upper_99": 0.03,
                     "fnr_upper_99": 0.10, "error_deterioration_pp": 0.01},
        "budget": {"unit": "per independent session", "per_session_caps": {key: 1 for key in BUDGET_KEYS}},
        "arms": arms,
        "statistics": {"implementation": "scipy", "version": "1.14.1", "mcnemar_method": "exact_one_sided",
                       "bootstrap_method": "clustered_BCa_session_level", "bootstrap_replicates": 50000,
                       "bootstrap_seed": 20261220},
        "otel": {"version": "v0.167.0", "image_digest": "otel/opentelemetry-collector-contrib@sha256:" + "c" * 64,
                 "receiver_config_sha256": sha("receiver"), "processor_config_sha256": sha("processor"),
                 "exporter_config_sha256": sha("exporter"), "decision_recipient": "pinned recipient",
                 "decision_recipient_config_sha256": sha("recipient")},
        "freeze": {"frozen_at_utc": "2026-12-17T00:00:00Z", "operator": "operator",
                   "manifest_sha256": "0" * 64},
    }
    payload = copy.deepcopy(manifest)
    payload["freeze"].pop("manifest_sha256")
    manifest["freeze"]["manifest_sha256"] = hashlib.sha256(
        (json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
    ).hexdigest()
    return manifest


class ManifestValidationTests(unittest.TestCase):
    def test_complete_preregistered_shape_passes(self):
        self.assertEqual(validate_manifest(make_manifest()), [])

    def test_final_holdout_cannot_be_smaller_than_400(self):
        manifest = make_manifest()
        manifest["dataset"]["final"]["ids"].pop()
        manifest["dataset"]["checksums"].pop("final-399")
        errors = validate_manifest(manifest)
        self.assertIn("final_holdout_requires_at_least_400_session_ids", errors)
        self.assertIn("manifest_sha256_mismatch", errors)

    def test_duplicate_or_cross_split_sessions_are_rejected(self):
        manifest = make_manifest()
        manifest["dataset"]["validation"]["ids"][0] = "dev-000"
        self.assertIn("session_splits_overlap", validate_manifest(manifest))

    def test_stronger_validation_baseline_must_be_selected(self):
        manifest = make_manifest()
        manifest["competitor"]["selected_on_validation"] = "grouped_planner"
        self.assertIn("competitor_is_not_best_eligible_validation_baseline", validate_manifest(manifest))

    def test_otel_must_be_digest_pinned(self):
        manifest = make_manifest()
        manifest["otel"]["image_digest"] = "otel/opentelemetry-collector-contrib:latest"
        self.assertIn("otel_image_must_be_pinned_by_sha256_digest", validate_manifest(manifest))

    def test_label_arbiter_must_be_separately_attested(self):
        manifest = make_manifest()
        manifest["dataset"]["label_arbiter"]["isolated_from_decision_system"] = False
        self.assertIn("independent_label_arbiter_is_not_attested", validate_manifest(manifest))

    def test_no_validation_baseline_meets_gates(self):
        manifest = make_manifest()
        for row in manifest["competitor"]["validation_metrics"].values():
            row["budget_pass"] = False
        self.assertIn("no_validation_baseline_meets_budget_and_error_limits", validate_manifest(manifest))

    def test_budget_vector_must_be_complete_and_positive(self):
        manifest = make_manifest()
        manifest["budget"]["per_session_caps"].pop("model_calls")
        manifest["budget"]["per_session_caps"]["network_bytes"] = 0
        errors = validate_manifest(manifest)
        self.assertIn("budget_caps_must_cover_exact_required_vector", errors)
        self.assertIn("budget_cap_must_be_positive_number:network_bytes", errors)

    def test_grouping_must_be_pinned_identically_for_all_arms(self):
        manifest = make_manifest()
        manifest["arms"]["r21_reinvestment"]["input_grouping_sha256"] = sha("different grouping")
        errors = validate_manifest(manifest)
        self.assertIn("arm_input_grouping_mismatch:r21_reinvestment", errors)

    def test_grouping_rules_and_independence_audit_are_required(self):
        manifest = make_manifest()
        del manifest["dataset"]["grouping"]["dependence_cluster_rule_sha256"]
        errors = validate_manifest(manifest)
        self.assertIn("missing:dataset.grouping.dependence_cluster_rule_sha256", errors)


if __name__ == "__main__":
    unittest.main()
