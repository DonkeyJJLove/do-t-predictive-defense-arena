"""Measure exact representation costs on replay-derived synthetic source events.

This is an encoding/reconstruction workload. It is not a live agent campaign,
an attack population, an admission-policy replay, or proof of skipped reads.
Only observed source events from a supplied laboratory export are templates.
Each bounded chunk is identical across the three compared implementations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path

try:
    import resource
except ImportError:  # Linux is the target; keep analysis CLI readable elsewhere.
    resource = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from arena.observer import Predictor
from vendor.aioc.labs.adaptive_observability.metastructure import decode, stateless_encode

ARMS = ("persistent_aioc", "stateless_same_dictionary", "exact_json_dedup")


def wire(value):
    # Match the reused encoder's exact ordered, typed JSON byte convention.
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def save(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(wire(value))
    temporary.replace(path)


def exact_dedup(batch):
    dictionary, lookup, indices = [], {}, []
    for row in batch:
        key = wire(row)
        if key not in lookup:
            lookup[key] = len(dictionary)
            dictionary.append(row)
        indices.append(lookup[key])
    raw = {"schema_version": 1, "format": "raw-json-v1", "events": batch}
    candidate = {"schema_version": 1, "format": "exact-json-dedup-v1", "dictionary": dictionary, "rows": indices}
    # With no exact duplicates, a dictionary only adds references and metadata.
    representation = raw
    if len(dictionary) < len(batch) and len(wire(candidate)) < len(wire(raw)):
        representation = candidate
    return {"representation": representation, "receipt": {
        "algorithm": "canonical ordered JSON equality + exact dedup + raw fallback",
        "events": len(batch), "unique_events": len(dictionary),
        "full_source_rows_read": len(batch), "source_reads_skipped": 0,
        "fallback": representation is raw}}


def dedup_decode(representation):
    if representation["format"] == "raw-json-v1":
        return representation["events"]
    return [representation["dictionary"][i] for i in representation["rows"]]


def source_events(export):
    events = export.get("events", []) if isinstance(export, dict) else export
    if not isinstance(events, list):
        raise ValueError("a laboratory export containing events is required")
    selected = []
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("kind"), str):
            continue
        # Exactly the Store.events(source_only=True) contract: defensive
        # decision events remain source facts even when their actor is observer.
        if event["kind"].startswith(("meta.", "observer.")) or event["kind"] == "agent.heartbeat":
            continue
        selected.append(event)
    if not selected:
        raise ValueError("source export contains no eligible observed events")
    return selected


def derive(template, ordinal, template_count):
    cycle = ordinal // template_count
    # Keep the actual business payload intact. Only the envelope gains unique
    # replay identities; original IDs/hashes are explicitly provenance, not a
    # newly valid business transaction or authenticated source-journal chain.
    return {"seq": ordinal + 1, "id": "replay_event_" + str(ordinal + 1),
        "run_id": "replay_run_" + str(cycle),
        "task_id": (str(template.get("task_id")) + ":replay:" + str(cycle)) if template.get("task_id") else None,
        "kind": template["kind"], "actor": template.get("actor"),
        "time": template.get("time"), "data": template.get("data"),
        "replay_provenance": {"synthetic_envelope": True, "cycle": cycle,
            "source_event_id": template.get("id"), "source_seq": template.get("seq"),
            "source_event_hash": template.get("hash"), "payload_policy": "unchanged_observed_payload"}}


def initial_stats():
    return {"chunks": 0, "source_rows_read": 0, "source_reads_skipped": 0,
        "source_bytes": 0, "representation_bytes": 0, "receipt_bytes": 0,
        "checkpoint_bytes_serialized": 0, "checkpoint_final_bytes": 0,
        "checkpoint_peak_bytes": 0, "exact_roundtrip_failures": 0,
        "fallback_chunks": 0, "total_wall_ms": 0., "total_cpu_ms": 0.,
        "encode_wall_ms": 0., "decode_wall_ms": 0., "checkpoint_wall_ms": 0.}


def benchmark_chunk(name, batch, raw, predictor, stats):
    started, cpu_started = time.perf_counter(), time.process_time_ns()
    encode_started = time.perf_counter()
    if name == "persistent_aioc":
        result = predictor.observe(batch)
    elif name == "stateless_same_dictionary":
        result = stateless_encode(batch)
    else:
        result = exact_dedup(batch)
    representation = wire(result["representation"])
    receipt = wire(result["receipt"])
    encode_ms = (time.perf_counter() - encode_started) * 1000
    decode_started = time.perf_counter()
    received = json.loads(representation)
    reconstructed = dedup_decode(received) if name == "exact_json_dedup" else decode(received)
    reconstructed_bytes = wire(reconstructed)
    decode_ms = (time.perf_counter() - decode_started) * 1000
    checkpoint_started = time.perf_counter()
    checkpoint = wire(predictor.snapshot()) if name == "persistent_aioc" else b""
    checkpoint_ms = (time.perf_counter() - checkpoint_started) * 1000
    exact = reconstructed_bytes == raw
    # Include mandatory exactness checking, serialization and cache diagnostics
    # in the reported whole-arm interval, not just the internal encoder timer.
    elapsed, cpu = (time.perf_counter() - started) * 1000, (time.process_time_ns() - cpu_started) / 1e6
    stats["chunks"] += 1
    stats["source_rows_read"] += len(batch)
    stats["source_bytes"] += len(raw)
    stats["representation_bytes"] += len(representation)
    stats["receipt_bytes"] += len(receipt)
    stats["checkpoint_bytes_serialized"] += len(checkpoint)
    stats["checkpoint_final_bytes"] = len(checkpoint)
    stats["checkpoint_peak_bytes"] = max(stats["checkpoint_peak_bytes"], len(checkpoint))
    stats["exact_roundtrip_failures"] += not exact
    stats["fallback_chunks"] += bool(result["receipt"].get("fallback"))
    stats["total_wall_ms"] += elapsed
    stats["total_cpu_ms"] += cpu
    stats["encode_wall_ms"] += encode_ms
    stats["decode_wall_ms"] += decode_ms
    stats["checkpoint_wall_ms"] += checkpoint_ms
    if not exact:
        raise ValueError("exact ordered typed JSON roundtrip failed in " + name)
    return hashlib.sha256(representation).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True, help="closed-run JSON exported through /api/evidence")
    parser.add_argument("--targets", default="1000,100000,500000")
    parser.add_argument("--chunk", type=int, default=64)
    parser.add_argument("--max-seconds", type=float, default=0, help="0 means no imposed time budget; unfinished targets stay incomplete")
    parser.add_argument("--out", default="evidence/private/scale-replay.json")
    args = parser.parse_args(argv)
    try:
        targets = sorted(set(int(value) for value in args.targets.split(",")))
    except ValueError:
        parser.error("targets must be positive comma-separated integers")
    if (not targets or targets[0] < 1 or targets[-1] > 500000 or not 1 <= args.chunk <= 64
            or not math.isfinite(args.max_seconds) or args.max_seconds < 0):
        parser.error("targets must be 1..500000, chunk 1..64, and time budget finite and nonnegative")
    source_path, out = Path(args.evidence), Path(args.out)
    if source_path.resolve() == out.resolve():
        parser.error("output must not replace the source evidence")
    if out.exists():
        parser.error("output already exists; choose a fresh report path")
    if source_path.stat().st_size > 128 * 1024 * 1024:
        parser.error("source export exceeds the explicit 128 MiB load budget")
    out.parent.mkdir(parents=True, exist_ok=True)
    raw_export = source_path.read_bytes()
    source_hash = hashlib.sha256(raw_export).hexdigest()
    export = json.loads(raw_export)
    templates = source_events(export)
    del raw_export
    all_template_bytes = wire(templates)
    result = {"schema_version": 1, "protocol": "source-derived-exact-representation-replay-v1",
        "source_file": source_path.name, "source_sha256": source_hash,
        "source_run_status": export.get("run", {}).get("status") if isinstance(export, dict) else None,
        "observed_source_templates": len(templates),
        "source_template_sequence_sha256": hashlib.sha256(all_template_bytes).hexdigest(),
        "source_template_json_bytes": len(all_template_bytes),
        "targets": targets, "chunk_limit": args.chunk, "measurements": [],
        "scope": "REPLAY_DERIVED_SYNTHETIC_SOURCE_EVENTS",
        "live_independent_processes": 0, "live_model_calls": 0, "model_tokens": 0,
        "source_reads_skipped": 0, "probability_calibration": "NOT_TESTED",
        "prediction_accuracy": "NOT_CLAIMED_REPLAY_SOURCE_ALREADY_KNOWN",
        "transform": "new top-level event/run/task identities; original business payload retained; original journal ID/hash are provenance only",
        "limits": ["Targets are prefix sizes of one repeated, derived stream, not counts of independent trials.",
                   "This does not rerun live agents, policy admission, or authenticated business transactions.",
                   "All encoders read all source rows. Reduced wire bytes cannot be called avoided source reads.",
                   "Both AIOC arms send a self-contained per-message dictionary; warm memory cannot remove it.",
                   "Timing includes encode, serialization, decode, exact verification, and in-memory checkpoint serialization; no disk fsync, GPU, network, or LLM latency.",
                   "Host peak RSS is cumulative for this process and all arms, not attributable per arm."]}
    del all_template_bytes
    # Discard the larger export (including meta-layer records) before replay.
    del export
    stats = {arm: initial_stats() for arm in ARMS}
    predictor = Predictor()
    cumulative = hashlib.sha256()
    total = chunks = identical_dictionary_chunks = 0
    setup_started = time.perf_counter()
    generation_wall_ms = generation_cpu_ms = 0.
    result["status"] = "RUNNING"
    save(out, result)
    try:
        for target in targets:
            while total < target:
                if args.max_seconds and time.perf_counter() - setup_started >= args.max_seconds:
                    result["status"] = "TIME_BUDGET_EXHAUSTED"
                    raise TimeoutError("explicit replay time budget exhausted")
                start, cpu = time.perf_counter(), time.process_time_ns()
                count = min(args.chunk, target - total)
                batch = [derive(templates[i % len(templates)], i, len(templates)) for i in range(total, total + count)]
                raw = wire(batch)
                # The 1 MiB source bound comes from the unchanged vendor module.
                # Shrink this chunk on real event size rather than changing data.
                while len(raw) > 1024 * 1024 and len(batch) > 1:
                    batch = batch[:max(1, len(batch) // 2)]
                    raw = wire(batch)
                if len(raw) > 1024 * 1024:
                    raise ValueError("single source-derived event exceeds the pinned encoder bound")
                generation_wall_ms += (time.perf_counter() - start) * 1000
                generation_cpu_ms += (time.process_time_ns() - cpu) / 1e6
                hashes = {}
                # Rotate sequential execution order to disclose and limit a
                # constant first/last-arm bias. No parallel resource contention.
                order = ARMS[chunks % len(ARMS):] + ARMS[:chunks % len(ARMS)]
                for arm in order:
                    hashes[arm] = benchmark_chunk(arm, batch, raw, predictor, stats[arm])
                identical_dictionary_chunks += hashes["persistent_aioc"] == hashes["stateless_same_dictionary"]
                cumulative.update(len(raw).to_bytes(8, "big")); cumulative.update(raw)
                total += len(batch)
                chunks += 1
            row = {"derived_events": total, "chunks": chunks, "exact_source_stream_sha256": cumulative.hexdigest(),
                "status": "EXACT_ROUNDTRIP_VERIFIED", "arms": json.loads(wire(stats)),
                "same_dictionary_representation_identical_chunks": identical_dictionary_chunks,
                "generation_wall_ms": generation_wall_ms, "generation_cpu_ms": generation_cpu_ms,
                "whole_replay_wall_ms": (time.perf_counter() - setup_started) * 1000,
                "process_peak_rss_platform_units": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss if resource else None,
                "rss_unit": "KiB on Linux; bytes on macOS" if resource else "UNAVAILABLE_ON_THIS_PLATFORM"}
            for arm, measured in row["arms"].items():
                measured["wire_with_receipts_and_checkpoints_bytes"] = (measured["representation_bytes"] + measured["receipt_bytes"] + measured["checkpoint_bytes_serialized"])
                measured["representation_to_source_ratio"] = measured["representation_bytes"] / measured["source_bytes"]
                measured["total_cpu_ms_per_1000_rows"] = measured["total_cpu_ms"] / total * 1000
                measured["exact_roundtrip"] = measured["exact_roundtrip_failures"] == 0
            result["measurements"].append(row)
            save(out, result)
            print(json.dumps({"derived_events": total, "status": row["status"],
                "same_dictionary_identical": identical_dictionary_chunks == chunks,
                "wall_seconds": round(row["whole_replay_wall_ms"] / 1000, 3)}), flush=True)
        result["status"] = "COMPLETE_REPLAY_BENCHMARK"
    except Exception as exc:
        if result["status"] == "RUNNING":
            result["status"] = "FAILED"
        result["error_class"] = type(exc).__name__
        result["last_complete_derived_rows"] = total
        result["partial_arm_costs"] = stats
    result["host_platform"] = sys.platform
    result["completed_targets"] = [row["derived_events"] for row in result["measurements"]]
    result["uncompleted_targets"] = [target for target in targets if target not in result["completed_targets"]]
    save(out, result)
    print(json.dumps({"status": result["status"], "output": str(out), "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}), flush=True)
    return 0 if result["status"] == "COMPLETE_REPLAY_BENCHMARK" else 2


if __name__ == "__main__":
    sys.exit(main())
