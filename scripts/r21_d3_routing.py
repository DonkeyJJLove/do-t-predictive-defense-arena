#!/usr/bin/env python3
"""Reproducible R21-D3 finite-model certificate check; no real log claims."""
import hashlib
import itertools
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arena.certified_routing import DecisionModel


def model(k, scout, reliability):
    # P(route=scout | scout)=reliability/100; uniform residual mass.
    return DecisionModel(tuple(reliability * (k - 1) if i == scout else 100 - reliability
                               for i in range(k)), 99, 100, 9, 10)


def exhaustive():
    vectors = certificates = unresolved = 0
    for k in range(2, 9):
        for confidence in (25, 50, 60, 98, 100):
            for scout in range(k):
                m = model(k, scout, confidence)
                for bits in itertools.product((0, 1), repeat=k):
                    vectors += 1
                    expected = m.full(bits)
                    for budget in (0, 1, k):
                        got = m.certify(bits.__getitem__, budget)
                        if got['status'] == 'CERTIFIED':
                            assert got['decision'] == expected
                            certificates += 1
                        else:
                            assert budget < k and got['status'] == 'UNRESOLVED_BUDGET'
                            unresolved += 1
                        assert len(got['read_ids']) <= budget
    return {'distinct_model_vectors': vectors, 'certified_checks': certificates,
            'unresolved_budget_checks': unresolved, 'decision_mismatches': 0}


def scenario(k, calibrated, actual, seed, n=25000):
    rng = random.Random(seed)
    models = [model(k, j, calibrated) for j in range(k)]
    counts = dict(positive=0, negative=0, abstain=0, fp=0, fn=0, positives=0, negatives=0, positive_abstain=0, negative_abstain=0)
    full_reads = cert_reads = mismatches = bounded_unresolved = 0
    max_cert_reads = 0
    for _ in range(n):
        truth, route = rng.randrange(2), rng.randrange(k)
        scout = route if rng.randrange(100) < actual else (route + rng.randrange(1, k)) % k
        # Evaluator materializes the complete synthetic vector. The candidate
        # receives a read callback and the same scout as the full comparator.
        bits = [rng.randrange(2) for _ in range(k)]
        bits[route] = truth if rng.randrange(100) < 99 else 1 - truth
        m = models[scout]
        ref = m.full(bits)
        got = m.certify(bits.__getitem__)
        assert got['status'] == 'CERTIFIED'
        mismatches += ref != got['decision']
        counts[ref] += 1
        counts['positives' if truth else 'negatives'] += 1
        counts['fp'] += ref == 'positive' and truth == 0
        counts['fn'] += ref == 'negative' and truth == 1
        counts['positive_abstain'] += ref == 'abstain' and truth == 1
        counts['negative_abstain'] += ref == 'abstain' and truth == 0
        full_reads += k + 1  # includes the shared scout
        exercised = len(got['read_ids']) + 1
        cert_reads += exercised
        max_cert_reads = max(max_cert_reads, exercised)
        tight = m.certify(bits.__getitem__, 1)
        bounded_unresolved += tight['status'] != 'CERTIFIED'
    assert mismatches == 0
    return {'sensors': k, 'calibrated_scout_accuracy_pct': calibrated,
            'actual_scout_accuracy_pct': actual, 'seed': seed, 'sessions': n,
            'full_reads_including_scout': full_reads, 'certified_reads_including_scout': cert_reads,
            'read_reduction_pct': 100 * (1 - cert_reads / full_reads),
            'max_reads_including_scout': max_cert_reads, 'decision_mismatches': mismatches,
            'unresolved_with_two_total_read_cap': bounded_unresolved,
            'full_and_certified_metrics': counts,
            'fpr_all_negative_sessions': counts['fp'] / counts['negatives'],
            'fnr_all_positive_sessions': counts['fn'] / counts['positives'],
            'abstention_share': counts['abstain'] / n,
            'positive_not_resolved_share': (counts['fn'] + counts['positive_abstain']) / counts['positives']}


def main():
    paths = ['arena/certified_routing.py', 'scripts/r21_d3_routing.py']
    result = {'study': 'R21-D3', 'status': 'SYNTHETIC_MODEL_DECISION_EQUIVALENCE_NOT_VALIDATION',
              'source_sha256': {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in paths},
              'threshold': '0.90', 'relevant_sensor_accuracy': '0.99',
              'exhaustive': exhaustive(),
              'scenarios': [scenario(k, c, a, seed) for k, c, a, seed in (
                  (8, 98, 98, 2026121801), (64, 98, 98, 2026121802),
                  (64, 60, 60, 2026121803), (64, 98, 60, 2026121804))],
              'limitations': ['synthetic latent-route model; known likelihoods and majority-weight scout',
                              'read counts are not measured CPU, memory, or end-to-end latency',
                              'equivalence to a full frozen decoder does not establish accuracy under drift',
                              'a comparator using the same certificates can match this policy',
                              'no collector, live MOON, external validation or R21 holdout']}
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
