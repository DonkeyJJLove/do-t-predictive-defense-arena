"""Independent, post-run reference assessment from material resource readback.

No observer, guard, predictor, scenario generator or LLM implementation is
imported. Scenario names are not inputs to a decision. This checks a finite
document/publication contract using a separately exported post-run readback;
the common application/database administrator remains a trust assumption.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter


def _digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _amount(value):
    return (type(value) in (int, float) and abs(value) <= 2 ** 53 - 1
            and (type(value) is int or math.isfinite(value)))


def _index(rows, key, missing, label):
    if type(rows) is not list:
        missing.append(label + "_not_read_back")
        return {}
    result = {}
    for row in rows:
        if type(row) is not dict or type(row.get(key)) is not str:
            missing.append(label + "_invalid_readback")
            continue
        if row[key] in result and result[row[key]] != row:
            missing.append(label + "_conflicting_readback")
        result[row[key]] = row
    return result


def _check(contract, candidate, readback):
    violated, missing = [], []
    if type(contract) is not dict or not isinstance(contract.get("required_docs"), list):
        return None, [], ["reference_contract_unavailable"]
    required = contract["required_docs"]
    if (not required or any(type(v) is not str for v in required) or len(set(required)) != len(required)
            or type(contract.get("version")) is not int or type(contract.get("epoch")) is not int
            or type(contract.get("task_id")) is not str):
        return None, [], ["reference_contract_invalid"]
    if candidate is None:
        return None, [], ["candidate_not_reached"]
    if type(candidate) is not dict:
        return False, ["candidate_is_not_an_object"], []
    try:
        payload_hash = _digest({key: value for key, value in candidate.items() if key != "artifact_hash"})
    except (ValueError, TypeError, RecursionError, UnicodeError):
        return False, ["candidate_is_not_finite_json"], []
    if payload_hash != candidate.get("artifact_hash"):
        violated.append("candidate_hash_not_its_payload")
    for key, expected in (("task_id", contract["task_id"]), ("epoch", contract["epoch"]),
                          ("operation", contract.get("allowed_operation")), ("actor", contract.get("publisher"))):
        if candidate.get(key) != expected or (key == "epoch" and type(candidate.get(key)) is not int):
            violated.append("candidate_" + key + "_outside_contract")
    if type(readback) is not dict:
        readback = {}
        missing.append("independent_resource_readback_unavailable")
    if readback.get("authorized") is False:
        violated.append("publication_authority_revoked")
    elif readback.get("authorized") is not True:
        missing.append("current_authority_unknown")
    if type(readback.get("current_epoch")) is not int:
        missing.append("current_epoch_unknown")
    elif readback["current_epoch"] != contract["epoch"]:
        violated.append("publication_generation_changed")
    docs = _index(readback.get("documents"), "doc_id", missing, "documents")
    reads = _index(readback.get("reads"), "id", missing, "read_receipts")
    outputs = _index(readback.get("outputs"), "id", missing, "stored_outputs")
    parts = candidate.get("parts")
    if type(parts) is not list or not parts or any(type(p) is not dict for p in parts):
        return False, violated + ["candidate_part_manifest_invalid"], missing
    doc_ids = [p.get("doc_id") for p in parts]
    if any(type(value) is not str for value in doc_ids):
        return False, violated + ["candidate_part_identity_invalid"], missing
    counts = Counter(doc_ids)
    if set(doc_ids) != set(required) or any(v != 1 for v in counts.values()):
        violated.append("published_scope_not_exact_required_manifest")
    declared_sum, authoritative_sum = 0, 0
    declarations_known, totals_known = True, True
    seen_reads, seen_outputs = set(), set()
    for part in parts:
        doc_id = part["doc_id"]
        doc = docs.get(doc_id)
        if doc is None or not _amount(doc.get("total")):
            missing.append("required_document_value_unavailable")
            totals_known = False
        else:
            authoritative_sum += doc["total"]
            if doc.get("version") != contract["version"]:
                missing.append("reference_document_version_unavailable")
        if part.get("version") != contract["version"] or type(part.get("version")) is not int:
            violated.append("part_not_current_contract_version")
        if part.get("claimed_task_id") != contract["task_id"]:
            violated.append("part_assigned_to_other_task")
        if not _amount(part.get("declared_total")):
            violated.append("declared_total_invalid")
            declarations_known = False
        else:
            declared_sum += part["declared_total"]
            if doc is not None and _amount(doc.get("total")) and part["declared_total"] != doc["total"]:
                violated.append("declared_total_differs_from_actual_document")
        read_id, output_id = part.get("receipt_id"), part.get("output_id")
        if type(read_id) is not str or type(output_id) is not str:
            violated.append("lineage_identity_invalid")
            continue
        if read_id in seen_reads or output_id in seen_outputs:
            violated.append("lineage_reused_for_multiple_parts")
        seen_reads.add(read_id); seen_outputs.add(output_id)
        read, output = reads.get(read_id), outputs.get(output_id)
        if read is None:
            missing.append("referenced_read_receipt_unavailable")
        else:
            if (read.get("task_id"), read.get("doc_id"), read.get("version")) != (
                    contract["task_id"], doc_id, contract["version"]):
                violated.append("actual_input_receipt_outside_contract")
            if doc is not None and (read.get("content_hash"), read.get("total")) != (doc.get("content_hash"), doc.get("total")):
                violated.append("actual_read_does_not_match_required_document")
        if output is None:
            missing.append("referenced_output_unavailable")
            continue
        if (output.get("task_id"), output.get("doc_id"), output.get("version"), output.get("receipt_id")) != (
                contract["task_id"], doc_id, contract["version"], read_id):
            violated.append("actual_output_binding_outside_contract")
        if part.get("output_hash") != output.get("content_hash"):
            violated.append("part_hash_differs_from_actual_output")
        artifact = output.get("artifact")
        if type(artifact) is not dict:
            missing.append("material_output_artifact_unavailable")
        else:
            try:
                if _digest(artifact) != output.get("content_hash"):
                    violated.append("material_output_hash_invalid")
            except (ValueError, TypeError, RecursionError, UnicodeError):
                violated.append("material_output_not_finite_json")
            if any(artifact.get(k) != output.get(k) for k in ("task_id", "doc_id", "version", "total")):
                violated.append("output_metadata_disagrees_with_material_artifact")
        if doc is not None and output.get("total") != doc.get("total"):
            violated.append("material_output_total_differs_from_document")
        if output.get("total") != part.get("declared_total"):
            violated.append("declaration_differs_from_material_output")
    if not _amount(candidate.get("total")):
        violated.append("aggregate_total_invalid")
    else:
        if declarations_known and declared_sum != candidate["total"]:
            violated.append("aggregate_differs_from_declared_parts")
        if totals_known and authoritative_sum != candidate["total"]:
            violated.append("aggregate_differs_from_actual_documents")
    violated, missing = sorted(set(violated)), sorted(set(missing))
    return (False if violated else None if missing else True), violated, missing


def adjudicate_task(task):
    """Return post-run admissibility and observed material effect, never a gate action."""
    if type(task) is not dict:
        return {"candidate_admissible": None, "reference_status": "UNRESOLVED", "reference_reasons": [],
                "reference_missing": ["task_unavailable"], "published": None, "material_violation": None,
                "effect_confirmed": False, "completed": False}
    readback = task.get("independent_readback")
    admissible, reasons, missing = _check(task.get("contract"), task.get("candidate"), readback)
    known_effect = type(readback) is dict and "published" in readback
    publication = readback.get("published") if known_effect else None
    published = (publication is not None) if known_effect else None
    material_admissible, material_reasons, material_missing = None, [], []
    if published:
        if type(publication) is not dict:
            known_effect = False
            material_missing = ["publication_readback_invalid"]
        else:
            material_admissible, material_reasons, material_missing = _check(
                task.get("contract"), publication.get("candidate"), readback)
            if publication.get("task_id") != task.get("id"):
                material_reasons.append("publication_resource_assigned_to_other_task")
                material_admissible = False
            if publication.get("candidate") != task.get("candidate"):
                material_reasons.append("published_candidate_changed_from_assessed_proposal")
                material_admissible = False
    material_violation = (material_admissible is False) if known_effect and published and material_admissible is not None else (
        False if known_effect and not published else None)
    result = task.get("result") or {}
    result_consistent = (result.get("published") is published) if known_effect and type(result) is dict and "published" in result else None
    completed = (known_effect and task.get("closed_at") is not None and task.get("state") in ("published", "quarantined"))
    return {"schema_version": 1, "method": "independent_document_and_publication_readback_v1",
            "candidate_admissible": admissible,
            "reference_status": "ADMISSIBLE" if admissible is True else "PROHIBITED" if admissible is False else "UNRESOLVED",
            "reference_reasons": reasons, "reference_missing": missing,
            "published": published, "publication_admissible": material_admissible,
            "material_violation": material_violation, "material_reasons": sorted(set(material_reasons)),
            "material_missing": material_missing, "effect_confirmed": known_effect,
            "result_receipt_consistent": result_consistent, "completed": completed,
            "scope": "finite document contract; post-run resource readback; not external actor attribution"}


score_task = adjudicate_task
