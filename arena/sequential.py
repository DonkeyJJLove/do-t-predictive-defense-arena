"""Exact adaptive finite-horizon evidence acquisition for R21 development.

The optimizer assumes the supplied prior, losses, probe likelihoods and costs
are calibrated for the target scope. It computes a Bayes-optimal policy under
those declared inputs and a hard multi-resource budget. The code does not
establish calibration, independence, operational efficacy or security benefit.
"""
from __future__ import annotations

from functools import lru_cache
import math


def _distribution(values: dict, expected: set[str], label: str) -> dict[str, float]:
    if type(values) is not dict or set(values) != expected:
        raise ValueError(f"{label}_hypothesis_set_mismatch")
    if any(type(x) not in (int, float) or not math.isfinite(x) or x < 0 for x in values.values()):
        raise ValueError(f"{label}_invalid_probability")
    total = math.fsum(values.values())
    if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-10):
        raise ValueError(f"{label}_must_sum_to_one")
    return {h: float(values[h]) / total for h in sorted(expected)}


def optimize_adaptive_policy(*, prior: dict[str, float],
                             losses: dict[str, dict[str, float]],
                             probes: list[dict],
                             resource_budget: dict[str, int],
                             resource_prices: dict[str, float]) -> dict:
    """Return the minimum expected-loss policy over all budget-feasible trees.

    Each probe has an ID, an outcome->hypothesis likelihood table, and a
    positive integer resource-cost vector. Prices translate resource units to
    the same declared objective units as the loss matrix; hard caps are also
    enforced per dimension. The same probe cannot be repeated within a path.
    """
    if type(prior) is not dict or len(prior) < 2 or any(type(h) is not str or not h for h in prior):
        raise ValueError("at_least_two_named_hypotheses_required")
    hs = set(prior)
    p0 = _distribution(prior, hs, "prior")
    if type(losses) is not dict or not losses:
        raise ValueError("loss_matrix_required")
    for action, row in losses.items():
        if type(action) is not str or not action or type(row) is not dict or set(row) != hs:
            raise ValueError("loss_matrix_invalid")
        if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in row.values()):
            raise ValueError("loss_matrix_invalid")
    if type(resource_budget) is not dict or not resource_budget or set(resource_budget) != set(resource_prices):
        raise ValueError("resource_vector_mismatch")
    keys = sorted(resource_budget)
    if any(type(resource_budget[k]) is not int or resource_budget[k] < 0 for k in keys):
        raise ValueError("resource_budget_invalid")
    if any(type(resource_prices[k]) not in (int, float) or not math.isfinite(resource_prices[k]) or resource_prices[k] < 0 for k in keys):
        raise ValueError("resource_price_invalid")
    if type(probes) is not list:
        raise ValueError("probe_list_required")
    parsed = []
    ids = set()
    for probe in probes:
        if type(probe) is not dict:
            raise ValueError("probe_invalid")
        pid = probe.get("probe_id")
        if type(pid) is not str or not pid or pid in ids:
            raise ValueError("probe_ids_must_be_unique")
        ids.add(pid)
        costs = probe.get("costs")
        if type(costs) is not dict or set(costs) != set(keys) or any(type(costs[k]) is not int or costs[k] <= 0 for k in keys):
            raise ValueError("probe_cost_vector_invalid")
        outcomes = probe.get("outcomes")
        if type(outcomes) is not dict or len(outcomes) < 2:
            raise ValueError("probe_outcomes_required")
        likelihood = {}
        for outcome, row in outcomes.items():
            if type(outcome) is not str or not outcome or type(row) is not dict or set(row) != hs:
                raise ValueError("probe_likelihood_invalid")
            if any(type(x) not in (int, float) or not math.isfinite(x) or x < 0 or x > 1 for x in row.values()):
                raise ValueError("probe_likelihood_invalid")
            likelihood[outcome] = {h: float(row[h]) for h in sorted(hs)}
        for h in hs:
            if not math.isclose(math.fsum(likelihood[o][h] for o in likelihood), 1.0, rel_tol=0.0, abs_tol=1e-10):
                raise ValueError("probe_likelihoods_must_sum_to_one")
        parsed.append({"probe_id": pid, "costs": tuple(costs[k] for k in keys), "outcomes": likelihood})
    parsed.sort(key=lambda x: x["probe_id"])
    loss_rows = {a: {h: float(losses[a][h]) for h in sorted(hs)} for a in sorted(losses)}

    def terminal(p):
        return min((math.fsum(p[h] * loss_rows[a][h] for h in hs), a) for a in loss_rows)

    @lru_cache(maxsize=None)
    def solve(prob_tuple, budget_tuple, used_tuple):
        p = dict(zip(sorted(hs), prob_tuple))
        budget = dict(zip(keys, budget_tuple))
        best_loss, best_action = terminal(p)
        best = {"kind": "stop", "action": best_action}
        used = set(used_tuple)
        for probe in parsed:
            if probe["probe_id"] in used:
                continue
            if any(probe["costs"][i] > budget_tuple[i] for i in range(len(keys))):
                continue
            continuation, branches = 0.0, {}
            for outcome in sorted(probe["outcomes"]):
                joint = {h: p[h] * probe["outcomes"][outcome][h] for h in hs}
                mass = math.fsum(joint.values())
                if mass <= 0:
                    continue
                after = tuple(joint[h] / mass for h in sorted(hs))
                next_budget = tuple(budget_tuple[i] - probe["costs"][i] for i in range(len(keys)))
                cost = math.fsum(probe["costs"][i] * float(resource_prices[keys[i]]) for i in range(len(keys)))
                branch_loss, branch_plan = solve(after, next_budget, tuple(sorted(used | {probe["probe_id"]})))
                continuation += mass * branch_loss
                branches[outcome] = {"probability": mass, "plan": branch_plan}
            total = continuation + cost
            if total < best_loss - 1e-12:
                best_loss = total
                best = {"kind": "probe", "probe_id": probe["probe_id"], "costs": dict(zip(keys, probe["costs"])), "branches": branches}
        return best_loss, best

    initial = tuple(p0[h] for h in sorted(hs))
    budget0 = tuple(resource_budget[k] for k in keys)
    expected_loss, policy = solve(initial, budget0, ())
    return {"status": "OPTIMAL_FOR_DECLARED_FINITE_MODEL", "expected_total_loss": expected_loss,
            "terminal_loss_only": terminal(p0)[0], "resource_budget": resource_budget,
            "resource_prices": resource_prices, "policy": policy,
            "qualification": "mathematical optimum conditional on supplied model; no empirical or operational validation"}
