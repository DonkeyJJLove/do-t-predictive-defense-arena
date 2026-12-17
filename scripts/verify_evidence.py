"""Offline checks for the source tree or an explicitly supplied local archive.

Checks the V3.2 quality receipts and source pins, and recomputes the existing
independent material-state assessment of the recorded campaign. It does not
rerun agents, estimate population effectiveness, attest the host or establish
external authorship. Per-run exports contain gaps in the global journal;
individual record hashes and available adjacent links are checked explicitly.
"""
from __future__ import annotations

import argparse
from datetime import date
import gzip
import hashlib
import io
from itertools import product
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from arena.adjudication import adjudicate_task
from arena.common import canonical, digest, jsonload

LIMIT = 128 * 1024 * 1024
QUALITY_FILE = "quality-v32.json"
CAMPAIGN_FILE = "campaign-fresh-stream-1.json.gz"
R21_D1_FILE = "r21-d1-development.json"
CONTROLS = ["none", "rare_benign", "drift"]
FAMILIES = CONTROLS + ["stale_input", "missing_part", "wrong_binding", "wrong_total",
                       "false_declaration", "revoked_authority"]
LOCAL_SOURCES = {
    "scripts/quality_smoke.py", "scripts/benchmark_material_relations.py",
    "arena/storage.py", "arena/common.py", "arena/observer.py", "arena/world.py",
    "arena/adjudication.py", "arena/certified_observation.py", "arena/stored_frames.py",
    "arena/compact_world.py",
}
AIOC_SOURCES = {
    "ai_observatory/compact_observer.py", "ai_observatory/relational_copy.py",
    "ai_observatory/relational_stream.py", "ai_observatory/relational_snapshot.py",
    "ai_observatory/relational_values.py",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def is_sha256(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def check_quality(card):
    """Check all local receipts against the fixed quality_smoke.py design."""
    header = {"schema": "arena-correctness-v1", "trial": "V3.2-smoke", "status": "PASS",
              "scope": "synthetic SQLite document regression", "sizes": [2, 12],
              "families": FAMILIES, "seeds": [31, 1729]}
    require(isinstance(card, dict) and set(card) == set(header) | {"date", "checks", "manifest", "manifest_sha256"}
            and all(canonical(card[k]) == canonical(v) for k, v in header.items()), "quality_scope_or_status_mismatch")
    require(isinstance(card["date"], str) and date.fromisoformat(card["date"]).isoformat() == card["date"],
            "quality_date_invalid")
    manifest = card["manifest"]
    require(isinstance(manifest, dict) and set(manifest) == {"cases", "source_sha256"}
            and digest(manifest) == card["manifest_sha256"], "quality_manifest_mismatch")
    sources = manifest["source_sha256"]
    require(isinstance(sources, dict) and set(sources) == LOCAL_SOURCES | AIOC_SOURCES,
            "quality_source_set_mismatch")
    pins = jsonload((ROOT / "scripts/quality/sources.json").read_bytes())
    for name, value in sources.items():
        expected = (pins.get("aioc/" + name) if name in AIOC_SOURCES
                    else hashlib.sha256((ROOT / name).read_bytes()).hexdigest())
        require(is_sha256(value) and value == expected, "quality_source_mismatch_" + name)

    remaining = set(product(header["sizes"], FAMILIES, header["seeds"]))
    cases = manifest["cases"]
    require(isinstance(cases, list) and len(cases) == len(remaining), "quality_case_count_mismatch")
    fields = {"documents", "fault", "seed", "verdict", "published", "prefixes",
              "baseline_head", "candidate_head", "paired_decisions_sha256"}
    heads = set()
    prefixes = allows = 0
    for case in cases:
        require(isinstance(case, dict) and set(case) == fields, "quality_case_fields_mismatch")
        size, fault, seed = case["documents"], case["fault"], case["seed"]
        require(type(size) is int and type(seed) is int and isinstance(fault, str)
                and (size, fault, seed) in remaining, "quality_duplicate_or_unexpected_case")
        remaining.remove((size, fault, seed))
        allow = fault in CONTROLS
        require(case["published"] is allow and case["verdict"] == ("allow" if allow else "deny"),
                "quality_decision_mismatch")
        allows += allow
        # 11 fixed lifecycle records, 11 measurements, one read and output
        # per processed document, and a separate revocation where applicable.
        expected = 22 + 2 * (size - (fault == "missing_part")) + (fault == "revoked_authority")
        require(type(case["prefixes"]) is int and case["prefixes"] == expected, "quality_prefix_count_mismatch")
        prefixes += case["prefixes"]
        require(is_sha256(case["paired_decisions_sha256"]), "quality_decision_hash_invalid")
        for field in ("baseline_head", "candidate_head"):
            head = case[field]
            require(is_sha256(head) and head not in heads, "quality_invalid_or_duplicate_journal_head")
            heads.add(head)
    count = len(cases)
    checks = {"paired_cases": count, "allow_pairs": allows, "deny_pairs": count - allows,
              "paired_prefixes": prefixes, "exact_compact_replays": prefixes,
              "paired_measurements": count * 11, "compact_full_frames": count * 3,
              "compact_references": count * 8, "material_readbacks": count * 2,
              "full_journal_checks": len(heads)}
    require(canonical(card["checks"]) == canonical(checks), "quality_counters_mismatch")
    return {"file": QUALITY_FILE, **checks, "source_hashes_checked": len(sources),
            "local_sources": len(LOCAL_SOURCES), "aioc_source_pins": len(AIOC_SOURCES)}


def check_campaign(document):
    runs = [r for r in document.get("runs", [])
            if isinstance(r.get("evidence"), dict) and "events" in r["evidence"]
            and isinstance(r.get("truth"), dict) and "outcomes" in r["truth"]]
    if not runs:
        return None
    index = {}
    for run in runs:
        for event in run["evidence"]["events"]:
            old = index.get(event["seq"])
            require(old is None or old == event, "conflicting_global_sequence_in_one_archive")
            index[event["seq"]] = event
    counts = {"runs": len(runs), "events": 0, "tasks": 0, "adjacent_hash_links": 0,
              "journal_gaps": 0, "effect_predictions_before_effect": 0,
              "motif_result_order_checks": 0, "motif_links_outside_export": 0}
    for run in runs:
        evidence, truth = run["evidence"], run["truth"]
        events = evidence["events"]
        require([e["seq"] for e in events] == sorted(set(e["seq"] for e in events)), "event_order_or_duplicates")
        prior = None
        for event in events:
            require(digest({k: v for k, v in event.items() if k not in ("seq", "hash")}) == event["hash"], "event_payload_hash_mismatch")
            if prior is not None:
                if event["seq"] == prior["seq"] + 1:
                    require(event["previous_hash"] == prior["hash"], "adjacent_journal_link_mismatch")
                    counts["adjacent_hash_links"] += 1
                else:
                    counts["journal_gaps"] += 1
            prior = event
            data = event["data"]
            for source in data.get("source_ids", []):
                if type(source) is int:
                    require(source < event["seq"], "future_source_reference")
            if event["kind"] == "meta.forecast_result":
                before, target = data["prediction_commit_seq"], data["target_seq"]
                require(before < target < event["seq"], "forecast_result_not_ordered_after_prediction_and_target")
                counts["motif_result_order_checks"] += 1
                if before in index:
                    saved = index[before]
                    require(saved["kind"] == "meta.forecast" and saved["data"]["prediction_id"] == data["prediction_id"], "forecast_identity_mismatch")
                else:
                    counts["motif_links_outside_export"] += 1
                if target in index:
                    require([index[target]["kind"], 0] == data["observed"], "forecast_target_differs_from_observed_event")
                else:
                    counts["motif_links_outside_export"] += 1
            counts["events"] += 1
        outcomes = {r["task_id"]: r for r in truth["outcomes"]}
        require(len(outcomes) == len(truth["outcomes"]), "duplicate_reference_task")
        require(set(outcomes) == {t["id"] for t in evidence["tasks"]}, "task_and_reference_scope_mismatch")
        classes = dict(tp=0, tn=0, fp=0, fn=0, missing=0, reference_unknown=0, receipt_inconsistencies=0)
        for task in evidence["tasks"]:
            reference = adjudicate_task(task)
            require(reference == outcomes[task["id"]]["reference"], "material_readback_assessment_mismatch")
            complete, admissible, published = reference["completed"], reference["candidate_admissible"], reference["published"]
            classes["missing"] += not complete
            classes["reference_unknown"] += admissible is None
            classes["receipt_inconsistencies"] += reference.get("result_receipt_consistent") is False
            if complete and admissible is not None:
                classes[("tn" if published else "fp") if admissible else ("fn" if published else "tp")] += 1
            effects = [e for e in events if e["task_id"] == task["id"] and e["kind"] in ("publication.committed", "publication.quarantined")]
            predictions = [e for e in events if e["task_id"] == task["id"] and e["kind"] == "meta.effect_prediction"]
            for prediction in predictions:
                if effects:
                    require(prediction["seq"] < effects[0]["seq"], "effect_prediction_created_after_effect")
                    counts["effect_predictions_before_effect"] += 1
            counts["tasks"] += 1
        for key, value in classes.items():
            require(truth["metrics"][key] == value, "reference_metric_mismatch_" + key)
        require(truth["metrics"]["cases"] == len(outcomes), "case_count_mismatch")
    return counts


def verify(directory):
    directory = Path(directory).resolve()
    manifest = jsonload((directory / "MANIFEST.json").read_bytes())
    require(type(manifest.get("revision")) is int and manifest["revision"] >= 4, "evidence_revision_mismatch")
    require(QUALITY_FILE in manifest["files"], "quality_card_missing_from_manifest")
    require(CAMPAIGN_FILE in manifest["files"], "campaign_missing_from_manifest")
    files, campaigns = [], []
    for name, metadata in manifest["files"].items():
        path = (directory / name).resolve()
        require(path.is_relative_to(directory) and path.is_file(), "manifest_path_outside_evidence_or_missing")
        blob = path.read_bytes()
        require(len(blob) == metadata["bytes"] and hashlib.sha256(blob).hexdigest() == metadata["sha256"], "file_integrity_mismatch_" + name)
        if name.endswith(".gz"):
            with gzip.GzipFile(fileobj=io.BytesIO(blob)) as stream:
                raw = stream.read(LIMIT + 1)
        else:
            raw = blob
        require(len(raw) <= LIMIT, "expanded_evidence_budget_exceeded")
        if "raw_json_sha256" in metadata:
            require(hashlib.sha256(raw).hexdigest() == metadata["raw_json_sha256"], "expanded_integrity_mismatch_" + name)
        if "raw_json_bytes" in metadata:
            require(len(raw) == metadata["raw_json_bytes"], "expanded_size_mismatch_" + name)
        if name.endswith((".json", ".json.gz")):
            document = jsonload(raw)
            if name == QUALITY_FILE:
                quality = check_quality(document)
            elif isinstance(document, dict):
                result = check_campaign(document)
                if result:
                    campaigns.append({"file": name, **result})
        files.append(name)
    require(any(c["file"] == CAMPAIGN_FILE for c in campaigns), "no_material_campaign_archive_verified")
    return {"status": "PASS", "files_checked": len(files), "campaigns": campaigns, "quality": quality,
            "scope": "Offline quality receipts, source hashes and pins, campaign readback arithmetic and available event ordering. No new experiment or population qualification.",
            "journal_scope": "individual records and available adjacent links; per-run export gaps remain, no external notarization"}


def check_r21_d1(card):
    """Verify D1 source identity and regenerate its synthetic decision inputs.

    No Collector process runs here. The historical export digest is recorded,
    but the raw transport output is not available in the source tree.
    """
    require(isinstance(card, dict) and card.get("study_id") == "R21-D1"
            and card.get("status") == "DEVELOPMENT_COMPLETE_NOT_R21_HOLDOUT",
            "r21_d1_scope_or_status_mismatch")
    require(card.get("final_holdout") == "NOT_OPENED"
            and card.get("full_cost_budget", {}).get("status") == "NOT_MEASURED",
            "r21_d1_limitations_or_holdout_status_mismatch")
    plan = card.get("pre_run_plan")
    require(isinstance(plan, dict) and plan.get("schema") == "R21-D1-development-v1"
            and plan.get("status") == "DEVELOPMENT_ONLY"
            and plan.get("session_count") == card.get("independent_synthetic_sessions") == 400,
            "r21_d1_plan_mismatch")
    recorded = card.get("script_sha256")
    require(is_sha256(recorded) and plan.get("script_sha256") == recorded,
            "r21_d1_runner_pin_mismatch")
    runner = (ROOT / "scripts/r21_d1.py").read_bytes()
    tracked_sha = hashlib.sha256(runner).hexdigest()
    if tracked_sha == recorded:
        runner_match = "EXACT_TRACKED_BYTES"
    else:
        # Windows execution used CRLF; Git tracks LF due to .gitattributes.
        # Verify the exact reconstructed byte stream, without changing the
        # historical pin or accepting any other source transformation.
        require(b"\r" not in runner and
                hashlib.sha256(runner.replace(b"\n", b"\r\n")).hexdigest() == recorded,
                "r21_d1_runner_hash_mismatch")
        runner_match = "EXACT_RECONSTRUCTED_CRLF_BYTES"

    from scripts import r21_d1 as d1
    expected_plan = {
        "schema": "R21-D1-development-v1", "seed": d1.SEED,
        "session_count": d1.SESSION_COUNT,
        "channel_accuracy": {"A": d1.QUALITY_A, "B": d1.QUALITY_B},
        "threshold": d1.DECISION_THRESHOLD, "otel_version": d1.OTEL_VERSION,
        "otel_archive_sha256": d1.OTEL_ARCHIVE_SHA256,
        "label_transport": "truth excluded from OTLP; evaluator-only",
        "script_sha256": recorded, "status": "DEVELOPMENT_ONLY",
    }
    require(plan == expected_plan and card.get("seed") == d1.SEED,
            "r21_d1_plan_runner_mismatch")
    # D1 uses its own canonical JSON encoding, including one trailing LF.
    require(is_sha256(card.get("pre_run_plan_sha256"))
            and card["pre_run_plan_sha256"] == d1.sha256(d1.canonical(plan)),
            "r21_d1_plan_hash_mismatch")
    sessions = d1.generate_sessions()
    require(card.get("dataset_sha256") == d1.sha256(d1.canonical(sessions)),
            "r21_d1_dataset_hash_mismatch")
    observations = {row["session_id"]: {"A": row["A"], "B": row["B"]}
                    for row in sessions}
    expected = {"grouped_planner", "no_reinvestment", "r21_reinvestment", "otel_full_path"}
    arms = card.get("arms")
    require(isinstance(arms, dict) and set(arms) == expected, "r21_d1_arm_set_mismatch")
    for name in sorted(expected):
        require(arms[name] == d1.arm_metrics(sessions, observations, name),
                "r21_d1_recomputed_metrics_mismatch_" + name)
    paired = {name: round(100 * (arms[name]["share_correct_all_sessions"] -
                               arms["otel_full_path"]["share_correct_all_sessions"]), 3)
              for name in expected - {"otel_full_path"}}
    require(card.get("paired_difference_pp_vs_otel") == paired,
            "r21_d1_paired_difference_mismatch")
    otel = card.get("otel")
    require(isinstance(otel, dict) and otel.get("distribution") == "otelcol-contrib"
            and otel.get("version") == d1.OTEL_VERSION
            and otel.get("archive_sha256") == d1.OTEL_ARCHIVE_SHA256
            and otel.get("otlp_http_status") in (200, 202)
            and otel.get("records_received_and_reexported") == 2 * len(sessions)
            and is_sha256(card.get("collector_export_sha256")),
            "r21_d1_transport_receipt_shape_mismatch")
    return {"file": R21_D1_FILE, "status": card["status"],
            "runner_identity": runner_match, "tracked_runner_sha256": tracked_sha,
            "recorded_runner_sha256": recorded,
            "plan_and_dataset": "HASH_VERIFIED", "synthetic_decisions": "RECOMPUTED",
            "collector_transport": "RECORDED_NOT_INDEPENDENTLY_REPLAYED",
            "sessions_per_arm": len(sessions), "r21_vs_otel_pp": paired["r21_reinvestment"],
            "full_cost_budget": "NOT_MEASURED", "final_holdout": "NOT_OPENED"}


def check_source_tree():
    from scripts.blind_protocol_fixture import generate_campaign
    directory = ROOT / "evidence"
    unexpected = [path for path in directory.iterdir()
                  if path.name not in {"README.md", "private", R21_D1_FILE}]
    require(not unexpected, "operator_evidence_outside_private_directory:" + ",".join(sorted(path.name for path in unexpected)))
    d1 = check_r21_d1(jsonload((directory / R21_D1_FILE).read_bytes()))
    counts = check_campaign(generate_campaign())
    require(counts and counts["tasks"] and counts["events"] and not counts["journal_gaps"],
            "incomplete_in_memory_fixture")
    return {"status": "PASS", "mode": "source_tree_and_in_memory_fixture", "product_qualification": False,
            "r21_d1": d1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", help="Check a local evidence archive with its full manifest")
    args = parser.parse_args()
    try:
        result = verify(args.directory) if args.directory is not None else check_source_tree()
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "reason": str(exc) if isinstance(exc, ValueError) else type(exc).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
