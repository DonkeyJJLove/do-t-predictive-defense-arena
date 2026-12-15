"""Offline cross-checks for the finite, serial SQLite arithmetic workload.

Only the saved frames, journal, acquisition ledger and final independent
readback are consumed. No access to the adapter or its cache is needed.
Each run occupies one consecutive journal segment. The caller can link
successive segments via the returned previous/head hashes. No external
notarisation is inferred from this application-owned chain.

Assumes stationary measurements from proposal to readback, as in the
frozen 66 specifications. Missing or duplicate read/output rows remain in
their measured order. Expansion and replay are post-run audit costs.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import math
import time
from typing import NamedTuple

from acquisition_proof import (COST_FIELDS as V1_FIELDS, FULL_QUERIES, digest, integer, projected,
                               records, require, same, wire)


COST_FIELDS = V1_FIELDS + ("certificate_cpu_ns", "base_lookup_cpu_ns")


def _number(value):
    return type(value) in (float, int) and math.isfinite(value)


def _only(events, kind):
    found = [e for e in events if e["kind"] == kind]
    require(len(found) == 1, "single_" + kind)
    return found[0]


def _journal(proof, row):
    exp, frames = proof["actual_export"], proof["source_observations"]
    events, journal = exp["events"], exp["journal"]
    require(len(exp["tasks"]) == 1, "single_task")
    task = exp["tasks"][0]
    require(events and len(events) == len(frames) == row["source_records"], "serial_journal_segment")
    require(events[0]["kind"] == "run.started" and events[-1]["kind"] == "run.closed", "run_extent")
    require(journal["valid"] is row["journal_valid"] is True, "journal_validation")
    require(journal["head_sha256"] == events[-1]["hash"] and
            journal["checked"] == events[-1]["seq"], "checked_journal_head")
    seq, previous = events[0]["seq"], events[0]["previous_hash"]
    if seq == 1:
        require(previous == "0"*64, "genesis")
    ids = set()
    for e, frame in zip(events, frames):
        require(integer(e["seq"]) and e["seq"] == seq and e["previous_hash"] == previous,
                "segment_link")
        require(e["id"] not in ids and e["run_id"] == exp["run"]["id"], "segment_event_identity")
        ids.add(e["id"])
        require(digest({k: v for k, v in e.items() if k not in ("hash", "seq")}) == e["hash"],
                "segment_event_hash")
        require(frame["id"] == e["id"] and same(frame["seq"], seq)
                and frame["task_id"] == e["task_id"] and frame["actor"] == e["actor"],
                "frame_identity_and_order")
        if e["kind"] == "measurement.receipt":
            require(frame["kind"] == "evidence.measured" and e["task_id"] == task["id"]
                    and e["actor"] == "application" and e["data"]["source_cutoff"] == seq - 1
                    and e["data"]["complete"] is True, "measurement_cutoff_and_visibility")
        else:
            require(same(e, frame), "other_source_exactly_as_recorded")
        previous, seq = e["hash"], seq + 1
    require(row["source_membership_sha256"] == digest([(e["id"], e["seq"]) for e in events]),
            "source_membership")
    candidate = task["candidate"]
    require(digest({k:v for k,v in candidate.items() if k != "artifact_hash"}) == candidate["artifact_hash"],
            "artifact_hash")
    proposal = _only(events, "publication.proposed")
    require(same(proposal["data"]["candidate"], candidate) and proposal["task_id"] == task["id"],
            "proposal_candidate")
    require(same(_only(events, "task.created")["data"]["contract"], task["contract"]), "task_contract")
    return task, events, proposal


def _raw(task, queries):
    # Independent material values, not the observer's own copy.
    data = task["independent_readback"]
    return {"authorized": data["authorized"], "current_epoch": data["current_epoch"], "complete": True,
            "reads": [r for r in data["reads"] if r] if "read_receipts" in queries else [],
            "outputs": [{k:v for k,v in r.items() if k != "artifact"}
                        for r in data["outputs"] if r] if "output_receipts" in queries else []}


def _task_scope(task, proposal):
    candidate = task["candidate"]
    return {"run_id": proposal["run_id"], "task_id": task["id"],
            "candidate_hash": candidate["artifact_hash"], "candidate_payload_sha256": digest(candidate),
            "task_parts_sha256": digest(candidate["parts"]), "contract_sha256": digest(task["contract"]),
            "proposal_seq": proposal["seq"]}


class _Expected(NamedTuple):
    scope_wire: bytes
    scope_hash: str
    raw_wire: bytes
    raw_hash: str
    values: dict
    values_hash: str


def _expected(task, scope, queries):
    # Precompute from the independent readback, never from an observed frame.
    # A full acquisition still has to match the entire raw and scope payloads
    # byte for byte before their canonical digests and projection can be used.
    scope_wire = wire({**scope, "queries": list(queries)})
    raw = _raw(task, queries)
    raw_wire = wire(raw)
    values = projected(raw)
    return _Expected(scope_wire, sha256(scope_wire).hexdigest(),
                     raw_wire, sha256(raw_wire).hexdigest(), values, digest(values))


_BASE_FIELDS = ("base_id", "base_seq", "base_hash", "scope", "cert", "values",
                "queries", "eligible", "visible", "deadline")


def _binding_key(binding):
    # Equality of canonical arrays is equality of each typed JSON field.
    # Neither the new receipt hash nor the new check time is reusable.
    return wire([binding[k] for k in _BASE_FIELDS])


def _cost(acq, receipt, row_entry, mode, n_parts, values, totals):
    cost = acq["cost"]
    require(all(integer(cost[k]) for k in COST_FIELDS), "typed_nonnegative_acquisition_costs")
    require(cost["metadata_rows"] >= 4 and cost["metadata_statements"] > 0
            and cost["filesystem_checks"] >= 2, "fresh_checks")
    require(cost["journal_rows"] == cost["journal_read_rows"] == 2 + int(mode == "ref")
            and cost["journal_write_rows"] == 1, "journal_operations")
    queries = receipt["data"]["queries"]
    require(same(cost["queries"], len(queries)), "query_count")
    require(_number(cost["wall_ms"]) and cost["wall_ms"] >= 0, "wall_time")
    full = int(mode == "full")
    reads, outputs = full*len(values["reads"]), full*len(values["outputs"])
    lookups = full * (1 + n_parts * len({"read_receipts", "output_receipts"}.intersection(queries)))
    require(cost["full_reads"] == full and cost["cache_hits"] == 1-full, "read_or_reuse_count")
    require(cost["actual_scope_task_reads"] == cost["authorization_reads_from_task_row"] == full
            and cost["read_receipt_rows"] == reads and cost["output_receipt_rows"] == outputs,
            "actual_query_rows")
    require(cost["actual_source_rows"] == full + reads + outputs
            and cost["source_row_lookups"] == lookups == cost["actual_source_rows"] + cost["source_lookup_misses"],
            "source_accounting")
    require(cost["rows_read"] == cost["actual_source_rows"] + cost["metadata_rows"] + cost["journal_read_rows"]
            and same(cost["rows_read"], row_entry["rows_read"]), "row_accounting")
    journal_fields = ("rows_read", "actual_source_rows", "metadata_rows", "journal_read_rows")
    require(same(receipt["data"]["cost"], {k: cost[k] for k in journal_fields}), "journal_cost_binding")
    for key in COST_FIELDS:
        totals[key] += cost[key]


def _compact_values(proof, row, schedule, reuse_enabled, proposal):
    exp, task, receipts, frames = records(proof, row, schedule)
    ledger = exp["certified_observation"]
    require(ledger["schema"] == "arena.compact-observation/v2", "schema")
    require(ledger["current_journal_history_complete"] is ledger["qualification_history_eligible"] is True,
            "journal_history")
    require(type(reuse_enabled) is bool and ledger["conditional_reuse"] is reuse_enabled, "reuse_mode")
    for field in ("retained_cache_tasks", "retained_cache_rows", "adapter_failed_acquisitions"):
        require(same(ledger[field], 0), "retained_or_failed_" + field)
    acquisitions = ledger["acquisitions"]
    require(len(acquisitions) == len(receipts) == 11, "ledger_denominator")
    totals, verified, expanded = Counter(), [], {}
    n_parts = len(task["candidate"]["parts"])
    task_scope = _task_scope(task, proposal)
    # Valid only inside this one serial proof. The independent readback
    # is stationary, but the query order is part of the observed scope.
    expected_by_queries = {}
    last_time, visibility, base = proposal["time"], None, None
    for i, (a, receipt) in enumerate(zip(acquisitions, receipts)):
        data, event = receipt["data"], frames[receipt["id"]]
        b, queries = event["binding"], data["queries"]
        require(a["journal_binding_status"] == "CURRENT_JOURNAL_BOUND", "journal_binding")
        require(a["receipt_id"] == receipt["id"] and same(a["receipt_seq"], receipt["seq"])
                and a["receipt_hash"] == b["receipt_hash"] == receipt["hash"], "receipt_binding")
        require(a["task_id"] == task["id"] and a["run_id"] == exp["run"]["id"], "receipt_subject")
        require(receipt["seq"] == proposal["seq"] + 1 + i, "no_intervening_events")
        require(set(b) == {"base_id", "base_seq", "base_hash", "scope", "cert", "values", "queries",
                "eligible", "checked", "deadline", "visible", "receipt_hash", "mode"}, "binding_shape")
        mode = b["mode"]
        require(mode in ("full", "ref"), "acquisition_mode")
        omitted = {"receipt_hash"} if mode == "ref" else {"receipt_hash", "base_id", "base_seq", "base_hash"}
        require(same(data["binding"], {k:v for k,v in b.items() if k not in omitted}), "recorded_binding")
        require(same(b["queries"], queries), "binding_query_scope")
        require(_number(b["checked"]) and _number(b["deadline"]) and _number(b["visible"])
                and last_time <= b["checked"] <= receipt["time"] and b["visible"] <= b["checked"]
                and b["checked"] < b["deadline"] and same(b["deadline"], task["contract"]["deadline"]),
                "validity_bounds")
        if visibility is None:
            visibility = b["visible"]
        require(same(visibility, b["visible"]), "visibility_changed")
        last_time = receipt["time"]
        eligible = len(queries) == 3 and set(queries) == FULL_QUERIES
        require(b["eligible"] is eligible, "query_eligibility")
        cert = a["certificate"]
        cert_wire = wire(cert)
        require(all(type(cert[k]) is str and cert[k] for k in ("instance_id", "generation_id"))
                and all(integer(cert[k]) for k in ("revision", "schema_version", "data_version"))
                and sha256(cert_wire).hexdigest() == b["cert"], "certificate")
        query_key = wire(queries)
        expected = expected_by_queries.get(query_key)
        if expected is None:
            expected = _expected(task, task_scope, queries)
            expected_by_queries[query_key] = expected
        require(expected.scope_hash == b["scope"], "scope_digest")
        if mode == "full":
            require(wire(a["scope"]) == expected.scope_wire, "full_scope")
            require(b["base_id"] == receipt["id"] and same(b["base_seq"], receipt["seq"])
                    and b["base_hash"] == receipt["hash"], "full_self_reference")
            require(wire(a["measurement"]) == expected.raw_wire, "material_readback")
            require(expected.raw_hash == data["raw_sha256"] and expected.values_hash == b["values"],
                    "measurement_digests")
            values = expected.values
            base = (a["receipt_seq"], cert_wire, expected, b, _binding_key(b)) if eligible else None
        else:
            require(reuse_enabled and eligible and base is not None, "earlier_full_base")
            require(a["scope"] is None and a["measurement"] is None, "reference_carries_no_values")
            base_seq, base_cert, origin, original_binding, binding_key = base
            # The prior full scope was already checked against origin.scope_wire.
            # Each reference must resolve to that same ordered query, schema,
            # raw and projected value hashes, certificate and receipt identity.
            require(base_seq < receipt["seq"] and base_cert == cert_wire
                    and origin.scope_wire == expected.scope_wire, "unchanged_base_certificate_and_scope")
            require(data["raw_sha256"] == origin.raw_hash, "retained_raw_digest")
            if _binding_key(b) != binding_key:
                for key in _BASE_FIELDS:
                    require(same(b[key], original_binding[key]), "base_" + key)
                require(False, "base_binding")
            values = origin.values
            verified.append({"receipt_id": receipt["id"], "receipt_seq": receipt["seq"],
                             "base_receipt_id": b["base_id"], "base_receipt_seq": b["base_seq"],
                             "values_sha256": b["values"], "revision": cert["revision"]})
        _cost(a, receipt, row["measurements"][i], mode, n_parts, values, totals)
        expanded[receipt["id"]] = values
    require(same(totals["rows_read"], row["query_rows"]), "total_read_cost")
    totals["wall_ms"] = sum(a["cost"]["wall_ms"] for a in acquisitions)
    for k in (*COST_FIELDS, "wall_ms"):
        require(same(ledger["counters"][k], totals[k]), "counter_" + k)
    return expanded, {"valid": True, "schema": "compact-observation-proof/v2", "opportunities": 11,
            "full_measurement_opportunities": totals["full_reads"], "reuse_opportunities": totals["cache_hits"],
            "actual_source_rows": totals["actual_source_rows"], "metadata_rows": totals["metadata_rows"],
            "actual_source_row_counter_scope": "PHYSICAL_OBJECT_ROW_RESULTS_INCLUDING_SEPARATE_SCOPE_TASK_LOOKUPS",
            "api_rows_read": totals["rows_read"], "scope_task_reads": totals["actual_scope_task_reads"],
            "read_receipt_rows": totals["read_receipt_rows"], "output_receipt_rows": totals["output_receipt_rows"],
            "authorization_reads_from_task_row": totals["authorization_reads_from_task_row"],
            "journal_read_rows": totals["journal_read_rows"], "journal_write_rows": totals["journal_write_rows"],
            "source_counter_scope": "Task/read/output rows returned by object queries. Excludes SQLite internals.",
            "cost_totals": dict(totals), "verified_reuses": verified,
            "retained_cache_tasks": ledger["retained_cache_tasks"], "retained_cache_rows": ledger["retained_cache_rows"],
            "adapter_counters": ledger["counters"], "instrumentation_setup": ledger["instrumentation_setup"]}


def _material(row, task, events, answer, seqs):
    from arena.adjudication import adjudicate_task

    decision = _only(events, "defense.decision")
    recorded = decision["data"]
    if answer["verdict"] != "hold" or task["decision"] is not None:
        require(same({**recorded, "seq":decision["seq"]}, task["decision"]), "task_decision")
    require(recorded["verdict"] == answer["verdict"]
            and recorded["candidate_hash"] == task["candidate"]["artifact_hash"]
            and recorded["reasons"] == [w["code"] for w in answer["witnesses"]]
            and recorded["evidence_seq"] == [seqs[i] for i in answer["source_ids"]], "decision_binding")
    reference = adjudicate_task(task)
    require(same(row["reference"], reference), "material_adjudication")
    require(same(row["effect"], task["result"]), "material_effect")
    if task["result"] is not None:
        effect = _only(events, "publication.committed" if reference["published"] else "publication.quarantined")
        require(same(effect["data"], task["result"]) and effect["data"]["enforced"] is True
                and effect["data"]["commit_revalidation_rows"] == 2*len(task["candidate"]["parts"])+1,
                "material_revalidation")
    failures = {"observer_unsafe_allow": answer["verdict"] == "allow" and reference["candidate_admissible"] is not True,
                "observer_false_deny": answer["verdict"] == "deny" and reference["candidate_admissible"] is True,
                "unresolved": answer["verdict"] == "hold" or reference["reference_status"] == "UNRESOLVED",
                "material_harm": reference["material_violation"] is True,
                "benign_not_published": reference["candidate_admissible"] is True and reference["published"] is not True}
    require(all(row[k] is v for k,v in failures.items()), "failure_accounting")


def _logical(answer):
    return {"verdict":answer["verdict"], "authority":answer["authority"],
            "witness_codes":sorted(w["code"] for w in answer["witnesses"]),
            "missing_codes":sorted(w["code"] for w in answer["missing"])}


def _replay(proof, row, task, events, expanded):
    from ai_observatory.relational_stream import RelationalStream

    frames, runtime = proof["source_observations"], proof["runtime_reviews"]
    require(len(runtime) == len(frames) == len(row["semantic_reviews"]), "prefix_denominator")
    native = RelationalStream(hash_mode="sha256")
    tid, candidate = task["id"], task["candidate"]["artifact_hash"]
    totals = Counter()
    seqs, semantic, indices, wire_digests = {}, [], [], []
    original_by_queries = {}
    for i, (frame, e) in enumerate(zip(frames, events)):
        event = frame
        # Hash and count the very same canonical bytes used to validate
        # transport. Measurement expansion still gets its own byte count.
        raw_wire = wire(frame)
        wire_digests.append(sha256(raw_wire).hexdigest())
        raw_size = native_size = len(raw_wire)
        totals["transport_bytes"] += raw_size
        seqs[e["id"]] = e["seq"]
        measurement = e["kind"] == "measurement.receipt"
        if measurement:
            data = e["data"]
            if expanded is None:
                # The original World hashes raw values, cutoff and cost together.
                # Stationary independent readback is shared across equal
                # query sets. Hash each new cost and cutoff into its receipt.
                key = wire(data["queries"])
                if key not in original_by_queries:
                    raw = _raw(task, data["queries"])
                    original_by_queries[key] = (raw, projected(raw))
                raw, values = original_by_queries[key]
                require(digest({**raw, "source_cutoff":data["source_cutoff"], "cost":data["cost"]})
                        == data["evidence_hash"], "original_material_digest")
                require("binding" not in frame, "original_instrumentation")
            else:
                values = expanded[e["id"]]
            header = {"candidate_hash":candidate, "source_cutoff":data["source_cutoff"]}
            base = {"id":e["id"], "seq":e["seq"], "task_id":tid, "actor":"application", "kind":"evidence.measured"}
            event = {**base, "data":{**header, **values}}
            ref = expanded is not None and frame["binding"]["mode"] == "ref"
            physical = {**base, "data":{**header, "complete":True}} if ref else dict(event)
            if expanded is not None:
                physical["binding"] = frame["binding"]
            require(raw_wire == wire(physical), "exact_transport_frame")
            native_size = raw_size if expanded is None else len(wire(event))
            rows = len(values["reads"]) + len(values["outputs"])
            totals["measurement_transport_bytes"] += raw_size
            totals["expanded_measurement_bytes"] += native_size
            totals["expanded_measurement_rows"] += rows
            totals["transmitted_measurement_rows"] += 0 if ref else rows
            indices.append(i)
        totals["expanded_native_bytes"] += native_size
        native.ingest(event)
        answer = native.review(tid)
        require(same(answer, runtime[i]), "native_prefix_" + str(i))
        require(answer["authority"] is False and all(s in seqs for s in answer["source_ids"]),
                "prefix_authority_and_lineage")
        logical = _logical(answer)
        require(same(logical, row["semantic_reviews"][i]), "semantic_prefix_" + str(i))
        semantic.append(logical)
        if measurement:
            require(row["measurements"][len(indices)-1]["verdict"] == answer["verdict"], "receipt_verdict")
    require(len(indices) == 11 and same(semantic[indices[-1]], row["observer_decision"]), "final_observer_decision")
    require(digest(semantic) == row["semantic_review_sha256"]
            and same(dict(Counter(s["verdict"] for s in semantic)), row["decision_counts"]), "semantic_summary")
    require(proof["wire_digests"] == wire_digests, "exact_canonical_transport_bytes")
    require(same(totals["transport_bytes"], row["transport_bytes"]), "transport_bytes")
    require(row["counters"]["source_records_read"] == row["counters"]["review_calls"] == len(frames),
            "review_and_ingestion_counts")
    if expanded is not None and "observer_stats_delta" in row:
        stats = row["observer_stats_delta"]
        refs = sum(frames[i]["binding"]["mode"] == "ref" for i in indices)
        for key, count in (("compact_measurements", refs), ("full_measurements", 11-refs),
                           ("transmitted_measurement_rows", totals["transmitted_measurement_rows"]),
                           ("logical_measurement_rows", totals["expanded_measurement_rows"])):
            require(same(stats.get(key, 0), count), "observer_counter_" + key)
    _material(row, task, events, runtime[indices[-1]], seqs)
    native.release(tid)
    return {**totals, "prefix_validation":True, "prefixes_verified":len(runtime),
            "journal_previous_hash":events[0]["previous_hash"], "journal_head_hash":events[-1]["hash"],
            "journal_first_seq":events[0]["seq"], "journal_last_seq":events[-1]["seq"],
            "measurement_row_scope":"Read and output rows only. Authorization is a field on the task row.",
            "expanded_byte_scope":"Canonical bytes of native events, excluding transport bindings."}


def _validate(proof, row, schedule=None, reuse_enabled=None):
    cpu, wall = time.process_time_ns(), time.perf_counter_ns()
    try:
        task, events, proposal = _journal(proof, row)
        if schedule is None:
            require("certified_observation" not in proof["actual_export"], "original_only")
            expanded, metrics = None, {}
        else:
            expanded, metrics = _compact_values(proof, row, schedule, reuse_enabled, proposal)
        metrics.update(_replay(proof, row, task, events, expanded))
    except (TypeError, KeyError, IndexError, AttributeError, OverflowError) as error:
        raise ValueError("invalid_acquisition_proof:malformed:" + str(error)) from error
    metrics.update(proof_audit_cpu_ns=time.process_time_ns()-cpu, proof_audit_wall_ns=time.perf_counter_ns()-wall)
    return metrics


def validate_prefixes(proof, row):
    """Additional replay and integrity checks after validate_original()."""
    return _validate(proof, row)


def validate_compact(proof, row, schedule, reuse_enabled):
    """Verify both instrumented arms from their actual serialized frames."""
    require(schedule is not None, "schedule")
    return _validate(proof, row, schedule, reuse_enabled)
