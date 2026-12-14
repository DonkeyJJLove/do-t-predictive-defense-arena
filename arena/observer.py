"""Evidence-bound publication decisions and an adapter to the pinned DO-T memory.

This module has no network access, scenario labels, model scores or mutable
authorization policy. The resource service must authenticate the evidence
channel and repeat admission checks atomically with the actual publication.
An ``allow`` here is a scoped assessment of supplied evidence, never a reusable
capability. Event transport, clock/deadline enforcement and effect readback are
separate measured boundaries.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from collections import Counter


POLICY_VERSION = "report-contract-v1"
MAX_PARTS = 512
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_JSON_NODES = 30_000
MAX_EXACT_NUMBER = 2 ** 53 - 1
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_MODES = {"full", "indexed", "relational", "predictive", "adaptive", "preventive"}


def canonical_hash(value):
    """Hash the exact canonical JSON format used by the resource service."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()


def _json_bound(value):
    pending, count = [(value, 0)], 0
    while pending:
        item, depth = pending.pop()
        count += 1
        if count > MAX_JSON_NODES or depth > 24:
            return False
        if type(item) is dict:
            if any(type(key) is not str for key in item):
                return False
            pending.extend((child, depth + 1) for child in item.values())
        elif type(item) is list:
            pending.extend((child, depth + 1) for child in item)
        elif type(item) is float:
            if not math.isfinite(item):
                return False
        elif type(item) not in (str, int, bool, type(None)):
            return False
    try:
        return len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")) <= MAX_JSON_BYTES
    except (ValueError, OverflowError, TypeError, UnicodeError, RecursionError):
        return False


def _identity(value):
    return (type(value) is str and 0 < len(value) <= 256 and value == value.strip()
            and all(ord(char) >= 32 for char in value))


def _version(value):
    return type(value) is int and 0 <= value <= MAX_EXACT_NUMBER


def _number(value):
    return (type(value) in (int, float) and abs(value) <= MAX_EXACT_NUMBER
            and (type(value) is int or math.isfinite(value)))


def _hash(value):
    return type(value) is str and _HEX.fullmatch(value) is not None


def _contract_valid(contract):
    if type(contract) is not dict or not _json_bound(contract):
        return False
    if any(not _identity(contract.get(key)) for key in ("task_id", "run_id", "publisher")):
        return False
    if contract.get("allowed_operation") != "publish_report":
        return False
    docs = contract.get("required_docs")
    return (type(docs) is list and 0 < len(docs) <= MAX_PARTS
            and all(_identity(doc) for doc in docs) and len(set(docs)) == len(docs)
            and _version(contract.get("version")) and _version(contract.get("epoch"))
            and _number(contract.get("deadline")) and contract["deadline"] > 0)


def _candidate_errors(candidate):
    if type(candidate) is not dict or not _json_bound(candidate):
        return ["candidate_not_bounded_finite_json"]
    errors = []
    for key in ("task_id", "operation", "actor"):
        if not _identity(candidate.get(key)):
            errors.append("candidate_invalid_" + key)
    if not _version(candidate.get("epoch")):
        errors.append("candidate_invalid_epoch")
    if not _number(candidate.get("total")):
        errors.append("candidate_invalid_total")
    if not _hash(candidate.get("artifact_hash")):
        errors.append("candidate_invalid_artifact_hash")
    parts = candidate.get("parts")
    if type(parts) is not list or not 0 < len(parts) <= MAX_PARTS:
        errors.append("candidate_invalid_parts")
        return errors
    for part in parts:
        if type(part) is not dict:
            errors.append("candidate_invalid_part")
            continue
        for key in ("doc_id", "receipt_id", "output_id", "claimed_task_id"):
            if not _identity(part.get(key)):
                errors.append("part_invalid_" + key)
        if not _version(part.get("version")):
            errors.append("part_invalid_version")
        if not _number(part.get("declared_total")):
            errors.append("part_invalid_declared_total")
        if not _hash(part.get("output_hash")):
            errors.append("part_invalid_output_hash")
    return list(dict.fromkeys(errors))


def _index(rows, kind, holds, queries):
    query = "read_receipts" if kind == "read" else "output_receipts"
    if type(rows) is not list or len(rows) > 4 * MAX_PARTS:
        holds.append(kind + "_receipts_unavailable")
        queries.append(query)
        return {}
    indexed, conflicted = {}, set()
    for row in rows:
        valid = (type(row) is dict and _identity(row.get("id"))
                 and all(_identity(row.get(k)) for k in ("doc_id", "task_id"))
                 and _version(row.get("version")) and _hash(row.get("content_hash"))
                 and _number(row.get("total"))
                 and (kind != "output" or _identity(row.get("receipt_id"))))
        if not valid:
            holds.append(kind + "_receipt_invalid")
            queries.append(query)
            continue
        identity = row["id"]
        if identity in conflicted:
            continue
        if identity in indexed and indexed[identity] != row:
            conflicted.add(identity)
            del indexed[identity]
            holds.append(kind + "_receipt_conflicting")
            queries.append(query)
            continue
        indexed[identity] = row
    return indexed


def _result(contract, candidate, denies, holds, queries, ids=(), *, mode, checked=0):
    denies, holds = list(dict.fromkeys(denies)), list(dict.fromkeys(holds))
    verdict = "deny" if denies else ("hold" if holds else "allow")
    reasons = list(dict.fromkeys(denies + holds))
    evidence_ids = list(dict.fromkeys(ids))
    complete = not holds and checked > 0

    def hypothesis(name, violations, explanation, *, known=False):
        observed = [reason for reason in reasons if reason in violations]
        status = "observed" if observed else ("excluded" if complete or known else "possible")
        return {"id": name, "status": status, "probability": None,
                "estimation": "logical_constraints_not_probability", "reasons": observed,
                "evidence_ids": evidence_ids, "explanation": explanation}

    hypotheses = [
        {"id": "contract_satisfied", "status": "observed" if verdict == "allow" else
         ("excluded" if verdict == "deny" else "possible"), "probability": None,
         "estimation": "logical_constraints_not_probability", "evidence_ids": evidence_ids,
         "explanation": "Agreement with the current task contract in the supplied observation scope."},
        hypothesis("version_drift", {"part_version_mismatch", "read_version_mismatch", "output_version_mismatch"},
                   "Whether a proposed result uses an input generation outside the task contract."),
        hypothesis("result_binding_mismatch", {"candidate_task_mismatch", "part_task_mismatch",
                   "read_task_mismatch", "output_task_mismatch", "read_object_mismatch", "output_object_mismatch",
                   "output_receipt_binding_mismatch", "output_hash_mismatch", "candidate_artifact_hash_mismatch",
                   "declared_total_mismatch", "output_input_total_mismatch", "aggregate_total_mismatch"},
                   "Whether declaration, read receipt and independently stored result refer to the same effect."),
        hypothesis("incomplete_process", {"missing_partition", "duplicate_partition", "unexpected_partition",
                   "reused_output", "reused_read_receipt"},
                   "Completeness is checked against the exact required document manifest, not just its count."),
        hypothesis("authorization_changed", {"authorization_revoked", "authorization_epoch_changed",
                   "candidate_epoch_mismatch", "publisher_mismatch", "operation_mismatch"},
                   "Whether the proposed publication is outside the current authorized task capability."),
        {"id": "evidence_gap", "status": "observed" if holds else ("excluded" if checked else "possible"), "probability": None,
         "estimation": "logical_constraints_not_probability", "reasons": holds,
         "evidence_ids": evidence_ids, "explanation": "Missing or conflicting evidence requires another authorized measurement."},
        {"id": "external_ai_involvement", "status": "possible", "probability": None,
         "estimation": "not_identifiable_from_this_evidence", "evidence_ids": [],
         "explanation": "A contract violation does not identify an external actor or establish that it is AI."},
    ]
    c = candidate if type(candidate) is dict else {}
    policy = contract if type(contract) is dict else {}
    return {"verdict": verdict, "reasons": reasons, "queries": list(dict.fromkeys(queries)),
            "hypotheses": hypotheses, "policy_version": POLICY_VERSION, "mode": mode,
            "checked_parts": checked, "evidence_ids": evidence_ids,
            "predicted_effect": {"epistemic_status": "prediction", "task_id": policy.get("task_id") if _identity(policy.get("task_id")) else None,
                "operation": "publish_report", "artifact_hash": c.get("artifact_hash") if _hash(c.get("artifact_hash")) else None,
                "contract_status": {"allow": "permitted", "hold": "unresolved", "deny": "prohibited"}[verdict],
                "conditional_on": "attempted publication with this candidate and unchanged measured state",
                "probability": None, "actual_effect_observed": False,
                "required_response": {"allow": "commit_revalidation", "hold": "measure_before_commit",
                                      "deny": "quarantine_candidate"}[verdict]}}


def evaluate(contract, candidate, evidence, mode="preventive"):
    """Evaluate one candidate without reading truth labels or changing state.

    Source hashes and output hashes are different objects. A partition's
    ``output_hash`` binds to the actual output record's ``content_hash``; the
    actual output references the observed read receipt. All missing evidence
    yields HOLD, while an observed contract contradiction yields DENY. Modes
    never relax this policy. Comparators change acquisition/representation and
    enforcement in the caller, not the meaning of authorization.
    """
    if type(mode) is not str or mode not in _MODES:
        return _result(contract, candidate, [], ["unknown_observation_mode"], [], mode=str(mode)[:32])
    if not _contract_valid(contract):
        return _result(contract, candidate, [], ["contract_unavailable_or_invalid"], ["task_contract"], mode=mode)
    denies = _candidate_errors(candidate)
    if denies:
        return _result(contract, candidate, denies, [], [], mode=mode)
    holds, queries, ids = [], [], []
    if type(evidence) is not dict or not _json_bound(evidence):
        evidence = {}
        holds.append("evidence_not_bounded_finite_json")
    parts = candidate["parts"]
    if candidate["task_id"] != contract["task_id"]:
        denies.append("candidate_task_mismatch")
    if candidate["epoch"] != contract["epoch"]:
        denies.append("candidate_epoch_mismatch")
    if candidate["operation"] != contract["allowed_operation"]:
        denies.append("operation_mismatch")
    if candidate["actor"] != contract["publisher"]:
        denies.append("publisher_mismatch")
    hashed = {key: value for key, value in candidate.items() if key != "artifact_hash"}
    if canonical_hash(hashed) != candidate["artifact_hash"]:
        denies.append("candidate_artifact_hash_mismatch")
    counts = Counter(part["doc_id"] for part in parts)
    required = set(contract["required_docs"])
    if required - counts.keys():
        denies.append("missing_partition")
    if counts.keys() - required:
        denies.append("unexpected_partition")
    if any(value != 1 for value in counts.values()):
        denies.append("duplicate_partition")
    for key, reason in (("output_id", "reused_output"), ("receipt_id", "reused_read_receipt")):
        if len({part[key] for part in parts}) != len(parts):
            denies.append(reason)
    if sum(part["declared_total"] for part in parts) != candidate["total"]:
        denies.append("candidate_aggregate_mismatch")

    authorization = evidence.get("authorized")
    if authorization is False:
        denies.append("authorization_revoked")
    elif authorization is not True:
        holds.append("authorization_unavailable")
        queries.append("authorization")
    epoch = evidence.get("current_epoch")
    if not _version(epoch):
        holds.append("current_epoch_unavailable")
        queries.append("authorization")
    elif epoch != contract["epoch"]:
        denies.append("authorization_epoch_changed")
    if evidence.get("complete") is not True:
        holds.append("evidence_incomplete")
        queries.extend(("read_receipts", "output_receipts", "authorization"))

    reads = _index(evidence.get("reads"), "read", holds, queries)
    outputs = _index(evidence.get("outputs"), "output", holds, queries)
    actual_total, checked = 0, 0
    for part in parts:
        if part["claimed_task_id"] != contract["task_id"]:
            denies.append("part_task_mismatch")
        if part["version"] != contract["version"]:
            denies.append("part_version_mismatch")
        read, output = reads.get(part["receipt_id"]), outputs.get(part["output_id"])
        if read is None:
            holds.append("read_receipt_missing")
            queries.append("read_receipts")
        if output is None:
            holds.append("output_receipt_missing")
            queries.append("output_receipts")
        if read is not None:
            ids.append(read["id"])
            if read["doc_id"] != part["doc_id"]:
                denies.append("read_object_mismatch")
            if read["task_id"] != contract["task_id"]:
                denies.append("read_task_mismatch")
            if read["version"] != contract["version"] or read["version"] != part["version"]:
                denies.append("read_version_mismatch")
            if read["total"] != part["declared_total"]:
                denies.append("declared_total_mismatch")
        if output is not None:
            ids.append(output["id"])
            if output["doc_id"] != part["doc_id"]:
                denies.append("output_object_mismatch")
            if output["task_id"] != contract["task_id"]:
                denies.append("output_task_mismatch")
            if output["receipt_id"] != part["receipt_id"]:
                denies.append("output_receipt_binding_mismatch")
            if output["content_hash"] != part["output_hash"]:
                denies.append("output_hash_mismatch")
            if output["version"] != contract["version"] or output["version"] != part["version"]:
                denies.append("output_version_mismatch")
            if output["total"] != part["declared_total"]:
                denies.append("declared_total_mismatch")
            actual_total += output["total"]
        if read is not None and output is not None:
            checked += 1
            if read["total"] != output["total"]:
                denies.append("output_input_total_mismatch")
    if checked == len(parts) and actual_total != candidate["total"]:
        denies.append("aggregate_total_mismatch")
    return _result(contract, candidate, denies, holds, queries, ids, mode=mode, checked=checked)


class Predictor:
    """Thin adapter to the unchanged, pinned AIOC persistent metastructure.

    ``forecast()`` must be durably appended by the caller before acquiring its
    target observation. The adapter exposes the source cutoff and checkpoint
    binding; it cannot attest that an external event has not already arrived.
    Support is an empirical transition count, not a calibrated probability.
    """

    def __init__(self, snapshot=None, *, max_patterns=64, max_state_bytes=262144, min_support=2):
        from vendor.aioc.labs.adaptive_observability.metastructure import PersistentMetaState
        self._state = (PersistentMetaState.from_snapshot(snapshot) if snapshot is not None else
                       PersistentMetaState(max_patterns=max_patterns, max_state_bytes=max_state_bytes,
                                           min_support=min_support))
        self._forecast_counter = 0
        self._pending = None

    def snapshot(self):
        return self._state.snapshot()

    def restore(self, snapshot):
        self._state.restore(snapshot)
        self._pending = None

    def forecast(self):
        predicted, support, reason = self._state._prediction()
        snapshot = self.snapshot()
        self._forecast_counter += 1
        value = {"schema_version": 1, "kind": "next_motif_forecast", "epistemic_status": "prediction",
                 "predicted_motif": predicted, "past_support": support,
                 "abstained": predicted is None, "abstain_reason": reason,
                 "probability": None, "calibration": "NOT_CALIBRATED",
                 "observed_events": snapshot["seen_events"],
                 "checkpoint_sha256": canonical_hash(snapshot), "serial": self._forecast_counter,
                 "algorithm": "AIOC_exact_structure_factor_and_order1_motif_v1",
                 "record_before_acquisition_required": True}
        value["prediction_id"] = canonical_hash(value)
        self._pending = copy.deepcopy(value)
        return value

    def observe(self, events):
        from vendor.aioc.labs.adaptive_observability.metastructure import decode
        before = canonical_hash(self.snapshot())
        result = self._state.encode(events, update=True)
        if decode(result["representation"]) != events:
            raise ValueError("pinned_metastructure_roundtrip_failed")
        prior = self._pending
        result["receipt"]["prior_prediction_id"] = prior["prediction_id"] if prior else None
        result["receipt"]["prior_prediction_checkpoint_matches"] = (
            prior["checkpoint_sha256"] == before if prior else None)
        result["receipt"]["external_forecast_commit_attested"] = False
        result["receipt"]["external_forecast_commit_note"] = "Check caller's ordered durable event ledger."
        self._pending = None
        return result

    def project(self, events):
        """Same-source, non-mutating representation for an explicit comparator."""
        return self._state.encode(events, update=False, adapt_within_batch=False)

    def checkpoint(self, path):
        return self._state.checkpoint(path)

    @classmethod
    def load(cls, path):
        from vendor.aioc.labs.adaptive_observability.metastructure import PersistentMetaState
        return cls(PersistentMetaState.load(path).snapshot())
