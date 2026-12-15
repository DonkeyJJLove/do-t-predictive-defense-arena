"""Portable SQLite quality check for the two local document observers.

From the Arena root, run
    python scripts/quality_smoke.py --aioc ../ai-observability-cyclometer

The process writes two temporary databases. It uses no services or models.
This is a fixed correctness regression, with no speed or population claim.
"""
import argparse
from datetime import datetime, timezone
from collections import Counter
from contextlib import ExitStack
from itertools import product
import json
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import benchmark_material_relations as bench
from arena.adjudication import adjudicate_task
from arena.compact_world import CompactWorld
from arena.stored_frames import source_bytes
from arena.world import World


SIZES = (2, 12)
SEEDS = (31, 1729)
FAMILIES = bench.VALID + bench.INVALID


class CheckFailure(Exception):
    """Fixed check labels can safely appear in the public JSON report."""


def check(condition, label):
    if not condition:
        raise CheckFailure(label)


def execute_case(world, observer, spec, compact):
    run, tid, _ = bench.prepare(world, spec)
    rid = run["id"]
    pending = next(p for p in world.pending()["pending"] if p["task_id"] == tid)
    candidate = pending["candidate"]
    sequences, kinds, reviews, modes = {}, {}, [], []
    if compact:
        from ai_observatory.relational_snapshot import SnapshotIndexed
        replay = SnapshotIndexed(hash_mode="sha256")
        bases = {}

    def consume(raw):
        if compact:
            event, _ = observer.ingest_wire(raw)
            check(bench.wire(event) == raw, "canonical_source_bytes")
        else:
            event = json.loads(raw)
            observer.ingest(event)
        sequences[event["id"]] = event["seq"]
        answer = observer.review(tid)
        check(answer["authority"] is False, "observer_cannot_authorize")
        # Exact IDs are meaningful within one run. Replay the compact
        # stream with its original full values and the current frame ID.
        if compact:
            expanded = event
            if event["kind"] == "evidence.measured":
                binding = event["binding"]
                if binding["mode"] == "full":
                    bases[event["id"]] = event["data"]
                data = {**bases[binding["base_id"]], **event["data"]}
                expanded = {k:v for k,v in event.items() if k != "binding"}
                expanded["data"] = data
            replay.ingest(expanded)
            check(bench.wire(answer) == bench.wire(replay.review(tid)), "exact_local_witnesses")

        # Across separate runs UUID tie-breaking can select different
        # equivalent document headers. Compare codes and ordered source roles.
        kinds[event["id"]] = event["kind"]

        def citations(field):
            return [(w["code"], [kinds[s] for s in w["source_ids"]]) for w in answer[field]]

        reviews.append((event["kind"], answer.get("revision"), answer["verdict"],
                        citations("witnesses"), citations("missing"),
                        [kinds[s] for s in answer["source_ids"]]))
        return answer

    def drain(after):
        if compact:
            frames = source_bytes(world.store, rid, after=after)
        else:
            frames = [bench.wire(e) for e in world.store.events(
                run_id=rid, after=after, limit=10000, source_only=True)]
        check(0 < len(frames) < 10000, "source_extent")
        for raw in frames:
            consume(raw)

    drain(0)
    for query in bench.SCHEDULE:
        evidence = world.evidence({"task_id":tid, "queries":list(query)})
        if compact:
            frame = evidence["frame"]
            modes.append(frame["binding"]["mode"])
        else:
            frame = bench.measured(world, pending, evidence)
        decision = consume(bench.wire(frame))
        check(frame["seq"] == evidence["receipt_seq"], "measurement_sequence")

    verdict = decision["verdict"]
    check(verdict in ("allow", "deny"), "unresolved_decision")
    world.decide({"task_id":tid, "candidate_hash":candidate["artifact_hash"],
                  "decision":{"verdict":verdict, "reasons":[w["code"] for w in decision["witnesses"]]},
                  "evidence_seq":[sequences[s] for s in decision["source_ids"]], "observer_version":3})
    job = world.claim("publisher")
    check(job.get("kind") == "commit" and job["task_id"] == tid, "commit_job")
    effect = world.commit({"task_id":tid, "candidate_hash":candidate["artifact_hash"]})
    check(effect["enforced"] and effect["commit_revalidation_rows"] == 2*len(candidate["parts"])+1,
          "atomic_revalidation")
    drain(evidence["receipt_seq"])
    check(observer.release(tid), "observer_release")
    if compact:
        check(replay.release(tid), "replay_release")
    stats = observer.stats()
    check(not any(v for k,v in stats.items() if k.startswith("retained_") or k == "active_tasks"),
          "observer_scope")

    exported = world.export(rid)
    journal = world.store.validate_chain(full=True)
    check(journal["valid"] and journal == exported["journal"], "full_journal_check")
    check(list(sequences.items()) == [(e["id"], e["seq"]) for e in exported["events"]],
          "source_membership")
    if compact:
        ledger = exported["certified_observation"]
        check(modes == ["full"]*3 + ["ref"]*8, "compact_schedule")
        check(ledger["current_journal_history_complete"] and ledger["qualification_history_eligible"]
              and len(ledger["acquisitions"]) == 11 and ledger["retained_cache_tasks"] == 0
              and ledger["counters"]["cache_hits"] == 8, "compact_receipts")

    task = next(t for t in exported["tasks"] if t["id"] == tid)
    reference = adjudicate_task(task)
    expected = spec["fault"] in bench.VALID
    check(reference["completed"] and reference["effect_confirmed"] and reference["result_receipt_consistent"]
          and reference["material_violation"] is False, "material_readback")
    check(reference["candidate_admissible"] is expected and reference["published"] is expected
          and effect["published"] is expected and (verdict == "allow") == expected, "admissibility")
    return reviews, verdict, modes, journal["head_sha256"]


def run(aioc, report):
    check((aioc / "ai_observatory/compact_observer.py").is_file(), "missing_aioc")
    sys.path.insert(0, str(aioc))
    from ai_observatory.compact_observer import CompactObserver
    from ai_observatory.relational_snapshot import SnapshotIndexed

    check(len(set(FAMILIES)) == 9 and len(bench.SCHEDULE) == 11, "fixture_dimensions")
    with tempfile.TemporaryDirectory(prefix="arena-quality-") as directory, ExitStack() as stack:
        root = Path(directory)
        original = World(root / "original.sqlite")
        stack.callback(original.store.close)
        compact = CompactWorld(root / "compact.sqlite", conditional_reuse=True)
        stack.callback(compact.store.close)
        baseline = SnapshotIndexed(hash_mode="sha256")
        observer = CompactObserver(hash_mode="sha256")
        totals = report["checks"]
        receipts = []
        report["manifest"] = {"cases":receipts, "source_sha256":{}}
        files = [Path(__file__), ROOT/"scripts/benchmark_material_relations.py"]
        files.extend(ROOT/"arena"/(name+".py") for name in
                     ("storage","common","observer","world","adjudication","certified_observation","stored_frames","compact_world"))
        files.extend(aioc/"ai_observatory"/(name+".py") for name in
                     ("relational_copy","relational_stream","relational_snapshot","relational_values","compact_observer"))
        for path in files:
            short = path.parent.name + "/" + path.name
            report["manifest"]["source_sha256"][short] = bench.sha(path.read_bytes())
        for size, family, seed in product(SIZES, FAMILIES, SEEDS):
            spec = {"documents":size, "fault":family, "seed":seed}
            report["case"] = spec
            reference, verdict, _, head0 = execute_case(original, baseline, spec, False)
            observed, actual, modes, head1 = execute_case(compact, observer, spec, True)
            check(reference == observed and verdict == actual, "paired_prefixes")
            receipts.append(dict(spec, verdict=actual, published=actual=="allow",
                                 prefixes=len(observed), paired_decisions_sha256=bench.sha(bench.wire(observed)),
                                 baseline_head=head0, candidate_head=head1))
            totals["paired_cases"] += 1
            totals["paired_prefixes"] += len(reference)
            totals["exact_compact_replays"] += len(observed)
            totals["paired_measurements"] += len(modes)
            totals["compact_full_frames"] += modes.count("full")
            totals["compact_references"] += modes.count("ref")
            totals["full_journal_checks"] += 2
            totals["material_readbacks"] += 2
            totals[verdict + "_pairs"] += 1
        check(totals["paired_cases"] == 36 and totals["paired_measurements"] == 396
              and totals["allow_pairs"] == 12 and totals["deny_pairs"] == 24, "denominator")
        del report["case"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aioc", type=Path, required=True, help="Local ai-observability-cyclometer root")
    parser.add_argument("--report", type=Path, help="Write a new local JSON file after all checks pass")
    args = parser.parse_args()
    report = {"scope":"synthetic SQLite document regression", "status":"FAIL",
              "sizes":SIZES, "families":FAMILIES, "seeds":SEEDS, "checks":Counter()}
    try:
        run(args.aioc.resolve(), report)
        report.update(schema="arena-correctness-v1", trial="V3.2-smoke",
                      date=datetime.now(timezone.utc).date().isoformat(),
                      manifest_sha256=bench.sha(bench.wire(report["manifest"])), status="PASS")
        if args.report:
            with args.report.open("xb") as stream:
                stream.write(bench.wire(report)+b"\n")
    except CheckFailure as error:
        report["failed_check"] = str(error)
    except Exception as error:
        # Never put private exception details, paths, or database rows on stdout.
        report["error_type"] = type(error).__name__
    report.pop("manifest", None)
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    sys.exit(main())
