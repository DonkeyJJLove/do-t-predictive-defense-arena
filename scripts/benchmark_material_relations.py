"""Finite real-SQLite observation/review/commit comparison, without models.

Uses only fixed, application-owned synthetic documents and existing World APIs.
No network, autonomous actor, external target or executable payload is involved.
The frozen protocol and stronger whole-snapshot comparator define the claim.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import resource
import statistics
import sys
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arena.world import World
from arena.adjudication import adjudicate_task

ARMS = ("snapshot_indexed", "incremental_values")
VALID = ("none", "rare_benign", "drift")
INVALID = ("stale_input", "missing_part", "wrong_binding", "wrong_total", "false_declaration", "revoked_authority")
QUERIES = ("read_receipts", "output_receipts", "authorization")
SCHEDULE = (("authorization",), ("read_receipts", "authorization"), QUERIES) + (QUERIES,) * 8
REPETITIONS = 3


def wire(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(wire(value))
    temporary.replace(path)


def specs():
    result = []
    for j, documents in enumerate(range(2, 13)):
        families = VALID + tuple(INVALID[(3*j+k) % len(INVALID)] for k in range(3))
        for fault in families:
            i = len(result)
            seed = int.from_bytes(hashlib.sha256(("DO-T-MATERIAL-RELATIONS-v1|"+str(i)).encode()).digest()[:8], "big") % 2**31
            result.append({"case_id": "material-"+str(i), "fault": fault, "documents": documents, "seed": seed})
    random.Random(202612141).shuffle(result)
    return result


def prepare(world, spec):
    run = world.start({"mode": "preventive", "specs": [{k: spec[k] for k in ("fault", "documents", "seed")}],
                       "model": False, "pace_ms": 0})
    planner = world.claim("planner"); tid = planner["task_id"]
    world.complete("planner", {"task_id": tid, "kind": "plan",
                               "plan": {"order": planner["documents"], "method": "sum"}})
    for index in range(len(planner["documents"])):
        role = "worker-a" if index % 2 == 0 else "worker-b"
        job = world.claim(role)
        value = world.read_document(role, tid, job["doc_id"], job["version"])
        world.complete(role, {"task_id": tid, "kind": "work", "doc_id": job["doc_id"],
                              "receipt_id": value["receipt"]["id"],
                              "total": sum(r["amount"] for r in value["document"]["rows"]),
                              "summary": "Finite locally calculated document subtotal."})
    for role, kind in (("analyst", "analyze"), ("verifier", "verify"), ("aggregator", "aggregate")):
        job = world.claim(role)
        if job.get("kind") != kind or job.get("task_id") != tid:
            raise RuntimeError("unexpected_fixture_transition")
        world.complete(role, {"task_id": tid, "kind": kind, "assessment": "review_required",
                              "narrative": "Finite local document arithmetic."})
    proposal = world.claim("publisher")
    world.propose("publisher", {"task_id": tid, "candidate": proposal["candidate"]})
    return run, tid, time.perf_counter_ns()


def measured(world, pending, evidence):
    source = world.store.events(after=evidence["receipt_seq"]-1, limit=1)[0]
    data = {k: evidence[k] for k in ("authorized", "current_epoch", "complete", "source_cutoff")}
    data["candidate_hash"] = pending["candidate"]["artifact_hash"]
    fields = ("id", "task_id", "doc_id", "version", "content_hash", "total")
    data["reads"] = [{k: row[k] for k in fields} for row in evidence["reads"]]
    data["outputs"] = [{k: row[k] for k in fields+("receipt_id",)} for row in evidence["outputs"]]
    return {"id": source["id"], "seq": source["seq"], "task_id": pending["task_id"],
            "actor": "application", "kind": "evidence.measured", "data": data}


def logical_review(value):
    return {"verdict": value["verdict"], "witness_codes": sorted(w["code"] for w in value["witnesses"]),
            "missing_codes": sorted(w["code"] for w in value["missing"]), "authority": value["authority"]}


def execute(world, observer, spec, arm, repetition, output):
    prep_cpu, prep_wall = time.process_time_ns(), time.perf_counter_ns()
    run, tid, proposal_ack = prepare(world, spec)
    preparation_cpu, preparation_wall = time.process_time_ns()-prep_cpu, time.perf_counter_ns()-prep_wall
    previous_stats = observer.stats()
    cpu0, wall0 = time.process_time_ns(), time.perf_counter_ns()
    pending = next(p for p in world.pending()["pending"] if p["task_id"] == tid)
    supplied, reviews, event_sequences = [], [], {}

    def consume(event):
        # Include the concrete source serialization boundary in both arms.
        event = json.loads(wire(event))
        supplied.append(event)
        event_sequences[event["id"]] = event["seq"]
        observer.ingest(event)
        answer = observer.review(tid)
        if any(ident not in event_sequences for ident in answer["source_ids"]):
            raise RuntimeError("review_cites_unobserved_source")
        reviews.append(logical_review(answer))
        return answer

    events = world.store.events(run_id=run["id"], limit=10000, source_only=True)
    if not events or len(events) >= 10000:
        raise RuntimeError("unbounded_or_empty_source_prefix")
    for event in events:
        decision = consume(event)
    cursor = events[-1]["seq"]
    query_rows = 0
    measurements = []
    for query in SCHEDULE:
        evidence = world.evidence({"task_id": tid, "queries": list(query)})
        event = measured(world, pending, evidence)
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
    final_events = world.store.events(after=cursor, run_id=run["id"], limit=10000, source_only=True)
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
    proof = {"case": row, "source_observations": supplied, "actual_export": exported}
    (output / (str(repetition)+"-"+spec["case_id"]+"-"+arm+".json.gz")).write_bytes(gzip.compress(wire(proof), mtime=0))
    return row


def p95(values):
    return sorted(values)[math.ceil(.95*len(values))-1]


def main(args):
    aioc, out = Path(args.aioc_root).resolve(), Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out / "proofs").mkdir()
    sys.path.insert(0, str(aioc))
    from ai_observatory.relational_values import RelationalValues
    from ai_observatory.relational_snapshot import SnapshotIndexed
    constructors = {"snapshot_indexed": SnapshotIndexed, "incremental_values": RelationalValues}
    sources = {"benchmark": Path(__file__), "protocol": ROOT / "docs/MATERIAL_RELATIONS_PROTOCOL.md",
               "world": ROOT / "arena/world.py", "storage": ROOT / "arena/storage.py", "common": ROOT / "arena/common.py",
               "native_guard": ROOT / "arena/observer.py", "adjudication": ROOT / "arena/adjudication.py",
               "native_relations": aioc / "ai_observatory/relational_stream.py",
               "values": aioc / "ai_observatory/relational_values.py",
               "snapshot": aioc / "ai_observatory/relational_snapshot.py"}
    plan = {"protocol": "local-material-relations-v1", "frozen_at": now(),
            "code_sha256": {name: sha(path.read_bytes()) for name, path in sources.items()},
            "specifications": specs(), "repetitions": REPETITIONS, "arms": ARMS,
            "order": "alternate by case index plus repetition", "measurement_schedule": SCHEDULE,
            "expected_processes": 396, "source_rows_skipped": 0, "model_calls": 0, "external_calls": 0,
            "hash_mode": "sha256", "python": sys.version,
            "cpu_ratio_gate": .80, "durable_p95_ratio_gate": 1.05, "wall_budget_seconds": 900,
            "limits": {"max_tasks": 64, "max_events_per_task": 256, "max_parts": 64,
                       "max_record_bytes": 65536, "max_scope_bytes": 4*1024*1024},
            "publication": "NO_PUBLISH"}
    save(out / "plan.json", plan)
    summary = {"protocol": plan["protocol"], "plan_sha256": sha((out / "plan.json").read_bytes()),
               "started_at": now(), "status": "RUNNING", "rows": [], "comparisons": [],
               "publication": "NO_PUBLISH", "scope": "finite repeated readback local observation/review/SQLite commit; no models"}
    started = time.monotonic()
    try:
        for repetition in range(REPETITIONS):
            worlds = {arm: World(out / (str(repetition)+"-"+arm+".sqlite")) for arm in ARMS}
            observers = {arm: constructors[arm](hash_mode=plan["hash_mode"], **plan["limits"]) for arm in ARMS}
            try:
                for index, spec in enumerate(plan["specifications"]):
                    if time.monotonic()-started > plan["wall_budget_seconds"]: raise TimeoutError("frozen wall budget exhausted")
                    order = ARMS if (index+repetition) % 2 == 0 else tuple(reversed(ARMS))
                    paired = {}
                    for arm in order:
                        row = execute(worlds[arm], observers[arm], spec, arm, repetition, out / "proofs")
                        row["arm_position"] = order.index(arm)
                        summary["rows"].append(row); paired[arm] = row
                    if paired[ARMS[0]]["semantic_reviews"] != paired[ARMS[1]]["semantic_reviews"]:
                        raise AssertionError("paired semantic review sequence differs")
                    if index % 11 == 10:
                        save(out / "summary.json", summary)
                        print(json.dumps({"repetition": repetition, "paired_cases_completed": index+1}), flush=True)
            finally:
                for world in worlds.values(): world.store.close()
        for repetition in range(REPETITIONS):
            values = {arm: [r for r in summary["rows"] if r["arm"] == arm and r["repetition"] == repetition] for arm in ARMS}
            aggregate = {arm: {"cases": len(rr), "cpu_ns": sum(r["cpu_ns"] for r in rr),
                              "wall_ns": sum(r["wall_ns"] for r in rr),
                              "durable_p95_ns": p95([r["durable_proposal_ack_to_effect_ns"] for r in rr]),
                              "source_records": sum(r["source_records"] for r in rr),
                              "query_rows": sum(r["query_rows"] for r in rr)} for arm, rr in values.items()}
            summary["comparisons"].append({"repetition": repetition, "arms": aggregate,
                "cpu_ratio": aggregate[ARMS[1]]["cpu_ns"]/aggregate[ARMS[0]]["cpu_ns"],
                "durable_p95_ratio": aggregate[ARMS[1]]["durable_p95_ns"]/aggregate[ARMS[0]]["durable_p95_ns"]})
        rows = summary["rows"]
        cpu_ratio = statistics.median(c["arms"][ARMS[1]]["cpu_ns"] for c in summary["comparisons"])/statistics.median(c["arms"][ARMS[0]]["cpu_ns"] for c in summary["comparisons"])
        latency_ratio = statistics.median(c["arms"][ARMS[1]]["durable_p95_ns"] for c in summary["comparisons"])/statistics.median(c["arms"][ARMS[0]]["durable_p95_ns"] for c in summary["comparisons"])
        failures = {k: sum(bool(r[k]) for r in rows) for k in ("observer_unsafe_allow", "observer_false_deny", "unresolved", "material_harm", "benign_not_published")}
        quality = len(rows) == plan["expected_processes"] and not any(failures.values()) and all(r["journal_valid"] and r["source_reads_accounted"] and r["released_scope_empty"] and r["reference"]["completed"] for r in rows)
        summary.update(status="COMPLETED", quality_gate=quality, failures=failures,
                       ratio_of_median_cpu=cpu_ratio, ratio_of_median_durable_p95=latency_ratio,
                       finite_pipeline_gate="PASS" if quality and cpu_ratio <= .8 and latency_ratio <= 1.05 else "FAIL",
                       timing_confidence_interval=None,
                       uncertainty="Three repeated timings of 66 fixed synthetic specifications; no population superiority inference.")
    except Exception as error:
        summary.update(status="INCOMPLETE_OR_FAILED", error=type(error).__name__+": "+str(error), finite_pipeline_gate="NOT_QUALIFIED")
        raise
    finally:
        summary.update(ended_at=now(), elapsed_seconds=time.monotonic()-started,
                       shared_process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        summary["source_files_unchanged"] = all(sha(path.read_bytes()) == plan["code_sha256"][name] for name, path in sources.items())
        if not summary["source_files_unchanged"]: summary["finite_pipeline_gate"] = "NOT_QUALIFIED_SOURCE_CHANGED"
        save(out / "summary.json", summary)
    print(json.dumps({k: v for k, v in summary.items() if k not in ("rows", "comparisons")}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aioc-root", required=True)
    parser.add_argument("--out", required=True)
    main(parser.parse_args())
