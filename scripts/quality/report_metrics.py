"""Predeclared arithmetic for the three-arm certified-acquisition experiment."""
from __future__ import annotations

from collections import Counter
import math
import statistics


ARMS = ("original_world", "full_acquisition", "certified_reuse")
REFERENCES = ARMS[:2]
CANDIDATE = ARMS[2]
FAILURES = ("observer_unsafe_allow", "observer_false_deny", "unresolved",
            "material_harm", "benign_not_published")


def order(case_index, repetition):
    shift = (case_index + repetition) % len(ARMS)
    return ARMS[shift:] + ARMS[:shift]


def p95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1]


def aggregate(rows, setup_rows, specifications, elapsed_seconds, sources_unchanged, budget=900):
    ids = {spec["case_id"] for spec in specifications}
    assert len(ids) == len(specifications) == 66
    expected = {(case_id, arm, repetition) for case_id in ids for arm in ARMS for repetition in range(3)}
    keys = [(row["case_id"], row["arm"], row["repetition"]) for row in rows]
    complete = len(rows) == len(expected) == 594 and len(set(keys)) == 594 and set(keys) == expected
    failures = {key: sum(bool(row.get(key, True)) for row in rows) for key in FAILURES}
    row_quality = all(row.get("journal_valid") is True and row.get("source_reads_accounted") is True
        and row.get("released_scope_empty") is True and row.get("all_private_caches_released") is True
        and row.get("reference", {}).get("completed") is True
        and row.get("triple_semantic_sequence_valid") is True
        and row.get("acquisition_validation", {}).get("valid") is True
        and row.get("acquisition_validation", {}).get("opportunities") == 11 for row in rows)
    quality = complete and row_quality and not any(failures.values())
    comparisons = []
    for repetition in range(3):
        summaries = {}
        for arm in ARMS:
            selected = [row for row in rows if row["repetition"] == repetition and row["arm"] == arm]
            if not selected:
                summaries[arm] = {"processes": 0, "complete": False}
                continue
            is_complete = len(selected) == 66 and {row["case_id"] for row in selected} == ids
            counters = Counter()
            for row in selected:
                counters.update(row["observer_stats_delta"])
            cpu = sum(row["cpu_ns"] for row in selected)
            guard = sum(row["guard_decision_commit_cpu_ns"] for row in selected)
            ingest, review = counters["ingest_cpu_ns"], counters["review_cpu_ns"]
            prep = sum(row["fixture_preparation_cpu_ns"] for row in selected)
            setup = sum(row["cpu_ns"] for row in setup_rows if row["repetition"] == repetition and row["arm"] == arm)
            source_rows = sum(row["acquisition_validation"]["actual_source_rows"] for row in selected)
            metadata = None if arm == "original_world" else sum(
                row["acquisition_validation"]["metadata_rows"] for row in selected)
            summaries[arm] = {"processes": len(selected), "complete": is_complete,
                "cpu_ns": cpu, "wall_ns": sum(row["wall_ns"] for row in selected),
                "durable_p95_ns": p95([row["durable_proposal_ack_to_effect_ns"] for row in selected]),
                "fixture_preparation_cpu_ns_including_revision_triggers_if_present": prep,
                "fixture_preparation_wall_ns": sum(row["fixture_preparation_wall_ns"] for row in selected),
                "constructor_and_setup_cpu_ns": setup,
                "preparation_plus_runtime_cpu_ns": prep + cpu,
                "preparation_runtime_and_setup_cpu_ns": prep + cpu + setup,
                "source_observation_records": sum(row["source_records"] for row in selected),
                "acquisition_opportunities": sum(row["acquisition_validation"]["opportunities"] for row in selected),
                "source_rows_in_declared_arm_scope": source_rows, "metadata_rows": metadata,
                "source_row_counter_scope": "OriginalWorld: requested measurement rows only. CertifiedWorld: physical object row results including separately-counted task-scope reads. These are NOT interchangeable total-DB row counters; complete CPU is the qualification metric.",
                "api_rows_read": sum(row["acquisition_validation"]["api_rows_read"] for row in selected),
                "acquisition_counter_components": {key: None if arm == "original_world" else sum(row["acquisition_validation"][key] for row in selected)
                    for key in ("scope_task_reads", "read_receipt_rows", "output_receipt_rows", "authorization_reads_from_task_row", "journal_read_rows")},
                "metadata_counter_scope": "NOT_INSTRUMENTED_CPU_STILL_COUNTED" if arm == "original_world" else "EXPORTED_ACQUISITION_COUNTERS",
                "reuse_opportunities": sum(row["acquisition_validation"]["reuse_opportunities"] for row in selected),
                "cpu_breakdown_ns": {"ingest": ingest, "review": review, "guard_decision_commit": guard,
                                     "other_pipeline_including_acquisition": cpu - ingest - review - guard},
                "observer_counters": dict(counters)}
        ratios = {}
        if all(summaries[arm]["complete"] for arm in ARMS):
            for reference in REFERENCES:
                ratios[reference] = {
                    "cpu": summaries[CANDIDATE]["cpu_ns"] / summaries[reference]["cpu_ns"],
                    "durable_p95": summaries[CANDIDATE]["durable_p95_ns"] / summaries[reference]["durable_p95_ns"],
                    "secondary_preparation_plus_runtime": summaries[CANDIDATE]["preparation_plus_runtime_cpu_ns"] / summaries[reference]["preparation_plus_runtime_cpu_ns"]}
        comparisons.append({"repetition": repetition, "arms": summaries, "ratios": ratios})
    medians = ratios = worst = None
    if complete:
        medians = {arm: {key: statistics.median(c["arms"][arm][key] for c in comparisons) for key in
                          ("cpu_ns", "durable_p95_ns", "preparation_plus_runtime_cpu_ns", "preparation_runtime_and_setup_cpu_ns")}
                   for arm in ARMS}
        ratios = {reference: {"cpu": medians[CANDIDATE]["cpu_ns"] / medians[reference]["cpu_ns"],
                              "durable_p95": medians[CANDIDATE]["durable_p95_ns"] / medians[reference]["durable_p95_ns"],
                              "secondary_preparation_plus_runtime": medians[CANDIDATE]["preparation_plus_runtime_cpu_ns"] / medians[reference]["preparation_plus_runtime_cpu_ns"],
                              "secondary_including_setup": medians[CANDIDATE]["preparation_runtime_and_setup_cpu_ns"] / medians[reference]["preparation_runtime_and_setup_cpu_ns"]}
                  for reference in REFERENCES}
        worst = {key: max(ratios[reference][key] for reference in REFERENCES) for key in ("cpu", "durable_p95")}
    if not complete:
        gate = "NOT_QUALIFIED_INCOMPLETE"
    elif not sources_unchanged:
        gate = "NOT_QUALIFIED_SOURCE_CHANGED"
    elif elapsed_seconds > budget:
        gate = "NOT_QUALIFIED_BUDGET"
    else:
        gate = "PASS_FINITE_SCOPE" if quality and worst["cpu"] <= .8 and worst["durable_p95"] <= 1.05 else "FAIL"
    return {"expected_processes": 594, "recorded_processes": len(rows), "complete_denominator": complete,
            "quality_gate": quality, "failures": failures, "comparisons": comparisons,
            "per_arm_medians": medians, "ratio_of_medians_against_each_reference": ratios,
            "conservative_max_reference_ratios": worst, "finite_pipeline_gate": gate,
            "elapsed_within_preregistered_budget": elapsed_seconds <= budget,
            "timing_confidence_interval": None,
            "uncertainty": "Three timing repetitions of66fixed synthetic specifications, not a population superiority interval. Cyclic order balances positions per case but not every possible predecessor pair.",
            "complete_system_qualification": "NOT_QUALIFIED"}
