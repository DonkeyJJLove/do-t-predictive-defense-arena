"""Replay a fixed three-arm document experiment with local SQLite and Python."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ARENA = HERE.parents[1]
PINS = HERE / "sources.json"
LIMITS = {"hash_mode": "sha256", "max_tasks": 64, "max_events_per_task": 256,
          "max_parts": 64, "max_record_bytes": 65536, "max_scope_bytes": 4194304}


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True,
                                    allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def source_status(roots, expected):
    failures = []
    for name, fingerprint in expected.items():
        repo, relative = name.split("/", 1)
        path = (roots[repo] / relative).resolve()
        try:
            actual = sha(path) if path.is_relative_to(roots[repo]) else "outside repository"
        except OSError as error:
            actual = type(error).__name__
        if actual != fingerprint:
            failures.append({"path": name, "expected_sha256": fingerprint, "actual_sha256": actual})
    return {"valid": not failures, "files_checked": len(expected), "failures": failures}


def counters_delta(current, previous):
    return {key: value - previous.get(key, 0) for key, value in current.items()
            if type(value) is int and type(previous.get(key, 0)) is int}


def prepare(aioc, block):
    if not __debug__:
        raise RuntimeError("Run without -O. The proof checks require assertions.")
    roots = {"arena": ARENA, "aioc": aioc.resolve(strict=True)}
    raw = PINS.read_bytes()
    expected = json.loads(raw)
    expected["arena/scripts/quality/sources.json"] = hashlib.sha256(raw).hexdigest()
    initial = source_status(roots, expected)
    if not initial["valid"]:
        raise ValueError("Source SHA-256 mismatch before replay: " + json.dumps(initial["failures"]))

    sys.path[:0] = [str(HERE), str(ARENA), str(roots["aioc"])]
    import confirmation_specs
    import compact_execute
    import compact_proof
    import report_metrics
    from arena import adjudication, observer, storage
    from arena.world import World
    from arena.compact_world import CompactWorld
    from ai_observatory.compact_observer import CompactObserver
    from ai_observatory.relational_snapshot import SnapshotIndexed

    spec = importlib.util.spec_from_file_location("material_benchmark", ARENA / "scripts/benchmark_material_relations.py")
    benchmark = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(benchmark)
    assert benchmark.World is World and World.commit.__code__.co_filename == str(ARENA / "arena/world.py")
    assert Path(storage.Store.get.__code__.co_filename).resolve() == ARENA / "arena/storage.py"
    modules = {"benchmark": benchmark, "guard": observer, "adjudication": adjudication, "storage": storage}
    modules.update({name: sys.modules[name] for name in (
        "arena", "arena.world", "arena.certified_observation", "arena.common", "arena.compact_world",
        "arena.stored_frames", "ai_observatory", "ai_observatory.relational_stream",
        "ai_observatory.relational_copy", "ai_observatory.relational_values",
        "ai_observatory.relational_snapshot", "ai_observatory.compact_observer",
        "confirmation_specs", "compact_execute", "compact_proof", "acquisition_proof", "report_metrics")})
    imports = {}
    for name, module in modules.items():
        path = Path(module.__file__).resolve()
        repo = "aioc" if name.startswith("ai_observatory") else "arena"
        relative = repo + "/" + path.relative_to(roots[repo]).as_posix()
        if sha(path) != expected.get(relative):
            raise ValueError("Unpinned module " + name)
        imports[name] = relative
    cases = confirmation_specs.build(benchmark, block)
    schedule = [list(query) for query in benchmark.SCHEDULE]
    assert len(cases) == 66 and len(schedule) == 11
    assert report_metrics.ARMS == ("original_world", "full_acquisition", "certified_reuse")
    plan = {
        "schema": "arena.compact-observation-replay/v3.2", "protocol": "local-compact-observation-v32",
        "block": block, "started_at": now(), "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version, "hash_seed": os.environ.get("PYTHONHASHSEED"),
        "arms": report_metrics.ARMS, "limits": LIMITS, "schedule": schedule,
        "repetitions": 3, "specifications": cases, "expected_processes": 594,
        "expected_paired_triples": 198, "expected_acquisition_opportunities": 6534,
        "expected_opportunities_per_arm": 2178, "cpu_ratio_gate": .80,
        "durable_p95_ratio_gate": 1.05, "wall_budget_seconds": 900,
        "source_sha256": expected, "source_check_before": initial, "imported_modules": imports,
        "cycle_scope": "Preparation through compressed proof readback and independent checks, plus "
                       "one sixty-sixth of same-arm setup and teardown in each repetition.",
        "cycle_gate": "Mean charged CPU below both references and nearest-rank p95 charged wall time "
                      "at most 1.05 times each reference. Both blocks must pass the primary and cycle checks separately.",
        "scope": "Fixed synthetic local document inputs. No HTTP, external services or language models."}
    return roots, plan, benchmark, World, CompactWorld, CompactObserver, SnapshotIndexed


def cycle_metrics(report):
    """Charge exact setup/teardown shares before selecting rank 189 of 198."""
    from report_metrics import ARMS, CANDIDATE, REFERENCES, p95
    by_arm = {}
    for arm in ARMS:
        total_cpu, all_walls = 0, []
        for rep in range(3):
            def selected(key):
                return [r for r in report[key] if r["arm"] == arm and r["repetition"] == rep]
            setup, = selected("setup_rows")
            teardown, = selected("teardown_rows")
            rows = selected("rows")
            assert len(rows) == 66 and teardown["final_journal"]["valid"]
            total_cpu += sum(r["cycle_cpu_ns"] for r in rows) + setup["cpu_ns"] + teardown["cpu_ns"]
            # Scale by 66 to avoid rounding the charge on individual observations.
            all_walls.extend(66*r["cycle_wall_ns"] + setup["wall_ns"] + teardown["wall_ns"] for r in rows)
        assert len(all_walls) == 198
        by_arm[arm] = {"processes": 198, "total_cpu_ns": total_cpu, "mean_cpu_ns": total_cpu / 198,
                       "p95_wall_ns": p95(all_walls) / 66, "nearest_rank": 189}
    ratios = {ref: {key: by_arm[CANDIDATE][key] / by_arm[ref][key] for key in ("mean_cpu_ns", "p95_wall_ns")}
              for ref in REFERENCES}
    passed = all(pair["mean_cpu_ns"] < 1 and pair["p95_wall_ns"] <= 1.05 for pair in ratios.values())
    return {"by_arm": by_arm, "ratios": ratios, "cost_thresholds_met": passed}


def run(aioc, output, block):
    roots, plan, benchmark, World, CompactWorld, CompactObserver, SnapshotIndexed = prepare(aioc, block)
    from acquisition_proof import validate_original
    from compact_proof import validate_compact, validate_prefixes
    from compact_execute import execute
    from report_metrics import ARMS, order

    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / "proofs").mkdir()
    save(output / "plan.json", plan)
    report = {"schema": "arena.compact-observation-material-trial/v3", "status": "RUNNING", "block": block,
              "started_at": now(), "plan_sha256": sha(output / "plan.json"),
              "rows": [], "setup_rows": [], "teardown_rows": [], "verified_triples": 0,
              "network_calls": 0, "model_calls": 0, "artex_calls": 0,
              "publication_decision": "NO_PUBLISH"}
    started = time.monotonic()
    failure = None
    try:
        for repetition in range(3):
            worlds, observers = {}, {}
            links = {a: (0, "0"*64) for a in ARMS}
            try:
                for arm in ARMS:
                    cpu, wall = time.process_time_ns(), time.perf_counter_ns()
                    database = output / (str(repetition) + "-" + arm + ".sqlite")
                    worlds[arm] = World(database) if arm == "original_world" else CompactWorld(
                        database, conditional_reuse=arm == "certified_reuse", cache_limit=64)
                    observers[arm] = (SnapshotIndexed if arm == "original_world" else CompactObserver)(**plan["limits"])
                    report["setup_rows"].append({"repetition": repetition, "arm": arm,
                        "cpu_ns": time.process_time_ns() - cpu, "wall_ns": time.perf_counter_ns() - wall,
                        "revision_instrumentation_setup": dict(worlds[arm].instrumentation_setup) if arm != "original_world" else None,
                        "scope": "World,SQLite,revision instrumentation if present,and observer construction;outside primary runtime and included in secondary total."})
                for index, specification in enumerate(plan["specifications"]):
                    if time.monotonic() - started > plan["wall_budget_seconds"]:
                        raise TimeoutError("wall budget exhausted")
                    arm_order = order(index, repetition)
                    triple = {}
                    for arm in arm_order:
                        start_cpu, start_wall = time.process_time_ns(), time.perf_counter_ns()
                        observer = observers[arm]
                        before = observer.stats()
                        row = execute(benchmark, worlds[arm], observer, specification, arm, repetition, output / "proofs")
                        after = observer.stats()
                        proof_path = output / "proofs" / (str(repetition) + "-" + specification["case_id"] + "-" + arm + ".json.gz")
                        row.update(arm_position=arm_order.index(arm), observer_stats_delta=counters_delta(after, before),
                            all_private_caches_released=all(value == 0 for key, value in after.items()
                                if key.startswith("retained_") or key == "active_tasks"),
                            triple_semantic_sequence_valid=False,
                            proof={"path": str(proof_path.relative_to(output)), "sha256": sha(proof_path)})
                        report["rows"].append(row)
                        with gzip.open(proof_path, "rb") as stream:
                            proof = json.loads(stream.read())
                        assert all(row[key] == value for key, value in proof["case"].items())
                        row["journal_event_counts"] = dict(Counter(event["kind"] for event in proof["actual_export"]["events"]))
                        if arm == "original_world":
                            info = validate_original(proof, row, plan["schedule"])
                            info.update(validate_prefixes(proof, row))
                        else:
                            info = validate_compact(proof, row, plan["schedule"], arm == "certified_reuse")
                            counters = row["observer_stats_delta"]
                            for k, v in (("compact_measurements","reuse_opportunities"),
                                         ("full_measurements","full_measurement_opportunities"),
                                         ("logical_measurement_rows","expanded_measurement_rows"),
                                         ("transmitted_measurement_rows","transmitted_measurement_rows")):
                                assert counters[k] == info[v]
                        assert info["prefix_validation"] and info["prefixes_verified"] == row["source_records"]
                        assert links[arm] == (info["journal_first_seq"]-1, info["journal_previous_hash"])
                        links[arm] = (info["journal_last_seq"], info["journal_head_hash"])
                        row["acquisition_validation"] = info
                        row.update(cycle_cpu_ns=time.process_time_ns()-start_cpu,
                                   cycle_wall_ns=time.perf_counter_ns()-start_wall)
                        triple[arm] = row
                    if any(triple[arm]["semantic_reviews"] != triple["original_world"]["semantic_reviews"] for arm in ARMS[1:]):
                        raise AssertionError("three-arm semantic review sequence differs")
                    if any(triple[arm]["journal_event_counts"] != triple["original_world"]["journal_event_counts"] for arm in ARMS[1:]):
                        raise AssertionError("unplanned extra or missing journal events across acquisition arms")
                    for row in triple.values():
                        row["triple_semantic_sequence_valid"] = True
                    report["verified_triples"] += 1
                    if index % 11 == 10:
                        save(output / "summary.json", report)
                        print(json.dumps({"repetition": repetition, "triples_completed": index + 1,
                                          "total_processes": len(report["rows"])}), flush=True)
            finally:
                # Close every connection even when one journal check failed.
                close_errors = []
                for arm, world in worlds.items():
                    cpu, wall = time.process_time_ns(), time.perf_counter_ns()
                    final_check = {}
                    try:
                        final_check = world.store.validate_chain(full=True)
                        assert final_check["valid"] and links[arm] == (final_check["checked"], final_check["head_sha256"])
                    except Exception as error:
                        close_errors.append(error)
                    finally:
                        world.store.close()
                        report["teardown_rows"].append({"repetition": repetition, "arm": arm,
                            "cpu_ns": time.process_time_ns() - cpu, "wall_ns": time.perf_counter_ns() - wall,
                            "final_journal":final_check, "scope":"Final full journal verification and SQLite close"})
                if close_errors and sys.exc_info()[0] is None:
                    raise close_errors[0]
        report["status"] = "COMPLETED"
    except BaseException as error:
        failure = error
        report.update(status="INCOMPLETE_OR_FAILED", error=type(error).__name__ + ": " + str(error))
    finally:
        failure = finalize_report(report, roots, plan, started, output, failure)
    print(json.dumps({key: report.get(key) for key in (
        "block", "status", "verified_triples", "quality_gate", "finite_pipeline_gate",
        "ratio_of_medians_against_each_reference", "cycle", "block_gate", "source_integrity_check")}, indent=2))
    if failure is not None:
        raise failure
    return report


def finalize_report(report, roots, plan, started, output, failure):
    from report_metrics import aggregate
    report.update(expected_processes=594, recorded_processes=len(report["rows"]),
                  finite_pipeline_gate="NOT_QUALIFIED_FINALIZATION_PENDING", block_gate="INCOMPLETE",
                  complete_system_qualification="NOT_QUALIFIED")
    save(output / "summary.json", report)
    check = {"valid": False, "failures": ["source check incomplete"]}
    try:
        check = source_status(roots, plan["source_sha256"])
        check["plan_unchanged"] = sha(output / "plan.json") == report["plan_sha256"]
        check["valid"] = check["valid"] and check["plan_unchanged"]
        elapsed = time.monotonic() - started
        if failure is not None or any("acquisition_validation" not in row for row in report["rows"]):
            report.update(complete_denominator=False, quality_gate=False,
                          finite_pipeline_gate="NOT_QUALIFIED_EXECUTION_FAILED")
        else:
            report.update(aggregate(report["rows"], report["setup_rows"], plan["specifications"],
                                    elapsed, check["valid"], plan["wall_budget_seconds"]))
            if report["verified_triples"] != 198 or not report["complete_denominator"]:
                report["finite_pipeline_gate"] = "NOT_QUALIFIED_INCOMPLETE"
            elif check["valid"]:
                report["cycle"] = cycle_metrics(report)
                success = report["finite_pipeline_gate"] == "PASS_FINITE_SCOPE" and report["cycle"]["cost_thresholds_met"]
                report["block_gate"] = "PASS_FINITE_SCOPE" if success else "FAIL"
    except BaseException as error:
        report.update(status="INCOMPLETE_OR_FAILED", finalization_error=type(error).__name__ + ": " + str(error),
                      quality_gate=False, finite_pipeline_gate="NOT_QUALIFIED_FINALIZATION_FAILED")
        failure = failure or error
    finally:
        elapsed = time.monotonic() - started
        if elapsed > plan["wall_budget_seconds"]:
            report.update(finite_pipeline_gate="NOT_QUALIFIED_BUDGET", block_gate="INCOMPLETE")
        if not check["valid"]:
            report.update(finite_pipeline_gate="NOT_QUALIFIED_SOURCE_CHANGED", block_gate="INCOMPLETE")
        report.update(ended_at=now(), elapsed_seconds=elapsed, complete_source_files_unchanged=check["valid"],
                      source_integrity_check=check, elapsed_within_preregistered_budget=elapsed <= plan["wall_budget_seconds"])
        save(output / "summary.json", report)
    return failure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aioc", type=Path, required=True, help="Local ai-observability-cyclometer repository")
    parser.add_argument("--output", type=Path, required=True, help="New directory for plan, proofs and measurements")
    parser.add_argument("--block", choices=("trial", "confirm"), required=True)
    args = parser.parse_args()
    if not __debug__ or sys.flags.ignore_environment:
        parser.error("Use ordinary Python without -O, -E or -I.")
    if os.environ.get("PYTHONHASHSEED") != "0":
        # Hash randomization is set only at interpreter startup.
        env = dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), *sys.argv[1:]],
                              env=env, timeout=930).returncode
    result = run(args.aioc, args.output, args.block)
    return 0 if result["block_gate"] == "PASS_FINITE_SCOPE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
