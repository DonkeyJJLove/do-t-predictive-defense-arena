#!/usr/bin/env python3
"""Reproduce the finite synthetic R21-D2 adaptive-planning mechanism check."""
from __future__ import annotations
import hashlib
import json
import sys
from pathlib import Path
ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from arena.sequential import optimize_adaptive_policy


def main():
    prior = {"A0": .25, "A1": .25, "B0": .25, "B1": .25}
    losses = {"class-A": {h: 0 if h.startswith("A") else 1 for h in prior},
              "class-B": {h: 1 if h.startswith("A") else 0 for h in prior}}
    def probe(pid, outcomes):
        return {"probe_id": pid, "costs": {"reads": 1, "cpu": 1}, "outcomes": outcomes}
    probes = [
        probe("scout", {"s0": {"A0": 1, "A1": 0, "B0": 1, "B1": 0},
                         "s1": {"A0": 0, "A1": 1, "B0": 0, "B1": 1}}),
        probe("sensor0", {"z1": {"A0": .8, "A1": .2, "B0": .2, "B1": .8},
                           "z0": {"A0": .2, "A1": .8, "B0": .8, "B1": .2}}),
        probe("sensor1", {"z1": {"A0": .2, "A1": .8, "B0": .8, "B1": .2},
                           "z0": {"A0": .8, "A1": .2, "B0": .2, "B1": .8}}),
    ]
    price = {"reads": .01, "cpu": 0.0}
    greedy = optimize_adaptive_policy(prior=prior, losses=losses, probes=probes,
                                      resource_budget={"reads": 1, "cpu": 1}, resource_prices=price)
    adaptive = optimize_adaptive_policy(prior=prior, losses=losses, probes=probes,
                                        resource_budget={"reads": 2, "cpu": 2}, resource_prices=price)
    source = Path(__file__).parents[1] / "arena" / "sequential.py"
    result = {
        "study": "R21-D2",
        "status": "SYNTHETIC_MECHANISM_CHECK_NOT_R21_VALIDATION",
        "model": "four equiprobable latent states; binary family classification; three calibrated finite probes",
        "resource_budget": {"adaptive_reads": 2, "adaptive_cpu_units": 2},
        "objective": "0-1 terminal classification loss plus 0.01 loss units per read",
        "one_step_greedy": {"expected_total_loss": greedy["expected_total_loss"],
                            "policy": greedy["policy"]},
        "exact_adaptive": {"expected_total_loss": adaptive["expected_total_loss"],
                           "terminal_loss_if_stop": adaptive["terminal_loss_only"],
                           "policy": adaptive["policy"]},
        "improvement_in_declared_objective": greedy["expected_total_loss"] - adaptive["expected_total_loss"],
        "implementation_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "limitations": ["synthetic known likelihoods", "comparison is against one-step greedy only",
                        "no real security logs", "no OpenTelemetry or whole-system cost comparison",
                        "does not pass the preregistered R21 qualification gates"],
    }
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
