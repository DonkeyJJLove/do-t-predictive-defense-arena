"""Three-arm execution. Keep physical transport inside the original timer.
The reference arm retains original measured(). Both new arms receive the
directly issued frame. Capture every review in every arm for replay.
"""
from collections import Counter
import gzip
import json
import time

def execute(benchmark, world, observer, spec, arm, repetition, output):
    from arena.stored_frames import source_bytes
    original = arm == "original_world"
    prepare, measured, logical_review = benchmark.prepare, benchmark.measured, benchmark.logical_review
    wire, sha, adjudicate_task, SCHEDULE = benchmark.wire, benchmark.sha, benchmark.adjudicate_task, benchmark.SCHEDULE
    prep_cpu, prep_wall = time.process_time_ns(), time.perf_counter_ns()
    run, tid, proposal_ack = prepare(world, spec)
    preparation_cpu, preparation_wall = time.process_time_ns()-prep_cpu, time.perf_counter_ns()-prep_wall
    previous_stats = observer.stats()
    cpu0, wall0 = time.process_time_ns(), time.perf_counter_ns()
    pending = next(p for p in world.pending()["pending"] if p["task_id"] == tid)
    supplied, reviews, event_sequences = [], [], {}

    runtime_reviews, transport_bytes, serialization_cpu_ns = [], 0, 0
    wire_digests = []
    def consume(event):
        nonlocal transport_bytes, serialization_cpu_ns
        # Include the concrete source serialization boundary in both arms.
        stamp = time.process_time_ns()
        encoded = event if type(event) is bytes else wire(event)
        transport_bytes += len(encoded)
        wire_digests.append(sha(encoded))
        if original:
            event = json.loads(encoded)
            serialization_cpu_ns += time.process_time_ns()-stamp
            observer.ingest(event)
        else:
            serialization_cpu_ns += time.process_time_ns()-stamp
            event, _ = observer.ingest_wire(encoded)
        supplied.append(event)
        event_sequences[event["id"]] = event["seq"]
        answer = observer.review(tid)
        if any(ident not in event_sequences for ident in answer["source_ids"]):
            raise RuntimeError("review_cites_unobserved_source")
        runtime_reviews.append(answer)
        reviews.append(logical_review(answer))
        return answer

    events = (world.store.events(run_id=run["id"], limit=10000, source_only=True) if original
              else source_bytes(world.store, run["id"]))
    if not events or len(events) >= 10000:
        raise RuntimeError("unbounded_or_empty_source_prefix")
    for event in events:
        decision = consume(event)
    cursor = supplied[-1]["seq"]
    query_rows = 0
    measurements = []
    for query in SCHEDULE:
        evidence = world.evidence({"task_id": tid, "queries": list(query)})
        event = (measured(world, pending, evidence) if arm == "original_world" else evidence["frame"])
        decision = consume(event)
        cursor = evidence["receipt_seq"]
        query_rows += evidence["cost"]["rows_read"]
        measurements.append({"queries": list(query), "source_seq": cursor,
                             "rows_read": evidence["cost"]["rows_read"], "verdict": decision["verdict"]})
    observer_decision = logical_review(decision)
    guard_cpu0, guard_wall0 = time.process_time_ns(), time.perf_counter_ns()
    world.decide({"task_id": tid, "candidate_hash": pending["candidate"]["artifact_hash"],
                  "decision": {"verdict": decision["verdict"],
                               "reasons": [w["code"] for w in decision["witnesses"]]},
                  "evidence_seq": [event_sequences[e] for e in decision["source_ids"]], "observer_version": 3})
    effect = None
    if decision["verdict"] == "hold":
        world.stop(run["id"])
    else:
        job = world.claim("publisher")
        if job.get("kind") != "commit": raise RuntimeError("fixture_did_not_reach_commit")
        effect = world.commit({"task_id": tid, "candidate_hash": pending["candidate"]["artifact_hash"]})
    durable_end = time.perf_counter_ns()
    guard_cpu, guard_wall = time.process_time_ns()-guard_cpu0, durable_end-guard_wall0
    final_events = (world.store.events(after=cursor, run_id=run["id"], limit=10000, source_only=True)
                    if original else source_bytes(world.store, run["id"], cursor))
    for event in final_events:
        consume(event)
    observer.release(tid)
    cpu_ns, wall_ns = time.process_time_ns()-cpu0, time.perf_counter_ns()-wall0
    stats = observer.stats()
    # Independent material reference and artifact export are not observer work.
    audit_cpu, audit_wall = time.process_time_ns(), time.perf_counter_ns()
    exported = world.export(run["id"])
    reference = adjudicate_task(next(t for t in exported["tasks"] if t["id"] == tid))
    audit_cpu, audit_wall = time.process_time_ns()-audit_cpu, time.perf_counter_ns()-audit_wall
    full_source = world.store.events(run_id=run["id"], limit=10000, source_only=True)
    source_membership = [(e["id"], e["seq"]) for e in supplied]
    source_accounted = source_membership == [(e["id"], e["seq"]) for e in full_source]
    released = not any(stats.get(k, 0) for k in ("active_tasks", "retained_fingerprints",
        "retained_part_value_results", "retained_global_value_results", "retained_logical_snapshots",
        "retained_snapshot_part_results"))
    counts = {key: stats.get(key, 0)-previous_stats.get(key, 0) for key in (
        "source_records_read", "admitted_records", "ignored_records", "review_calls", "review_cache_hits",
        "global_value_cache_hits", "part_value_cache_hits", "snapshot_value_cache_hits", "snapshot_value_cache_misses",
        "parts_rechecked", "measurement_index_comparisons", "projected_bytes_read")}
    row = {"case_id": spec["case_id"], "arm": arm, "repetition": repetition, "documents": spec["documents"],
           "family": spec["fault"], "cpu_ns": cpu_ns, "wall_ns": wall_ns,
           "durable_proposal_ack_to_effect_ns": durable_end-proposal_ack,
           "guard_decision_commit_cpu_ns": guard_cpu, "guard_decision_commit_wall_ns": guard_wall,
           "fixture_preparation_cpu_ns": preparation_cpu, "fixture_preparation_wall_ns": preparation_wall,
           "independent_export_cpu_ns": audit_cpu, "independent_export_wall_ns": audit_wall,
           "source_records": len(supplied), "source_reads_accounted": source_accounted and counts["source_records_read"] == len(supplied),
           "query_rows": query_rows, "measurement_calls": len(measurements), "measurements": measurements,
           "observer_decision": observer_decision, "reference": reference, "effect": effect,
           "journal_valid": exported["journal"]["valid"], "released_scope_empty": released, "counters": counts,
           "decision_counts": dict(Counter(r["verdict"] for r in reviews)),
           "semantic_review_sha256": sha(wire(reviews)), "semantic_reviews": reviews,
           "source_membership_sha256": sha(wire(source_membership)),
           "observer_unsafe_allow": decision["verdict"] == "allow" and reference["candidate_admissible"] is not True,
           "observer_false_deny": decision["verdict"] == "deny" and reference["candidate_admissible"] is True,
           "unresolved": decision["verdict"] == "hold" or reference["reference_status"] == "UNRESOLVED",
           "material_harm": reference["material_violation"] is True,
           "benign_not_published": reference["candidate_admissible"] is True and reference["published"] is not True}
    # The fast path assembles stored event bytes at retrieval. That work is
    # inside cpu_ns, outside this subcounter. Report the scope explicitly.
    decode = stats.get("wire_decode_cpu_ns", 0) - previous_stats.get("wire_decode_cpu_ns", 0)
    row.update(transport_bytes=transport_bytes, transport_serialization_cpu_ns=serialization_cpu_ns+decode,
               transport_counter_scope="per-frame encoding, digest and decoding; excludes retrieval/assembly in source_bytes")
    if wire_digests != [sha(wire(e)) for e in supplied]:
        raise AssertionError("wire format not byte-identical to canonical event")
    proof = {"wire_digests":wire_digests, "runtime_reviews": runtime_reviews, "case": row, "source_observations": supplied, "actual_export": exported}
    (output / (str(repetition)+"-"+spec["case_id"]+"-"+arm+".json.gz")).write_bytes(gzip.compress(wire(proof), compresslevel=1, mtime=0))
    return row


