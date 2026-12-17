"""Fail-closed, calibrated value-of-information planner for R21 development.

This module ranks one next measurement. It does not infer actor identity,
authorize action, or treat a missing observation as negative evidence. Numeric
ranking is available only when the caller supplies a qualified calibration
artifact with a verified content hash scoped to the exact current evidence
state. The artifact's scientific qualification remains external.
"""
from __future__ import annotations

import hashlib
import json
import math
import re

_HEX = re.compile(r"[0-9a-f]{64}\Z")


def _finite_number(value: object, *, positive: bool = False) -> bool:
    if type(value) not in (int, float) or not math.isfinite(value):
        return False
    return value > 0 if positive else value >= 0


def _digest(value: object) -> bool:
    return type(value) is str and _HEX.fullmatch(value) is not None


def _canonical_hash(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _normalize_distribution(values: object, expected: set[str], label: str) -> dict[str, float]:
    if type(values) is not dict or set(values) != expected:
        raise ValueError(f"{label}_hypothesis_set_mismatch")
    if any(not _finite_number(value) for value in values.values()):
        raise ValueError(f"{label}_contains_invalid_probability")
    total = math.fsum(float(value) for value in values.values())
    if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-10):
        raise ValueError(f"{label}_must_sum_to_one")
    return {key: float(values[key]) / total for key in sorted(expected)}


def _risk(posterior: dict[str, float], losses: dict[str, dict[str, float]]) -> tuple[float, str]:
    scored = []
    for action in sorted(losses):
        scored.append((math.fsum(posterior[h] * losses[action][h] for h in posterior), action))
    return min(scored)


def plan_next_observation(*, posterior: dict[str, float],
                          posterior_calibration: dict,
                          posterior_calibration_sha256: str,
                          losses: dict[str, dict[str, float]],
                          evidence_scope_sha256: str,
                          used_source_ids: list[str],
                          used_failure_domains: list[str],
                          candidates: list[dict],
                          remaining_budget: dict[str, float],
                          optimization_resource: str) -> dict:
    """Select the probe with the greatest calibrated risk reduction per cost.

    A probe likelihood table is ``P(outcome | hypothesis, current evidence)``.
    It must be explicitly qualified and bound to the exact evidence-scope hash.
    Reusing a source or failure domain is rejected unless the calibration is
    explicitly conditional on that exact evidence scope. Every resource cap
    is enforced independently; no weighted budget sum can mask an overrun.
    """
    if not _digest(evidence_scope_sha256):
        raise ValueError("evidence_scope_digest_required")
    if type(losses) is not dict or not losses or any(type(k) is not str or not k for k in losses):
        raise ValueError("at_least_one_named_action_required")
    hypotheses = set(posterior) if type(posterior) is dict else set()
    if len(hypotheses) < 2 or any(type(h) is not str or not h for h in hypotheses):
        raise ValueError("at_least_two_named_hypotheses_required")
    p = _normalize_distribution(posterior, hypotheses, "posterior")
    if not _digest(posterior_calibration_sha256):
        raise ValueError("posterior_calibration_digest_required")
    if (type(posterior_calibration) is not dict
            or _canonical_hash(posterior_calibration) != posterior_calibration_sha256):
        raise ValueError("posterior_calibration_hash_mismatch")
    if (posterior_calibration.get("status") != "qualified"
            or posterior_calibration.get("scope_sha256") != evidence_scope_sha256
            or posterior_calibration.get("posterior") != posterior
            or posterior_calibration.get("losses") != losses):
        raise ValueError("posterior_calibration_binding_mismatch")
    normalized_losses: dict[str, dict[str, float]] = {}
    for action, row in losses.items():
        if type(row) is not dict or set(row) != hypotheses or any(not _finite_number(v) for v in row.values()):
            raise ValueError("loss_matrix_invalid")
        normalized_losses[action] = {h: float(row[h]) for h in sorted(hypotheses)}
    current_risk, current_action = _risk(p, normalized_losses)

    if type(remaining_budget) is not dict or not remaining_budget:
        raise ValueError("resource_vector_required")
    resource_keys = set(remaining_budget)
    if any(type(key) is not str or not key or not _finite_number(value)
           for key, value in remaining_budget.items()):
        raise ValueError("resource_budget_invalid")
    if optimization_resource not in resource_keys:
        raise ValueError("optimization_resource_not_in_budget")
    if type(used_source_ids) is not list or type(used_failure_domains) is not list:
        raise ValueError("used_evidence_lineage_required")
    if type(candidates) is not list:
        raise ValueError("candidate_list_required")

    seen_probe_ids: set[str] = set()
    ranked: list[dict] = []
    rejected: list[dict] = []
    for candidate in candidates:
        if type(candidate) is not dict:
            rejected.append({"probe_id": None, "reason": "candidate_not_object"})
            continue
        probe_id = candidate.get("probe_id")
        reason = None
        if type(probe_id) is not str or not probe_id or probe_id in seen_probe_ids:
            reason = "invalid_or_duplicate_probe_id"
        else:
            seen_probe_ids.add(probe_id)
        source_id, domain = candidate.get("source_id"), candidate.get("failure_domain")
        if reason is None and (type(source_id) is not str or not source_id or type(domain) is not str or not domain):
            reason = "source_and_failure_domain_required"
        if reason is None and candidate.get("calibration_status") != "qualified":
            reason = "calibration_not_qualified"
        if reason is None and not _digest(candidate.get("calibration_sha256")):
            reason = "calibration_digest_missing"
        if reason is None and candidate.get("conditioned_on_scope_sha256") != evidence_scope_sha256:
            reason = "calibration_scope_mismatch"
        relation = candidate.get("evidence_relation")
        if reason is None and relation not in ("independent", "conditional"):
            reason = "evidence_relation_unestablished"
        if reason is None and relation == "independent" and (
                source_id in used_source_ids or domain in used_failure_domains):
            reason = "independence_conflicts_with_used_evidence"
        costs = candidate.get("costs")
        if reason is None and (type(costs) is not dict or set(costs) != resource_keys
                               or any(not _finite_number(value, positive=True) for value in costs.values())):
            reason = "complete_positive_resource_vector_required"
        if reason is None and any(costs[key] > remaining_budget[key] for key in resource_keys):
            reason = "remaining_resource_budget_exceeded"
        outcomes = candidate.get("outcomes")
        if reason is None and (type(outcomes) is not dict or len(outcomes) < 2
                               or any(type(key) is not str or not key for key in outcomes)):
            reason = "at_least_two_named_outcomes_required"
        likelihoods: dict[str, dict[str, float]] = {}
        if reason is None:
            for outcome, row in outcomes.items():
                if (type(row) is not dict or set(row) != hypotheses
                        or any(not _finite_number(value) or value > 1 for value in row.values())):
                    reason = "outcome_likelihood_table_invalid"
                    break
                likelihoods[outcome] = {h: float(row[h]) for h in sorted(hypotheses)}
        if reason is None:
            for hypothesis in hypotheses:
                total = math.fsum(likelihoods[outcome][hypothesis] for outcome in likelihoods)
                if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-10):
                    reason = "likelihoods_must_sum_to_one_per_hypothesis"
                    break
        calibration = candidate.get("calibration")
        if reason is None and type(calibration) is not dict:
            reason = "calibration_artifact_missing"
        if reason is None and _canonical_hash(calibration) != candidate["calibration_sha256"]:
            reason = "calibration_artifact_hash_mismatch"
        if reason is None and (
                calibration.get("status") != "qualified"
                or calibration.get("scope_sha256") != evidence_scope_sha256
                or calibration.get("source_id") != source_id
                or calibration.get("failure_domain") != domain
                or calibration.get("evidence_relation") != relation
                or calibration.get("outcomes") != outcomes):
            reason = "calibration_artifact_binding_mismatch"
        if reason is not None:
            rejected.append({"probe_id": probe_id, "reason": reason})
            continue

        expected_risk_terms, decision_changes, posterior_after = [], 0.0, {}
        for outcome in sorted(likelihoods):
            joint = {h: p[h] * likelihoods[outcome][h] for h in hypotheses}
            probability = math.fsum(joint.values())
            if probability <= 0:
                continue
            after = {h: joint[h] / probability for h in hypotheses}
            after_risk, after_action = _risk(after, normalized_losses)
            expected_risk_terms.append(probability * after_risk)
            if after_action != current_action:
                decision_changes += probability
            posterior_after[outcome] = {h: after[h] for h in sorted(hypotheses)}
        expected_risk = math.fsum(expected_risk_terms)
        voi = max(0.0, current_risk - expected_risk)
        if voi <= 1e-12:
            rejected.append({"probe_id": probe_id, "reason": "no_positive_expected_risk_reduction"})
            continue
        primary_cost = float(costs[optimization_resource])
        ranked.append({
            "probe_id": probe_id, "source_id": source_id, "failure_domain": domain,
            "evidence_relation": relation, "calibration_sha256": candidate["calibration_sha256"],
            "expected_risk_reduction": voi, "expected_risk_after": expected_risk,
            "decision_change_probability": decision_changes,
            "value_per_primary_resource": voi / primary_cost,
            "primary_resource": optimization_resource,
            "costs": {key: float(costs[key]) for key in sorted(resource_keys)},
            "posterior_by_outcome": posterior_after,
        })

    if not ranked:
        return {"status": "ABSTAIN_NO_QUALIFIED_PROBE", "action": current_action,
                "current_expected_loss": current_risk, "evidence_scope_sha256": evidence_scope_sha256,
                "selected_probe": None, "ranked_candidates": [], "rejected_candidates": rejected,
                "rule": "No unqualified, duplicate, over-budget or non-informative probe is substituted."}
    ranked.sort(key=lambda row: (-row["value_per_primary_resource"],
                                 -row["expected_risk_reduction"],
                                 tuple(row["costs"][key] for key in sorted(resource_keys)),
                                 row["probe_id"]))
    return {"status": "PROBE_SELECTED", "action": current_action,
            "current_expected_loss": current_risk, "evidence_scope_sha256": evidence_scope_sha256,
            "selected_probe": ranked[0], "ranked_candidates": ranked,
            "rejected_candidates": rejected,
            "decision_change_probability_source": "caller-qualified-artifacts; scientific calibration not independently attested",
            "scope": "one-step acquisition plan; not an authorization or actor attribution"}
