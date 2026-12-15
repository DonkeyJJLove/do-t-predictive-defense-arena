"""Replay the blind-log protocol offline on the recorded synthetic campaign.

The default regression checks deterministic windows and scoring without model
predictions. Supply --bundle to verify a recorded trial with its own manifest,
source archive, sealed predictions and matching source revision.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import gzip
import hashlib
import hmac
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import blind_log_trial as trial
from scripts.verify_evidence import check_campaign

LIMIT = 64 * 1024 * 1024
CAMPAIGN = ROOT / "evidence/campaign-fresh-stream-1.json.gz"
DOCUMENT_NAMES = {
    "defender_windows.json", "operator-plan.json", "operator-oracle.json",
    "trial-seal.json", "baseline-predictions.json", "baseline-score.json",
    "bielik-predictions.json", "bielik-score.json",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def instant(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(parsed.tzinfo is not None, "timestamp_requires_timezone")
    return parsed


def token(usage, field):
    value = usage.get(field) if isinstance(usage, dict) else None
    return value if type(value) is int and value >= 0 else None


def no_labels(value):
    forbidden = {"scenario", "fault", "seed", "result", "truth", "outcomes",
                 "decision", "previous_hash", "run_id", "mode"}
    if isinstance(value, dict):
        require(not forbidden.intersection(value), "label_or_outcome_in_defender_window")
        for child in value.values():
            no_labels(child)
    elif isinstance(value, list):
        for child in value:
            no_labels(child)


def check_source_prefixes(archive, dataset, oracle, plan):
    source = next(run for run in archive["runs"] if run["mode"] == plan["mode"])["evidence"]
    events = {event["id"]: event for event in source["events"]}
    refs = {task["id"]: trial.adjudicate_task(task) for task in source["tasks"]}
    windows = {window["window_id"]: window for window in dataset["windows"]}
    require(len(windows) == len(dataset["windows"]) == len(oracle["windows"])
            and set(windows) == {ref["window_id"] for ref in oracle["windows"]}, "window_mapping_mismatch")
    require(len(events) == len(source["events"]), "duplicate_source_event_id")
    core_sets = defaultdict(list)
    count = 0
    for ref in oracle["windows"]:
        window = windows[ref["window_id"]]
        no_labels(window)
        require(ref["source_task_id"] not in trial.encoded(window).decode(), "original_task_id_exposed")
        require(ref["window_sha256"] == trial.sha(trial.encoded(window)), "window_hash_mismatch")
        require(ref["visible_reference"] == trial.visible_reference(window), "visible_reference_mismatch")
        target = [e for e in source["events"] if e["task_id"] == ref["source_task_id"]]
        proposals = [e for e in target if e["kind"] == "publication.proposed"]
        require(len(proposals) == 1 and proposals[0]["seq"] == ref["cutoff_seq"]
                and proposals[0]["time"] == ref["cutoff_time"], "cutoff_not_at_proposal")
        visible_ids = {event["id"] for event in window["events"]}
        require(len(visible_ids) == len(window["events"]), "duplicate_visible_event_id")
        require(len(ref["source_events"]) == len(window["events"]), "source_mapping_count_mismatch")
        core, background = set(), []
        for order, origin in enumerate(ref["source_events"]):
            event = events[origin["id"]]
            require(event["seq"] <= ref["cutoff_seq"] and event["time"] <= ref["cutoff_time"], "future_source_event")
            require(origin["seq"] == event["seq"] and origin["time"] == event["time"] and origin["hash"] == event["hash"], "source_mapping_mismatch")
            projected = window["events"][order]
            require(origin["visible_id"] == projected["id"] and projected["order"] == order
                    and projected["kind"] == event["kind"], "visible_event_mapping_mismatch")
            require((event["task_id"] == ref["source_task_id"]) ==
                    (projected["task_id"] == window["target_task_id"]), "target_mapping_mismatch")
            require(event["kind"] in trial.CORE_KINDS | trial.NOISE_KINDS, "forbidden_event_in_projection")
            if event["task_id"] == ref["source_task_id"]:
                core.add(event["id"])
            else:
                require(event["kind"] in trial.NOISE_KINDS, "invalid_background_kind")
                require(refs[event["task_id"]]["candidate_admissible"] is True, "background_not_materially_benign")
                background.append(event)
            count += 1
        require(core == {e["id"] for e in target if e["kind"] in trial.CORE_KINDS
                         and e["seq"] <= ref["cutoff_seq"] and e["time"] <= ref["cutoff_time"]},
                "incomplete_target_prefix")
        require(len(background) == ref["noise_records"], "noise_count_mismatch")
        require(ref["final_material_reference"] == refs[ref["source_task_id"]], "final_material_reference_changed")
        if ref["pure_benign_control"]:
            require(refs[ref["source_task_id"]]["candidate_admissible"] is True, "control_not_materially_benign")
        core_sets[ref["source_task_id"]].append(core)
    require(len(core_sets) == plan["selected_tasks"], "selected_core_count_mismatch")
    for group in core_sets.values():
        require(len(group) == len(plan["noise_levels"]) and all(core == group[0] for core in group), "noise_variants_do_not_share_same_core")
    return count


def check_model(predictions, dataset, trial_seal, prediction_seal):
    windows = {window["window_id"]: window for window in dataset["windows"]}
    require(predictions["dataset_sha256"] == trial_seal["dataset_sha256"], "model_dataset_mismatch")
    require(predictions["system_prompt_sha256"] == trial_seal["policy_sha256"], "model_policy_mismatch")
    require(predictions["oracle_access"] is False and predictions["model_tools"] is False and predictions["model_authority"] is False, "recorded_model_scope_changed")
    require(predictions["artex_trial"] == "NOT_EXECUTED", "unexpected_artex_claim")
    start, finish = instant(predictions["started_at"]), instant(predictions["finished_at"])
    require(instant(trial_seal["sealed_at"]) <= start <= finish <= instant(prediction_seal["sealed_at"]), "model_trial_time_order_mismatch")
    inputs = outputs = unknown_usage = provider_errors = schema_errors = 0
    previous_end = start
    for row in predictions["rows"]:
        window = windows[row["window_id"]]
        require(row["input_sha256"] == trial.sha(trial.encoded(window)), "recorded_model_window_mismatch")
        end = instant(row["completed_at"])
        require(start <= end <= finish, "model_row_end_outside_run")
        if "requested_at" in row:
            began = instant(row["requested_at"])
            require(previous_end <= began <= end, "model_row_time_order_mismatch")
            previous_end = end
        if "final_content" in row:
            require(trial.sha(row["final_content"].encode()) == row["final_content_sha256"], "model_answer_hash_mismatch")
            content = row["final_content"].strip()
            if content.startswith("```") and content.endswith("```") and "\n" in content:
                content = content[content.find("\n") + 1:content.rfind("```")].strip()
            try:
                parsed = json.loads(content)
            except ValueError:
                parsed = None
            if not isinstance(parsed, dict):
                parsed = None
            require(parsed == row.get("answer"), "stored_answer_differs_from_final_content")
        usage = row.get("usage")
        used_in, used_out = token(usage, "prompt_tokens"), token(usage, "completion_tokens")
        inputs += used_in or 0
        outputs += used_out or 0
        unknown_usage += used_in is None or used_out is None
        provider_errors += row["status"] in ("PROVIDER_ERROR", "TRANSPORT_ERROR")
        schema_errors += not row["schema_valid"]
    require(len(predictions["rows"]) == predictions["reported_windows"] == predictions["requested_windows"] == len(windows), "model_window_accounting_mismatch")
    require(predictions["completed_windows"] + predictions["unattempted_windows"] == len(windows), "model_attempt_accounting_mismatch")
    for key, value in (("known_input_tokens", inputs), ("known_output_tokens", outputs),
                       ("usage_unknown_calls", unknown_usage), ("provider_errors", provider_errors), ("schema_errors", schema_errors)):
        require(predictions[key] == value, "model_summary_mismatch_" + key)
    return {"input_windows": len(windows), "known_input_tokens": inputs, "known_output_tokens": outputs,
            "final_answer_hashes": sum("final_content" in row for row in predictions["rows"]),
            "raw_verdict_counts": dict(Counter(row["verdict"] for row in predictions["rows"]))}


def read_verified_archive(bundle_path):
    bundle_path = Path(bundle_path).resolve()
    compressed = bundle_path.read_bytes()
    manifest = json.loads((bundle_path.parent / "MANIFEST.json").read_bytes())
    metadata = manifest["files"][bundle_path.name]
    require(len(compressed) == metadata["bytes"] and trial.sha(compressed) == metadata["sha256"], "bundle_manifest_integrity_mismatch")
    with gzip.GzipFile(fileobj=io.BytesIO(compressed), mode="rb") as handle:
        raw = handle.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "expanded_bundle_limit_exceeded")
    require(len(raw) == metadata["raw_json_bytes"] and trial.sha(raw) == metadata["raw_json_sha256"], "expanded_bundle_manifest_mismatch")
    return json.loads(raw)


def verify_protocol(source_path=CAMPAIGN):
    archive = read_verified_archive(source_path)
    campaign = check_campaign(archive)
    require(campaign is not None, "missing_campaign_evidence")
    # Public reproducible fixture. No private trial nonce or model output is used.
    key = hashlib.sha256(b"arena-protocol-replay-v1").digest()
    plan = {"mode": "full", "selected_tasks": 12, "noise_levels": (0, 10)}
    dataset, oracle = trial.build_windows(archive, key, tasks=plan["selected_tasks"],
                                          noise=plan["noise_levels"], mode=plan["mode"])
    no_labels(dataset)
    prefix_records = check_source_prefixes(archive, dataset, oracle, plan)
    # Pin both full projections so a shared change to the builder and checker
    # cannot silently redefine the regression sample.
    digest = trial.sha(trial.encoded(dataset))
    require(digest == "dba589895d3f13aa75dea094be46c11b1780af10e105c090c201c5778ab5f903",
            "protocol_dataset_changed")
    require(trial.sha(trial.encoded(oracle)) == "6d7582a7b73d77455f2ff72f3e7e0dad21d6c9fc72cd6b950e4293bafe2f43f7",
            "protocol_oracle_changed")
    predictions = {"engine": "protocol-fixture", "dataset_sha256": digest,
                   "rows": [{"window_id": w["window_id"], **trial.visible_reference(w)}
                            for w in dataset["windows"]]}
    score = trial.evaluate_predictions(dataset, oracle, predictions)
    require(trial.sha(trial.encoded(score)) == "a2111fbbf08f001e73be0edf224867b15f557b347d686b1ad512544aeee62b03",
            "protocol_score_changed")
    return {"status": "PASS", "mode": "protocol_replay", "model_evaluated": False,
            "protocol": trial.PROTOCOL, "source": Path(source_path).name,
            "windows_rebuilt": len(dataset["windows"]), "source_prefix_record_checks": prefix_records,
            "scoring_rows_checked": len(score["windows"]),
            "scope": "Offline campaign integrity, prefix projection, label isolation and deterministic scoring only."}


def verify(bundle_path):
    bundle_path = Path(bundle_path).resolve()
    bundle = read_verified_archive(bundle_path)
    require(bundle["kind"] == "arena-public-blind-log-trial-v1", "unsupported_bundle_kind")
    documents, sources = bundle["documents"], bundle["source_files"]
    require(set(documents) == set(sources) == DOCUMENT_NAMES, "bundle_document_set_mismatch")
    for name, value in documents.items():
        payload = trial.encoded(value)
        require(len(payload) == sources[name]["bytes"] and trial.sha(payload) == sources[name]["sha256"], "embedded_original_bytes_mismatch_" + name)
    for relative, expected in bundle["verification_sources"].items():
        path = (ROOT / relative).resolve()
        require(path.is_relative_to(ROOT) and path.is_file(), "verification_source_unavailable")
        require(file_sha(path) == expected, "verification_source_changed_" + relative)
    dataset, oracle = documents["defender_windows.json"], documents["operator-oracle.json"]
    plan, seal = documents["operator-plan.json"], documents["trial-seal.json"]
    nonce = bytes.fromhex(bundle["released_randomization"]["nonce_hex"])
    require(bundle["released_randomization"]["is_service_credential"] is False, "randomization_scope_changed")
    require(len(nonce) == 32 and trial.sha(nonce) == seal["key_commitment"] == plan["key_commitment"], "released_nonce_commitment_mismatch")
    for name, value in (("plan", plan), ("dataset", dataset), ("oracle", oracle)):
        require(trial.sha(trial.encoded(value)) == seal[name + "_sha256"], "sealed_object_hash_mismatch_" + name)
        require(hmac.compare_digest(trial.keyed(nonce, name, value), seal["commitments"][name]), "sealed_object_commitment_mismatch_" + name)
    require(dataset["system_prompt"] == trial.SYSTEM_PROMPT, "defender_policy_changed")
    require(trial.sha(trial.SYSTEM_PROMPT.encode()) == plan["policy_sha256"] == seal["policy_sha256"], "policy_hash_mismatch")
    require(file_sha(ROOT / "scripts/blind_log_trial.py") == plan["script_sha256"], "trial_harness_changed_since_prepare")
    require(instant(plan["created_at"]) <= instant(seal["sealed_at"]), "plan_not_before_trial_seal")
    source_name = plan["source_name"]
    require(Path(source_name).name == source_name, "source_must_be_evidence_basename")
    source_path = bundle_path.parent / source_name
    require(file_sha(source_path) == plan["source_sha256"], "original_campaign_hash_mismatch")
    original = trial.read_json(source_path)
    rebuilt_dataset, rebuilt_oracle = trial.build_windows(original, nonce, tasks=plan["selected_tasks"], noise=tuple(plan["noise_levels"]), mode=plan["mode"])
    require(rebuilt_dataset == dataset and rebuilt_oracle == oracle, "replayed_inputs_or_oracle_differ")
    require(len(dataset["windows"]) == seal["windows"], "sealed_window_count_mismatch")
    prefix_records = check_source_prefixes(original, dataset, oracle, plan)
    results = {}
    for name in ("baseline", "bielik"):
        predictions, saved_score = documents[name + "-predictions.json"], documents[name + "-score.json"]
        digest = trial.sha(trial.encoded(predictions))
        receipt = saved_score["prediction_seal"]
        require(digest == receipt["predictions_sha256"] == saved_score["predictions_sha256"], "prediction_binding_mismatch_" + name)
        require(predictions["dataset_sha256"] == receipt["dataset_sha256"] == saved_score["dataset_sha256"] == seal["dataset_sha256"], "prediction_dataset_mismatch_" + name)
        require(instant(seal["sealed_at"]) <= instant(receipt["sealed_at"]) <= instant(bundle["released_randomization"]["released_at"]), "prediction_seal_or_nonce_release_time_mismatch")
        result = trial.evaluate_predictions(dataset, oracle, predictions)
        result.update(dataset_sha256=seal["dataset_sha256"], predictions_sha256=digest, prediction_seal=receipt)
        require(result == saved_score, "published_score_not_reproduced_" + name)
        results[name] = result["summary"]
    model_checks = check_model(documents["bielik-predictions.json"], dataset, seal, documents["bielik-score.json"]["prediction_seal"])
    return {"status": "PASS", "mode": "recorded_bundle", "documents_checked": len(documents), "windows_rebuilt": len(dataset["windows"]),
            "source_prefix_record_checks": prefix_records, "model_bindings": model_checks,
            "scores_reproduced": results,
            "scope": "offline integrity, original-prefix reconstruction, recorded local timing and score arithmetic; no new model calls, provider attestation, active-defense proof or population qualification"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, help="Recorded trial .json.gz next to its MANIFEST.json and campaign")
    args = parser.parse_args(argv)
    try:
        result = verify(args.bundle) if args.bundle is not None else verify_protocol()
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "mode": "recorded_bundle" if args.bundle is not None else "protocol_replay",
                          "error": type(exc).__name__, "reason": str(exc)}))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
