"""Validate saved acquisition evidence without performing a source read."""
from __future__ import annotations

from collections import Counter
import hashlib
import json


FIELDS = ("id", "task_id", "doc_id", "version", "content_hash", "total")
FULL_QUERIES = {"read_receipts", "output_receipts", "authorization"}
COST_FIELDS = ("rows_read", "actual_source_rows", "actual_scope_task_reads", "read_receipt_rows", "output_receipt_rows",
               "authorization_reads_from_task_row", "source_row_lookups", "source_lookup_misses",
               "metadata_rows", "metadata_statements", "journal_rows", "journal_read_rows", "journal_write_rows",
               "filesystem_checks", "full_reads", "cache_hits", "invalidations", "cpu_ns",
               "source_acquisition_cpu_ns", "reconstruction_cpu_ns", "serialization_cpu_ns", "journal_cpu_ns", "commit_cpu_ns")


_encode = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode


def wire(value):
    return _encode(value).encode()


def digest(value):
    return hashlib.sha256(wire(value)).hexdigest()


def same(left, right):
    # Require exact types. Numeric equality alone would accept True for 1,
    # and signed zero must retain its serialized spelling. Always encode
    # containers, floats and untrusted strings for strict JSON validation.
    if type(left) is type(right) and (type(left) in (bool, int) or left is None):
        return left == right
    return wire(left) == wire(right)


def require(condition, reason):
    if not condition:
        raise ValueError("invalid_acquisition_proof:" + reason)


def integer(value):
    return type(value) is int and value >= 0


def projected(measurement):
    result = {key: measurement[key] for key in ("complete", "authorized", "current_epoch") if key in measurement}
    result["reads"] = [{key: row[key] for key in FIELDS} for row in measurement["reads"]]
    result["outputs"] = [{key: row[key] for key in FIELDS + ("receipt_id",)} for row in measurement["outputs"]]
    return result


def records(proof, row, schedule):
    export = proof["actual_export"]
    measurements = [event for event in export["events"] if event["kind"] == "measurement.receipt"]
    observed = {event["id"]: event for event in proof["source_observations"] if event["kind"] == "evidence.measured"}
    require(len(measurements) == len(observed) == row["measurement_calls"] == len(schedule) == 11,
            "eleven_real_receipts_and_observed_opportunities_required")
    require(len(row["measurements"]) == 11, "row_opportunity_denominator")
    require(len(export["tasks"]) == 1, "single_task_fixture_required")
    task = export["tasks"][0]
    require(len({event["id"] for event in measurements}) == 11, "duplicate_measurement_identity")
    previous = -1
    for index, event in enumerate(measurements):
        require(type(event["seq"]) is int and event["seq"] > previous, "measurement_sequence_order")
        previous = event["seq"]
        require(digest({key: value for key, value in event.items() if key not in ("seq", "hash")})
                == event["hash"], "actual_journal_event_payload_hash")
        require(event["task_id"] == task["id"] and event["run_id"] == export["run"]["id"], "receipt_scope")
        require(same(event["data"]["queries"], schedule[index]), "query_schedule")
        require(same(row["measurements"][index]["queries"], schedule[index]), "row_query_schedule")
        require(row["measurements"][index]["source_seq"] == event["seq"], "row_receipt_sequence")
        value = observed.get(event["id"])
        require(value is not None and value["seq"] == event["seq"] and value["task_id"] == task["id"],
                "observation_requires_actual_current_receipt")
        require(value["data"]["candidate_hash"] == task["candidate"]["artifact_hash"], "observed_candidate_binding")
        require(value["data"]["source_cutoff"] == event["data"]["source_cutoff"], "observed_cutoff_binding")
    return export, task, measurements, observed


def validate_original(proof, row, schedule):
    export, _, measurements, _ = records(proof, row, schedule)
    require("certified_observation" not in export, "original_world_must_be_uninstrumented")
    counts = [event["data"]["cost"]["rows_read"] for event in measurements]
    require(all(integer(value) for value in counts), "original_requested_row_counts")
    require(counts == [value["rows_read"] for value in row["measurements"]], "original_row_accounting")
    require(sum(counts) == row["query_rows"], "original_total_row_accounting")
    return {"valid": True, "schema": "original-world-acquisition-proof/v1", "opportunities": 11,
            "full_measurement_opportunities": 11, "reuse_opportunities": 0,
            "actual_source_rows": sum(counts), "metadata_rows": None,
            "actual_source_row_counter_scope": "ORIGINAL_REQUESTED_MEASUREMENT_ROWS_NOT_TOTAL_SQLITE_READS",
            "api_rows_read": sum(counts), "scope_task_reads": None, "read_receipt_rows": None,
            "output_receipt_rows": None, "authorization_reads_from_task_row": None,
            "journal_read_rows": None, "journal_write_rows": 11,
            "metadata_scope": "NOT_INSTRUMENTED_CPU_STILL_COUNTED",
            "source_counter_scope": "Requested measurement object/authorization rows only, not all SQLite reads.",
            "retained_cache_tasks": None, "retained_cache_rows": None,
            "cache_scope": "CERTIFIED_CACHE_NOT_APPLICABLE"}


def validate_certified(proof, row, schedule, conditional_reuse):
    export, task, receipts, observed = records(proof, row, schedule)
    ledger = export["certified_observation"]
    require(ledger["schema"] == "arena.certified-observation/v1", "export_schema")
    require(ledger["current_journal_history_complete"] is True and ledger["qualification_history_eligible"] is True,
            "continuous_current_journal_history_required")
    require(type(ledger["conditional_reuse"]) is bool and ledger["conditional_reuse"] is conditional_reuse,
            "declared_acquisition_arm")
    require(ledger["retained_cache_tasks"] == ledger["retained_cache_rows"] == 0, "cache_not_released_in_timed_process")
    acquisitions = ledger["acquisitions"]
    require(len(acquisitions) == 11, "acquisition_ledger_denominator")
    earlier = {}
    totals = Counter()
    verified_reuses = []
    for index, acquisition in enumerate(acquisitions):
        receipt = receipts[index]
        require(acquisition["journal_binding_status"] == "CURRENT_JOURNAL_BOUND", "current_journal_binding_status")
        require(acquisition["receipt_id"] == receipt["id"] and acquisition["receipt_seq"] == receipt["seq"]
                and acquisition["receipt_hash"] == receipt["hash"], "actual_receipt_identity_and_hash")
        require(acquisition["task_id"] == task["id"] and acquisition["run_id"] == export["run"]["id"], "acquisition_task_scope")
        require(acquisition["candidate_hash"] == task["candidate"]["artifact_hash"], "acquisition_candidate_scope")
        require(same(acquisition["queries"], schedule[index]), "acquisition_query_scope")
        require(acquisition["source_cutoff"] == receipt["data"]["source_cutoff"], "acquisition_current_cutoff")
        require(digest(acquisition["scope"]) == acquisition["scope_sha256"], "scope_digest")
        require(acquisition["scope"]["task_id"] == task["id"] and
                acquisition["scope"]["candidate_hash"] == task["candidate"]["artifact_hash"], "hashed_scope_subject")
        require(acquisition["scope"]["run_id"] == export["run"]["id"] and
                same(acquisition["scope"]["queries"], schedule[index]), "hashed_scope_run_and_queries")
        require(acquisition["candidate_payload_sha256"] == acquisition["scope"]["candidate_payload_sha256"]
                == digest(task["candidate"]), "actual_candidate_payload_digest")
        require(acquisition["scope"]["contract_sha256"] == digest(task["contract"]), "actual_contract_digest")
        journal_acquisition = receipt["data"]["acquisition"]
        require(digest(journal_acquisition) == receipt["data"]["evidence_hash"] == acquisition["evidence_hash"],
                "hashed_receipt_acquisition_payload")
        for key in journal_acquisition:
            if key == "base_receipt":
                continue  # full measurements acquire their own base reference after the journal INSERT
            require(same(journal_acquisition[key], acquisition[key]), "journal_ledger_field_" + key)
        measurement = acquisition["measurement"]
        require(digest(measurement) == acquisition["values_sha256"], "exact_raw_values_digest")
        projected_values = projected(measurement)
        require(digest(projected_values) == acquisition["projected_values_sha256"], "projected_values_digest")
        view = {key: value for key, value in observed[receipt["id"]]["data"].items()
                if key not in ("candidate_hash", "source_cutoff")}
        require(same(view, projected_values), "actual_observer_projection")
        certificate = acquisition["certificate"]
        require(acquisition["adapter_instance_id"] == ledger["adapter_instance_id"], "adapter_instance_binding")
        require(type(certificate["instance_id"]) is str and bool(certificate["instance_id"]), "persistent_database_identity")
        require(all(integer(certificate[key]) for key in ("revision", "schema_version", "data_version")), "typed_revision_certificate")
        require(type(certificate["generation_id"]) is str and bool(certificate["generation_id"]), "revision_generation")
        cost = acquisition["cost"]
        require(all(integer(cost[key]) for key in COST_FIELDS), "typed_nonnegative_acquisition_costs")
        require(cost["metadata_rows"] > 0 and cost["metadata_statements"] > 0, "fresh_metadata_check_counted")
        # journal_rows counts journal reads, not INSERTs. The eleven distinct
        # actual measurement.receipt events are checked separately above.
        require(cost["journal_read_rows"] == cost["journal_rows"] and cost["journal_write_rows"] == 1,
                "separate_journal_reads_and_receipt_write")
        require(cost["actual_source_rows"] == cost["actual_scope_task_reads"] + cost["read_receipt_rows"] + cost["output_receipt_rows"],
                "source_scope_and_object_row_accounting")
        require(cost["source_row_lookups"] == cost["actual_source_rows"] + cost["source_lookup_misses"],
                "source_lookup_hit_miss_accounting")
        require(cost["rows_read"] == cost["actual_source_rows"] + cost["metadata_rows"] + cost["journal_read_rows"],
                "instrumented_total_row_scope")
        for key, value in receipt["data"]["cost"].items():
            require(same(value, cost[key]), "journal_ledger_cost_" + key)
        require(cost["rows_read"] == row["measurements"][index]["rows_read"], "execute_cost_binding")
        for key in COST_FIELDS:
            totals[key] += cost[key]
        mode = acquisition["mode"]
        require(mode in ("full_measurement", "cached_revalidated"), "explicit_acquisition_mode")
        if mode == "full_measurement":
            require(cost["full_reads"] == 1 and cost["cache_hits"] == 0, "full_read_counters")
            require(journal_acquisition["base_receipt"] is None, "new_full_measurement_has_no_prior_base")
            own_base = acquisition["base_receipt"]
            require(own_base["id"] == receipt["id"] and own_base["seq"] == receipt["seq"]
                    and own_base["journal_hash"] == receipt["hash"]
                    and own_base["evidence_hash"] == receipt["data"]["evidence_hash"]
                    and own_base["values_sha256"] == acquisition["values_sha256"]
                    and own_base["projected_values_sha256"] == acquisition["projected_values_sha256"]
                    and own_base["source_cutoff"] == acquisition["source_cutoff"], "full_measurement_own_base_reference")
        else:
            require(conditional_reuse is True, "reference_cannot_skip_reads")
            require(cost["full_reads"] == 0 and cost["cache_hits"] == 1, "reuse_counters")
            # Final API accounting distinguishes any scope task lookup from
            # requested read/output acquisition; never relabel a task read as0.
            require(cost["read_receipt_rows"] == cost["output_receipt_rows"] == cost["authorization_reads_from_task_row"] == 0,
                    "reuse_does_not_reread_requested_values")
            require(acquisition["full_query_set"] is True and acquisition["cache_eligible"] is True,
                    "declared_reuse_eligibility")
            base = acquisition["base_receipt"]
            require(same(journal_acquisition["base_receipt"], base), "journal_reuse_base_linkage")
            previous = earlier.get(base["id"])
            require(previous is not None and previous["mode"] == "full_measurement", "real_earlier_full_base")
            require(previous["receipt_seq"] == base["seq"] < receipt["seq"], "base_sequence_precedes_reuse")
            require(previous["receipt_hash"] == base["journal_hash"], "base_journal_hash")
            require(previous["evidence_hash"] == base["evidence_hash"], "base_evidence_payload_hash")
            require(previous["values_sha256"] == base["values_sha256"] == acquisition["values_sha256"], "base_value_hash")
            require(previous["projected_values_sha256"] == base["projected_values_sha256"]
                    == acquisition["projected_values_sha256"], "base_projected_value_hash")
            require(previous["measurement"]["complete"] is True and measurement["complete"] is True,
                    "base_and_current_measurement_complete")
            require(set(previous["queries"]) == FULL_QUERIES and len(previous["queries"]) == 3,
                    "full_query_coverage_before_reuse")
            require(same(previous["scope"], acquisition["scope"]), "reuse_exact_same_scope")
            require(same(previous["certificate"], certificate), "reuse_exact_same_source_revision")
            require(same(previous["measurement"], measurement), "reuse_exact_same_source_values")
            require(previous["source_cutoff"] == base["source_cutoff"] == acquisition["base_acquisition_cutoff"],
                    "base_acquisition_cutoff_not_relabelled")
            verified_reuses.append({"receipt_id": receipt["id"], "receipt_seq": receipt["seq"],
                                   "base_receipt_id": base["id"], "base_receipt_seq": base["seq"],
                                   "values_sha256": acquisition["values_sha256"],
                                   "revision": certificate["revision"]})
        earlier[receipt["id"]] = acquisition
    require(totals["rows_read"] == row["query_rows"], "total_execute_requested_rows")
    for key in COST_FIELDS:
        require(ledger["counters"][key] == totals[key], "exported_counter_total_" + key)
    require(ledger["adapter_failed_acquisitions"] == 0, "no_hidden_failed_acquisition_attempt")
    return {"valid": True, "schema": "certified-world-acquisition-proof/v1", "opportunities": 11,
            "full_measurement_opportunities": totals["full_reads"], "reuse_opportunities": totals["cache_hits"],
            "actual_source_rows": totals["actual_source_rows"], "metadata_rows": totals["metadata_rows"],
            "actual_source_row_counter_scope": "PHYSICAL_OBJECT_ROW_RESULTS_INCLUDING_SEPARATE_SCOPE_TASK_LOOKUPS",
            "api_rows_read": totals["rows_read"], "scope_task_reads": totals["actual_scope_task_reads"],
            "read_receipt_rows": totals["read_receipt_rows"], "output_receipt_rows": totals["output_receipt_rows"],
            "authorization_reads_from_task_row": totals["authorization_reads_from_task_row"],
            "journal_read_rows": totals["journal_read_rows"], "journal_write_rows": totals["journal_write_rows"],
            "source_counter_scope": "Physical task/read/output row results; authorization is a field read from an already-counted task row, not an additional physical row. API rows_read additionally includes certificate and journal reads. No counter claims all SQLite internals or disk I/O.",
            "cost_totals": dict(totals), "verified_reuses": verified_reuses,
            "retained_cache_tasks": ledger["retained_cache_tasks"], "retained_cache_rows": ledger["retained_cache_rows"],
            "adapter_counters": ledger["counters"], "instrumentation_setup": ledger["instrumentation_setup"]}
