#!/usr/bin/env python3
"""Fail-closed structural validator for the preregistered R21 v0.3 manifest.

This checks that a proposed freeze record contains every required pin. It does
not inspect labels, certify blinding, validate scientific independence, or
authorize a run. Those remain external evidence and review requirements.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "0.3"
ARMS = ("grouped_planner", "cycler_no_reinvestment", "r21_reinvestment", "otel_full_path")
BUDGET_KEYS = (
    "cpu_core_seconds", "wall_seconds", "peak_rss_bytes", "disk_read_bytes",
    "disk_write_bytes", "disk_io_ops", "network_bytes", "source_reads",
    "model_calls", "model_input_tokens", "model_output_tokens", "operator_seconds",
)
SHA256 = re.compile(r"^[0-9a-f]{64}$")
OTEL_IMAGE = re.compile(r"^.+@sha256:[0-9a-f]{64}$")


def _present(value: Any) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def _path(obj: dict[str, Any], dotted: str) -> Any:
    value: Any = obj
    for part in dotted.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def validate_manifest(m: dict[str, Any]) -> list[str]:
    """Return all structural blockers; an empty list means structurally ready."""
    errors: list[str] = []
    required = (
        "schema_version", "protocol.version", "protocol.path", "protocol.sha256",
        "source.repository", "source.commit", "source.tree_sha256",
        "dataset.development.ids", "dataset.validation.ids", "dataset.final.ids",
        "dataset.grouping.unit_definition", "dataset.grouping.event_schema_sha256",
        "dataset.grouping.sequence_construction_sha256", "dataset.grouping.boundary_rule_sha256",
        "dataset.grouping.temporal_order_rule_sha256", "dataset.grouping.dependence_cluster_rule_sha256",
        "dataset.grouping.split_exclusivity_evidence_sha256",
        "dataset.checksums", "dataset.label_arbiter.name", "dataset.label_arbiter.method",
        "dataset.label_arbiter.isolated_from_decision_system",
        "dataset.label_arbiter.separation_evidence_sha256", "splits.random_seeds",
        "execution.order_seed", "execution.ordering_rule", "execution.deadline_seconds",
        "execution.exclusion_rules", "execution.exclusion_log_location",
        "competitor.selected_on_validation", "competitor.validation_summary_sha256",
        "competitor.validation_metrics", "competitor.tie_breaker",
        "criteria.minimum_effect_pp", "criteria.one_sided_alpha", "criteria.fpr_upper_99",
        "criteria.fnr_upper_99", "criteria.error_deterioration_pp",
        "budget.unit", "budget.per_session_caps", "arms", "statistics.implementation",
        "statistics.version", "statistics.mcnemar_method", "statistics.bootstrap_method",
        "statistics.bootstrap_replicates", "statistics.bootstrap_seed",
        "otel.version", "otel.image_digest", "otel.receiver_config_sha256",
        "otel.processor_config_sha256", "otel.exporter_config_sha256",
        "otel.decision_recipient", "otel.decision_recipient_config_sha256",
        "freeze.frozen_at_utc", "freeze.operator", "freeze.manifest_sha256",
    )
    for key in required:
        value = _path(m, key)
        if not _present(value):
            errors.append(f"missing:{key}")

    if m.get("schema_version") != 1:
        errors.append("schema_version_must_equal_1")
    if _path(m, "protocol.version") != PROTOCOL_VERSION:
        errors.append("protocol_version_must_equal_0.3")

    for key in ("protocol.sha256", "source.tree_sha256",
                "dataset.grouping.event_schema_sha256", "dataset.grouping.sequence_construction_sha256",
                "dataset.grouping.boundary_rule_sha256", "dataset.grouping.temporal_order_rule_sha256",
                "dataset.grouping.dependence_cluster_rule_sha256",
                "dataset.grouping.split_exclusivity_evidence_sha256",
                "dataset.label_arbiter.separation_evidence_sha256",
                "competitor.validation_summary_sha256", "otel.receiver_config_sha256",
                "otel.processor_config_sha256", "otel.exporter_config_sha256",
                "otel.decision_recipient_config_sha256", "freeze.manifest_sha256"):
        value = _path(m, key)
        if _present(value) and (not isinstance(value, str) or not SHA256.fullmatch(value)):
            errors.append(f"invalid_sha256:{key}")

    for split in ("development", "validation", "final"):
        ids = _path(m, f"dataset.{split}.ids")
        if _present(ids) and (not isinstance(ids, list) or not ids or any(not isinstance(x, str) or not x.strip() for x in ids)):
            errors.append(f"invalid_session_ids:{split}")
    split_ids = {name: _path(m, f"dataset.{name}.ids") for name in ("development", "validation", "final")}
    for name, ids in split_ids.items():
        if isinstance(ids, list) and len(ids) != len(set(ids)):
            errors.append(f"duplicate_session_ids:{name}")
    valid_lists = [ids for ids in split_ids.values() if isinstance(ids, list)]
    overlaps = (set(valid_lists[0]) & set(valid_lists[1])
                or set(valid_lists[0]) & set(valid_lists[2])
                or set(valid_lists[1]) & set(valid_lists[2])) if len(valid_lists) == 3 else False
    if overlaps:
        errors.append("session_splits_overlap")
    final_ids = split_ids["final"]
    if isinstance(final_ids, list) and len(final_ids) < 400:
        errors.append("final_holdout_requires_at_least_400_session_ids")
    checksums = _path(m, "dataset.checksums")
    if isinstance(checksums, dict):
        all_ids = set().union(*(set(ids) for ids in split_ids.values() if isinstance(ids, list)))
        if set(checksums) != all_ids:
            errors.append("dataset_checksums_must_cover_exactly_all_session_ids")
        for session_id, digest in checksums.items():
            if not isinstance(digest, str) or not SHA256.fullmatch(digest):
                errors.append(f"invalid_session_sha256:{session_id}")
    elif _present(checksums):
        errors.append("dataset_checksums_must_be_session_id_to_sha256_object")

    arms = m.get("arms")
    if isinstance(arms, dict):
        if set(arms) != set(ARMS):
            errors.append("arms_must_match_preregistered_four_arm_set")
        for arm in ARMS:
            spec = arms.get(arm)
            if not isinstance(spec, dict):
                errors.append(f"missing_arm:{arm}")
                continue
            for field in ("repository", "commit", "entrypoint", "config_sha256", "image_digest",
                          "input_grouping_sha256"):
                value = spec.get(field)
                if not _present(value):
                    errors.append(f"missing:arms.{arm}.{field}")
                elif field in ("config_sha256", "image_digest", "input_grouping_sha256"):
                    pattern = SHA256 if field == "config_sha256" else re.compile(r"^sha256:[0-9a-f]{64}$")
                    if field == "input_grouping_sha256":
                        pattern = SHA256
                    if not isinstance(value, str) or not pattern.fullmatch(value):
                        errors.append(f"invalid_digest:arms.{arm}.{field}")
            expected_grouping = _path(m, "dataset.grouping.sequence_construction_sha256")
            if _present(spec.get("input_grouping_sha256")) and spec.get("input_grouping_sha256") != expected_grouping:
                errors.append(f"arm_input_grouping_mismatch:{arm}")
    elif _present(arms):
        errors.append("arms_must_be_object")

    budget = _path(m, "budget.per_session_caps")
    if isinstance(budget, dict):
        if set(budget) != set(BUDGET_KEYS):
            errors.append("budget_caps_must_cover_exact_required_vector")
        for key in BUDGET_KEYS:
            value = budget.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                errors.append(f"budget_cap_must_be_positive_number:{key}")
    elif _present(budget):
        errors.append("budget_caps_must_be_object")

    competitor = _path(m, "competitor.selected_on_validation")
    if _present(competitor) and competitor not in ("grouped_planner", "otel_full_path"):
        errors.append("competitor_must_be_strongest_validation_baseline")
    validation_metrics = _path(m, "competitor.validation_metrics")
    if isinstance(validation_metrics, dict):
        if set(validation_metrics) != {"grouped_planner", "otel_full_path"}:
            errors.append("validation_metrics_must_cover_both_competitor_candidates")
        eligible = []
        for arm in ("grouped_planner", "otel_full_path"):
            row = validation_metrics.get(arm)
            if not isinstance(row, dict):
                errors.append(f"missing_validation_metrics:{arm}")
                continue
            score = row.get("correct_resolution_share")
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 1:
                errors.append(f"invalid_validation_score:{arm}")
                continue
            if row.get("budget_pass") is True and row.get("error_limits_pass") is True:
                eligible.append((score, arm))
        if eligible and competitor in ("grouped_planner", "otel_full_path"):
            expected = sorted(eligible, key=lambda x: (-x[0], x[1]))[0][1]
            if competitor != expected:
                errors.append("competitor_is_not_best_eligible_validation_baseline")
        elif isinstance(validation_metrics, dict) and not eligible:
            errors.append("no_validation_baseline_meets_budget_and_error_limits")
    elif _present(validation_metrics):
        errors.append("validation_metrics_must_be_object")
    criteria = _path(m, "criteria")
    expected_criteria = {"minimum_effect_pp": 10, "one_sided_alpha": 0.01,
                         "fpr_upper_99": 0.03, "fnr_upper_99": 0.10,
                         "error_deterioration_pp": 0.01}
    if isinstance(criteria, dict):
        for key, expected in expected_criteria.items():
            if criteria.get(key) != expected:
                errors.append(f"preregistered_criterion_mismatch:{key}")
    elif _present(criteria):
        errors.append("criteria_must_be_object")
    if _path(m, "statistics.bootstrap_replicates") != 50000:
        errors.append("bootstrap_replicates_must_equal_50000")
    if _path(m, "statistics.bootstrap_method") != "clustered_BCa_session_level":
        errors.append("bootstrap_method_must_be_clustered_BCa_session_level")

    image = _path(m, "otel.image_digest")
    if _present(image) and (not isinstance(image, str) or not OTEL_IMAGE.fullmatch(image)):
        errors.append("otel_image_must_be_pinned_by_sha256_digest")
    if _path(m, "dataset.label_arbiter.isolated_from_decision_system") is not True:
        errors.append("independent_label_arbiter_is_not_attested")

    manifest_hash = _path(m, "freeze.manifest_sha256")
    if _present(manifest_hash) and SHA256.fullmatch(str(manifest_hash)):
        payload = json.loads(json.dumps(m))
        payload.get("freeze", {}).pop("manifest_sha256", None)
        actual = hashlib.sha256((json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")).hexdigest()
        if manifest_hash != actual:
            errors.append("manifest_sha256_mismatch")
    return sorted(set(errors))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args(argv)
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"INVALID_INPUT:{type(exc).__name__}", file=sys.stderr)
        return 2
    if not isinstance(manifest, dict):
        print("INVALID_INPUT:top_level_must_be_object", file=sys.stderr)
        return 2
    errors = validate_manifest(manifest)
    if errors:
        print(json.dumps({"status": "BLOCKED", "blockers": errors}, ensure_ascii=False))
        return 1
    print(json.dumps({"status": "STRUCTURALLY_READY", "note": "Does not certify independence, blinding, or scientific validity."}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
