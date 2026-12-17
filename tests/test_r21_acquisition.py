import copy
import hashlib
import json
import unittest

from arena.acquisition import plan_next_observation


SCOPE = "a" * 64
CAL = "b" * 64
POSTERIOR = {"benign": 0.5, "harmful": 0.5}
LOSSES = {
    "allow": {"benign": 0, "harmful": 1},
    "block": {"benign": 1, "harmful": 0},
    "hold": {"benign": 0.25, "harmful": 0.25},
}
BUDGET = {"cpu_ms": 10, "wall_ms": 20, "reads": 2}


def probe(probe_id="p1", *, sensitivity=0.9, false_positive=0.1,
          source="sensor-b", domain="power-domain-b", costs=None,
          relation="independent", scope=SCOPE, calibration_status="qualified"):
    outcomes = {
        "positive": {"benign": false_positive, "harmful": sensitivity},
        "negative": {"benign": 1 - false_positive, "harmful": 1 - sensitivity},
    }
    calibration = {
        "schema": "r21-voi-calibration-v1",
        "status": calibration_status,
        "scope_sha256": scope,
        "source_id": source,
        "failure_domain": domain,
        "evidence_relation": relation,
        "outcomes": copy.deepcopy(outcomes),
    }
    calibration_hash = hashlib.sha256(json.dumps(
        calibration, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    return {
        "probe_id": probe_id,
        "source_id": source,
        "failure_domain": domain,
        "evidence_relation": relation,
        "calibration_status": calibration_status,
        "calibration_sha256": calibration_hash,
        "calibration": calibration,
        "conditioned_on_scope_sha256": scope,
        "outcomes": outcomes,
        "costs": costs or {"cpu_ms": 2, "wall_ms": 3, "reads": 1},
    }


def plan(candidates, *, sources=None, domains=None, budget=None):
    posterior_calibration = {
        "schema": "r21-posterior-calibration-v1",
        "status": "qualified",
        "scope_sha256": SCOPE,
        "posterior": POSTERIOR,
        "losses": LOSSES,
    }
    posterior_calibration_sha256 = hashlib.sha256(json.dumps(
        posterior_calibration, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    return plan_next_observation(
        posterior=POSTERIOR,
        posterior_calibration=posterior_calibration,
        posterior_calibration_sha256=posterior_calibration_sha256,
        losses=LOSSES,
        evidence_scope_sha256=SCOPE,
        used_source_ids=sources or [],
        used_failure_domains=domains or [],
        candidates=candidates,
        remaining_budget=budget or BUDGET,
        optimization_resource="cpu_ms",
    )


class AcquisitionPlannerTests(unittest.TestCase):
    def test_selects_largest_expected_risk_reduction_per_cpu(self):
        weak = probe("weak", sensitivity=0.65, false_positive=0.35)
        strong = probe("strong", sensitivity=0.9, false_positive=0.1)
        result = plan([weak, strong])
        self.assertEqual(result["status"], "PROBE_SELECTED")
        self.assertEqual(result["selected_probe"]["probe_id"], "strong")
        self.assertGreater(result["selected_probe"]["expected_risk_reduction"], 0)
        self.assertIn("expected_risk_after", result["selected_probe"])

    def test_no_calibration_fails_closed(self):
        result = plan([probe(calibration_status="development_only")])
        self.assertEqual(result["status"], "ABSTAIN_NO_QUALIFIED_PROBE")
        self.assertEqual(result["rejected_candidates"][0]["reason"], "calibration_not_qualified")

    def test_posterior_requires_a_scope_bound_qualified_artifact(self):
        artifact = {"schema": "r21-posterior-calibration-v1", "status": "development_only",
                    "scope_sha256": SCOPE, "posterior": POSTERIOR, "losses": LOSSES}
        digest = hashlib.sha256(json.dumps(
            artifact, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")).hexdigest()
        with self.assertRaisesRegex(ValueError, "posterior_calibration_binding_mismatch"):
            plan_next_observation(
                posterior=POSTERIOR, posterior_calibration=artifact,
                posterior_calibration_sha256=digest, losses=LOSSES,
                evidence_scope_sha256=SCOPE, used_source_ids=[], used_failure_domains=[],
                candidates=[probe()], remaining_budget=BUDGET, optimization_resource="cpu_ms")

    def test_reused_source_or_failure_domain_not_called_independent(self):
        result = plan([probe()], sources=["sensor-b"])
        self.assertEqual(result["status"], "ABSTAIN_NO_QUALIFIED_PROBE")
        self.assertEqual(result["rejected_candidates"][0]["reason"],
                         "independence_conflicts_with_used_evidence")

    def test_conditional_reobservation_can_use_same_domain_only_for_exact_scope(self):
        candidate = probe(relation="conditional", source="sensor-a", domain="power-domain-a")
        self.assertEqual(plan([candidate], sources=["sensor-a"], domains=["power-domain-a"])["status"],
                         "PROBE_SELECTED")
        candidate["conditioned_on_scope_sha256"] = "c" * 64
        result = plan([candidate], sources=["sensor-a"], domains=["power-domain-a"])
        self.assertEqual(result["status"], "ABSTAIN_NO_QUALIFIED_PROBE")
        self.assertEqual(result["rejected_candidates"][0]["reason"], "calibration_scope_mismatch")

    def test_independent_probe_must_not_share_failure_domain(self):
        result = plan([probe()], domains=["power-domain-b"])
        self.assertEqual(result["rejected_candidates"][0]["reason"],
                         "independence_conflicts_with_used_evidence")

    def test_every_resource_limit_is_hard(self):
        too_expensive = probe(costs={"cpu_ms": 1, "wall_ms": 21, "reads": 1})
        result = plan([too_expensive])
        self.assertEqual(result["rejected_candidates"][0]["reason"],
                         "remaining_resource_budget_exceeded")

    def test_noninformative_probe_returns_abstention(self):
        result = plan([probe(sensitivity=0.5, false_positive=0.5)])
        self.assertEqual(result["status"], "ABSTAIN_NO_QUALIFIED_PROBE")
        self.assertEqual(result["rejected_candidates"][0]["reason"],
                         "no_positive_expected_risk_reduction")

    def test_malformed_likelihood_rows_are_rejected(self):
        candidate = probe()
        candidate["outcomes"]["positive"]["harmful"] = 1.1
        result = plan([candidate])
        self.assertEqual(result["rejected_candidates"][0]["reason"],
                         "outcome_likelihood_table_invalid")

    def test_likelihoods_must_match_the_hashed_calibration_artifact(self):
        candidate = probe()
        candidate["outcomes"]["positive"]["harmful"] = 0.8
        candidate["outcomes"]["negative"]["harmful"] = 0.2
        result = plan([candidate])
        self.assertEqual(result["rejected_candidates"][0]["reason"],
                         "calibration_artifact_binding_mismatch")

    def test_likelihoods_must_sum_to_one_within_each_hypothesis(self):
        candidate = probe()
        candidate["outcomes"]["negative"]["harmful"] = 0.2
        result = plan([candidate])
        self.assertEqual(result["rejected_candidates"][0]["reason"],
                         "likelihoods_must_sum_to_one_per_hypothesis")

    def test_output_is_deterministic_for_equal_inputs(self):
        candidates = [probe("z"), probe("a")]
        self.assertEqual(plan(candidates), plan(candidates))

    def test_missing_resource_dimension_is_rejected(self):
        candidate = probe(costs={"cpu_ms": 2, "wall_ms": 3})
        result = plan([candidate])
        self.assertEqual(result["rejected_candidates"][0]["reason"],
                         "complete_positive_resource_vector_required")


if __name__ == "__main__":
    unittest.main()
