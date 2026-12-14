"""Offline integrity and arithmetic checks of the published synthetic evidence.

Recomputes the existing independent material-state assessment. It does not
rerun agents, estimate population effectiveness, attest the host or establish
external authorship. Per-run exports contain gaps in the global journal;
individual record hashes and available adjacent links are checked explicitly.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from arena.adjudication import adjudicate_task
from arena.common import canonical, digest, jsonload

LIMIT = 128 * 1024 * 1024


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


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
            if isinstance(document, dict):
                result = check_campaign(document)
                if result:
                    campaigns.append({"file": name, **result})
        files.append(name)
    require(campaigns, "no_material_campaign_archive_verified")
    return {"status": "PASS", "files_checked": len(files), "campaigns": campaigns,
            "scope": "offline checks of published hashes, readback arithmetic and available event ordering; not a new experiment or population qualification",
            "journal_scope": "individual records and available adjacent links; per-run export gaps remain, no external notarization"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default=str(Path(__file__).resolve().parents[1] / "evidence"))
    args = parser.parse_args()
    try:
        result = verify(args.directory)
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "reason": str(exc) if isinstance(exc, ValueError) else type(exc).__name__}))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
