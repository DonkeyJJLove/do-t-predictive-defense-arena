"""Opt-in observation reuse certified by the local SQLite state, not a model.

Both instrumented arms install the same persistent ordinary triggers and pay
the same certificate/scope checks. Every objects INSERT/UPDATE/DELETE advances
a global revision, including unrelated categories. This deliberately covers
REPLACE's implicit deletion even with recursive_triggers disabled. Revisions
and source writes commit or roll back together.

A cache entry contains the exact bytes of a completed, full-query acquisition,
including missing or duplicate observations. evidence.complete means visibility,
not logical completeness. A matching certificate proves only unchanged local
authoritative state; it proves neither original-query completeness, external
truth nor policy correctness. Every reuse produces a distinct, explicitly
labeled receipt with the original acquisition's identity/hash and cutoff.

Certificate, task/candidate/query scope, time bounds and new receipt are checked
inside one BEGIN IMMEDIATE. SQLite backup restores are additionally separated
by schema/data versions; connection rebinding, file replacement and in-memory
deserialization fail closed. Arbitrary privileged modification of SQLite's
schema/version internals is outside this application-owned database contract.
Restart always starts with an empty cache. The original World, Store, and
atomic commit guard are not modified; commit/stop only gain cache cleanup.
Restore may discard an earlier journal branch. Export retains the process
ledger and marks missing receipt bindings; such history is not qualification-
eligible without a fresh adapter/run, even when current value reads are correct.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import time
import uuid

from .common import APIError, canonical, digest
from .world import World

SCHEMA = "arena.certified-observation/v1"
FULL_QUERIES = ("read_receipts", "output_receipts", "authorization")
TABLE = "certified_observation_revision"
TABLE_SQL = f"""CREATE TABLE {TABLE} (
 singleton INTEGER PRIMARY KEY CHECK(singleton=1),
 instance_id TEXT NOT NULL, generation_id TEXT NOT NULL,
 revision INTEGER NOT NULL CHECK(typeof(revision)='integer' AND revision>=0))"""
TRIGGERS = {}
for _operation in ("INSERT", "UPDATE", "DELETE"):
    _name = "certified_objects_" + _operation.lower()
    TRIGGERS[_name] = f"""CREATE TRIGGER {_name} AFTER {_operation} ON objects BEGIN
 SELECT CASE WHEN (SELECT COUNT(*) FROM {TABLE} WHERE singleton=1)!=1
   THEN RAISE(ABORT,'certified_revision_missing') END;
 UPDATE {TABLE} SET revision=revision+1 WHERE singleton=1;
 END"""
TRIGGERS["certified_revision_monotonic"] = f"""CREATE TRIGGER certified_revision_monotonic
 BEFORE UPDATE ON {TABLE} WHEN
 NEW.singleton!=OLD.singleton OR NEW.instance_id!=OLD.instance_id OR
 NEW.generation_id!=OLD.generation_id OR typeof(NEW.revision)!='integer' OR
 OLD.revision>=9223372036854775807 OR NEW.revision!=OLD.revision+1
 BEGIN SELECT RAISE(ABORT,'certified_revision_not_monotonic'); END"""
TRIGGERS["certified_revision_no_delete"] = f"""CREATE TRIGGER certified_revision_no_delete
 BEFORE DELETE ON {TABLE}
 BEGIN SELECT RAISE(ABORT,'certified_revision_delete_forbidden'); END"""
TRIGGERS["certified_revision_no_replace"] = f"""CREATE TRIGGER certified_revision_no_replace
 BEFORE INSERT ON {TABLE} WHEN EXISTS(SELECT 1 FROM {TABLE})
 BEGIN SELECT RAISE(ABORT,'certified_revision_replace_forbidden'); END"""
SCHEMA_SQL = {TABLE: TABLE_SQL, **TRIGGERS}
READ_FIELDS = ("id", "task_id", "doc_id", "version", "content_hash", "total")
OUTPUT_FIELDS = READ_FIELDS + ("receipt_id",)


class CertificateError(RuntimeError):
    """The adapter cannot justify reuse under its database lifecycle contract."""


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _sql_identity(value):
    return " ".join(value.split()).rstrip(";").lower()


def _projected_values(value):
    result = {key: copy.deepcopy(item) for key, item in value.items() if key not in ("reads", "outputs")}
    for role, fields in (("reads", READ_FIELDS), ("outputs", OUTPUT_FIELDS)):
        result[role] = [{key: row[key] for key in fields if key in row} for row in value[role]]
    return result


@dataclass(frozen=True)
class _Entry:
    scope: bytes
    certificate: bytes
    measurement: bytes
    base_receipt: bytes
    run_id: str
    retained_rows: int
    task_id: str
    queries: tuple
    candidate_hash: str
    deadline: float
    visible_at: float
    scope_sha256: str
    values_sha256: str
    projected_values_sha256: str


class CertifiedWorld(World):
    def __init__(self, path, conditional_reuse=False, *, cache_limit=64, ledger_limit=8192):
        if type(conditional_reuse) is not bool:
            raise ValueError("conditional_reuse_boolean_required")
        if type(cache_limit) is not int or not 1 <= cache_limit <= 4096:
            raise ValueError("bounded_cache_limit_required")
        if type(ledger_limit) is not int or not 1 <= ledger_limit <= 65536:
            raise ValueError("bounded_ledger_limit_required")
        if str(path) == ":memory:":
            raise ValueError("file_backed_store_required")
        super().__init__(path)
        self.conditional_reuse = conditional_reuse
        self.cache_limit, self.ledger_limit = cache_limit, ledger_limit
        self.adapter_instance_id = uuid.uuid4().hex
        self._database = self.store.db
        self._path = str(Path(path).resolve())
        self._file_identity = self._stat_identity()
        self._cache, self._ledger = OrderedDict(), []
        self._failed_acquisitions = self._released_entries = self._evicted_entries = 0
        self._known_schema_version = None
        cpu, wall = time.process_time_ns(), time.perf_counter_ns()
        try:
            with self.store.tx():
                rows = self._schema_rows()
                created = not rows
                if created:
                    # executescript would implicitly commit Store.tx.
                    self.store.db.execute(TABLE_SQL)
                    self.store.db.execute(f"INSERT INTO {TABLE} VALUES(1,?,?,0)",
                                          (uuid.uuid4().hex, uuid.uuid4().hex))
                    for statement in TRIGGERS.values():
                        self.store.db.execute(statement)
                self._validate_schema(self._schema_rows())
                certificate = self._read_certificate(None)
                self._known_schema_version = certificate["schema_version"]
        except BaseException:
            self.store.close()
            raise
        self.instrumentation_setup = {"created": created, "ordinary_after_object_triggers": 3,
            "all_object_categories_invalidate": True, "revision_schema_objects": len(SCHEMA_SQL),
            "cpu_ns": time.process_time_ns()-cpu, "wall_ns": time.perf_counter_ns()-wall}

    def _stat_identity(self):
        value = os.stat(self._path)
        return value.st_dev, value.st_ino

    def _check_connection(self, cost):
        cost["filesystem_checks"] += 1
        if self.store.db is not self._database or self._stat_identity() != self._file_identity:
            raise CertificateError("database_connection_or_file_replaced_reopen_required")

    def _schema_rows(self):
        names = tuple(SCHEMA_SQL)
        return self.store.db.execute("SELECT name,sql FROM sqlite_master WHERE name IN (" +
                                     ",".join("?" for _ in names) + ")", names).fetchall()

    @staticmethod
    def _validate_schema(rows):
        actual = {row["name"]: row["sql"] for row in rows}
        if set(actual) != set(SCHEMA_SQL) or any(
                type(actual[name]) is not str or _sql_identity(actual[name]) != _sql_identity(sql)
                for name, sql in SCHEMA_SQL.items()):
            raise CertificateError("revision_schema_missing_or_changed")

    def _read_certificate(self, cost):
        # One SQL statement consumes one persistent row and three PRAGMA rows.
        row = self.store.db.execute(f"""SELECT instance_id,generation_id,revision,
          (SELECT schema_version FROM pragma_schema_version) AS schema_version,
          (SELECT data_version FROM pragma_data_version) AS data_version,
          (SELECT file FROM pragma_database_list WHERE name='main') AS database_file
          FROM {TABLE} WHERE singleton=1""").fetchone()
        if cost is not None:
            cost["metadata_statements"] += 1
            cost["metadata_rows"] += 4 if row is not None else 0
        if row is None or row["database_file"] != self._path:
            raise CertificateError("revision_identity_or_connection_file_missing")
        result = {key: row[key] for key in ("instance_id", "generation_id", "revision", "schema_version", "data_version")}
        if (any(type(result[key]) is not str or not result[key] for key in ("instance_id", "generation_id"))
                or any(type(result[key]) is not int or result[key] < 0 for key in ("revision", "schema_version", "data_version"))):
            raise CertificateError("invalid_revision_certificate")
        if self._known_schema_version is not None and result["schema_version"] != self._known_schema_version:
            rows = self._schema_rows()
            if cost is not None:
                cost["metadata_statements"] += 1
                cost["metadata_rows"] += len(rows)
            self._validate_schema(rows)
            self._known_schema_version = result["schema_version"]
        return result

    def _object(self, category, key, cost):
        cost["source_row_lookups"] += 1
        row = self.store.db.execute("SELECT payload FROM objects WHERE category=? AND key=?", (category, key)).fetchone()
        if row is None:
            cost["source_lookup_misses"] += 1
            return None
        cost["actual_source_rows"] += 1
        if category == "task":
            cost["actual_scope_task_reads"] += 1
        elif category == "read":
            cost["read_receipt_rows"] += 1
        elif category == "output":
            cost["output_receipt_rows"] += 1
        return json.loads(row[0])

    @staticmethod
    def _scope(task, queries):
        candidate = task.get("candidate")
        return {"task_id": task["id"], "run_id": task["run_id"],
                "candidate_hash": candidate.get("artifact_hash") if type(candidate) is dict else None,
                "candidate_payload_sha256": digest(candidate), "task_parts_sha256": digest(task.get("parts")),
                "contract_sha256": digest(task.get("contract")), "proposal_seq": task.get("proposal_seq"),
                "queries": list(queries)}

    @staticmethod
    def _time_and_lifecycle_allow(task, now):
        deadline = task.get("contract", {}).get("deadline")
        visible = task.get("evidence_visible_at", 0)
        return (type(deadline) in (int, float) and math.isfinite(deadline) and now < deadline
                and type(visible) in (int, float) and math.isfinite(visible) and now >= visible
                and task.get("closed_at") is None and task.get("state") == "pending"
                and type(task.get("candidate")) is dict)

    @staticmethod
    def _entry_time_allows(entry, now):
        # These immutable bounds were observed with the entry's certificate.
        # Every change to the task/lifecycle advances the global revision.
        return entry.visible_at <= now < entry.deadline

    def _fresh_values(self, task, queries, now, cost):
        # Identical retrieval/visibility semantics to World.evidence, within
        # this adapter's already-open transaction. No nested super.evidence.
        result = {"reads": [], "outputs": [], "complete": now >= task.get("evidence_visible_at", 0)}
        if "read_receipts" in queries and result["complete"]:
            for part in task["parts"]:
                receipt = self._object("read", part["receipt_id"], cost)
                if receipt:
                    result["reads"].append(receipt)
        if "output_receipts" in queries and result["complete"]:
            for part in task["parts"]:
                output = self._object("output", part["output_id"], cost)
                if output:
                    result["outputs"].append({key: value for key, value in output.items() if key != "artifact"})
        if "authorization" in queries:
            result.update(current_epoch=task["epoch"], authorized=task["authorized"])
            cost["authorization_reads_from_task_row"] += 1
        return result

    def evidence(self, body):
        if type(body) is not dict:
            raise APIError(400, "measurement_body_required")
        queries = body.get("queries", [])
        if (type(queries) is not list or len(queries) > 3 or any(type(q) is not str for q in queries)
                or not set(queries) <= set(FULL_QUERIES)):
            raise APIError(400, "bounded_measurements_required")
        task_id = body.get("task_id", "")
        cpu_start, wall_start = time.process_time_ns(), time.perf_counter_ns()
        cost = {"queries": len(queries), "rows_read": 0, "actual_source_rows": 0,
                "actual_scope_task_reads": 0, "read_receipt_rows": 0, "output_receipt_rows": 0,
                "authorization_reads_from_task_row": 0,
                "source_row_lookups": 0, "source_lookup_misses": 0, "metadata_rows": 0,
                "metadata_statements": 0, "journal_rows": 0, "journal_read_rows": 0,
                "journal_write_rows": 0, "filesystem_checks": 0,
                "full_reads": 0, "cache_hits": 0, "invalidations": 0,
                "reconstruction_cpu_ns": 0, "source_acquisition_cpu_ns": 0,
                "serialization_cpu_ns": 0, "journal_cpu_ns": 0}
        with self.store.lock:
            if len(self._ledger) >= self.ledger_limit:
                raise CertificateError("acquisition_ledger_capacity_reached")
            try:
                with self.store.tx():
                    self._check_connection(cost)
                    certificate = self._read_certificate(cost)
                    certificate_bytes = canonical(certificate)
                    full_query_set = len(queries) == 3 and set(queries) == set(FULL_QUERIES)
                    now = time.time()
                    entry = self._cache.get(task_id)
                    matching = bool(entry and entry.task_id == task_id and entry.queries == tuple(queries)
                                    and entry.certificate == certificate_bytes)
                    if entry is not None and not matching:
                        self._cache.pop(task_id)
                        cost["invalidations"] += 1
                    reuse = (self.conditional_reuse and full_query_set and matching
                             and self._entry_time_allows(entry, now))
                    base_receipt = None
                    if reuse:
                        if "candidate_hash" in body and body["candidate_hash"] != entry.candidate_hash:
                            raise APIError(409, "measurement_scope_candidate_mismatch")
                        reconstruct = time.process_time_ns()
                        scope = json.loads(entry.scope)
                        scope_bytes = entry.scope
                        base_receipt = json.loads(entry.base_receipt)
                        values = json.loads(entry.measurement)
                        task = {"id": entry.task_id, "run_id": entry.run_id}
                        cost["reconstruction_cpu_ns"] += time.process_time_ns()-reconstruct
                        # Time is an additional dependency, not part of SQL revision.
                        validity_checked_at = time.time()
                        reuse = values.get("complete") is True and self._entry_time_allows(entry, validity_checked_at)
                    if not reuse:
                        acquisition_cpu = time.process_time_ns()
                        task = self._object("task", task_id, cost)
                        if task is None:
                            raise APIError(404, "task_not_found")
                        scope = self._scope(task, queries)
                        if "candidate_hash" in body and body["candidate_hash"] != scope["candidate_hash"]:
                            raise APIError(409, "measurement_scope_candidate_mismatch")
                        scope_bytes = canonical(scope)
                        values = self._fresh_values(task, queries, time.time(), cost)
                        validity_checked_at = time.time()
                        base_receipt = None
                        cost["source_acquisition_cpu_ns"] += time.process_time_ns()-acquisition_cpu
                    mode = "cached_revalidated" if reuse else "full_measurement"
                    cost["cache_hits"], cost["full_reads"] = int(reuse), int(not reuse)
                    eligible = (full_query_set and values.get("complete") is True
                                and (reuse or self._time_and_lifecycle_allow(task, validity_checked_at)))
                    if not eligible:
                        self._cache.pop(task_id, None)
                    serialization = time.process_time_ns()
                    payload = entry.measurement if reuse else canonical(values)
                    values_hash = entry.values_sha256 if reuse else _sha(payload)
                    projected_hash = entry.projected_values_sha256 if reuse else digest(_projected_values(values))
                    scope_hash = entry.scope_sha256 if reuse else _sha(scope_bytes)
                    cost["serialization_cpu_ns"] += time.process_time_ns()-serialization
                    cutoff = self.store.latest_seq()
                    # latest_seq returns one aggregate row; event() reads one
                    # existing journal head when the journal is nonempty.
                    cost["journal_read_rows"] = cost["journal_rows"] = 1 + int(cutoff > 0)
                    cost["journal_write_rows"] = 1
                    cost["rows_read"] = cost["actual_source_rows"] + cost["metadata_rows"] + cost["journal_rows"]
                    acquisition = {"schema": SCHEMA, "mode": mode, "scope": scope,
                        "scope_sha256": scope_hash, "certificate": certificate,
                        "full_query_set": full_query_set, "complete": values["complete"],
                        "validity_checked_at": validity_checked_at,
                        "time_scope": "snapshot check only; never a permission lease or skipped commit guard",
                        "values_sha256": values_hash, "projected_values_sha256": projected_hash,
                        "base_receipt": base_receipt,
                        "base_acquisition_cutoff": base_receipt["source_cutoff"] if reuse else cutoff,
                        "source_cutoff": cutoff, "cache_eligible": eligible,
                        "completeness_semantics": "visibility_only; exact missing and duplicate results retained"}
                    evidence_hash = digest(acquisition)
                    journal_cpu, journal_wall = time.process_time_ns(), time.perf_counter_ns()
                    event = self._event(task, "measurement.receipt", "application", {
                        "queries": list(queries), "complete": values["complete"], "source_cutoff": cutoff,
                        "evidence_hash": evidence_hash, "evidence_hash_scope": "canonical acquisition metadata including exact values hash",
                        "cost": {**{key: value for key, value in cost.items() if not key.endswith("_ns")},
                                 "filesystem_checks": cost["filesystem_checks"] + 1},
                        "cost_scope": "row counts include certificate, task, source and journal reads; final timings are in acquisition ledger",
                        "acquisition": acquisition})
                    cost["journal_cpu_ns"] = time.process_time_ns()-journal_cpu
                    cost["journal_wall_ns"] = time.perf_counter_ns()-journal_wall
                    self._check_connection(cost)
                    commit_cpu, commit_wall = time.process_time_ns(), time.perf_counter_ns()
                cost["commit_cpu_ns"] = time.process_time_ns()-commit_cpu
                cost["commit_wall_ns"] = time.perf_counter_ns()-commit_wall
                if not reuse:
                    base_receipt = {"id": event["id"], "seq": event["seq"], "journal_hash": event["hash"],
                        "evidence_hash": evidence_hash, "source_cutoff": cutoff,
                        "values_sha256": values_hash, "projected_values_sha256": projected_hash}
                if self.conditional_reuse and eligible:
                    self._cache[task_id] = _Entry(scope_bytes, certificate_bytes, payload, canonical(base_receipt),
                        task["run_id"], len(values["reads"])+len(values["outputs"])+int("authorized" in values),
                        task_id, tuple(queries), scope["candidate_hash"],
                        entry.deadline if reuse else task["contract"]["deadline"],
                        entry.visible_at if reuse else task.get("evidence_visible_at", 0),
                        scope_hash, values_hash, projected_hash)
                    self._cache.move_to_end(task_id)
                    while len(self._cache) > self.cache_limit:
                        self._cache.popitem(last=False)
                        self._evicted_entries += 1
                returned_acquisition = copy.deepcopy(acquisition)
                returned_acquisition["base_receipt"] = copy.deepcopy(base_receipt)
                returned_acquisition["adapter_instance_id"] = self.adapter_instance_id
                result = {**values, "source_cutoff": cutoff, "receipt_seq": event["seq"],
                          "cost": cost, "acquisition": returned_acquisition}
                serialization = time.process_time_ns()
                cost["serialized_result_probe_bytes"] = len(canonical(result))
                cost["serialization_cpu_ns"] += time.process_time_ns()-serialization
                ledger = {**copy.deepcopy(returned_acquisition), "task_id": task_id, "run_id": task["run_id"],
                    "candidate_hash": scope["candidate_hash"], "candidate_payload_sha256": scope["candidate_payload_sha256"],
                    "queries": list(queries), "receipt_id": event["id"], "receipt_seq": event["seq"],
                    "receipt_hash": event["hash"], "evidence_hash": evidence_hash,
                    "_measurement_json": payload.decode("utf-8")}
                cost["cpu_ns"] = time.process_time_ns()-cpu_start
                cost["wall_ms"] = (time.perf_counter_ns()-wall_start)/1e6
                cost["timing_scope"] = "acquisition through commit, cache handling, result serialization and pre-return accounting; caller encoding excluded"
                ledger["cost"] = dict(cost)
                self._ledger.append(ledger)
                return result
            except BaseException:
                self._cache.clear()
                self._failed_acquisitions += 1
                raise

    def release_observation(self, task_id=None):
        with self.store.lock:
            if task_id is None:
                count = len(self._cache)
                self._cache.clear()
            else:
                count = int(self._cache.pop(task_id, None) is not None)
            self._released_entries += count
            return count

    def commit(self, body):
        try:
            return super().commit(body)
        finally:
            self.release_observation(body.get("task_id", ""))

    def stop(self, run_id):
        try:
            return super().stop(run_id)
        finally:
            with self.store.lock:
                for task_id in [key for key, entry in self._cache.items() if entry.run_id == run_id]:
                    self.release_observation(task_id)

    def acquisition_ledger(self, run_id=None, task_id=None):
        with self.store.lock:
            result = []
            for row in self._ledger:
                if (run_id is None or row["run_id"] == run_id) and (task_id is None or row["task_id"] == task_id):
                    item = copy.deepcopy({key: value for key, value in row.items() if key != "_measurement_json"})
                    item["measurement"] = json.loads(row["_measurement_json"])
                    result.append(item)
            return result

    def observation_stats(self, run_id=None):
        with self.store.lock:
            rows = [row for row in self._ledger if run_id is None or row["run_id"] == run_id]
            counters = {key: sum(row["cost"].get(key, 0) for row in rows) for key in (
                "rows_read", "actual_source_rows", "actual_scope_task_reads", "read_receipt_rows", "output_receipt_rows",
                "authorization_reads_from_task_row", "source_row_lookups", "source_lookup_misses", "metadata_rows",
                "metadata_statements", "journal_rows", "journal_read_rows", "journal_write_rows", "filesystem_checks",
                "full_reads", "cache_hits", "invalidations", "cpu_ns", "wall_ms", "source_acquisition_cpu_ns",
                "reconstruction_cpu_ns", "serialization_cpu_ns", "journal_cpu_ns", "commit_cpu_ns")}
            entries = [entry for entry in self._cache.values() if run_id is None or entry.run_id == run_id]
            return {"acquisitions": len(rows), "counters": counters, "retained_cache_tasks": len(entries),
                    "retained_cache_rows": sum(entry.retained_rows for entry in entries),
                    "adapter_failed_acquisitions": self._failed_acquisitions,
                    "adapter_released_entries": self._released_entries, "adapter_evicted_entries": self._evicted_entries}

    def export(self, run_id):
        with self.store.lock:
            result = super().export(run_id)
            acquisitions = self.acquisition_ledger(run_id=run_id)
            journal = {(event["id"], event["seq"]): event["hash"] for event in result["events"]}
            for row in acquisitions:
                bound = journal.get((row["receipt_id"], row["receipt_seq"])) == row["receipt_hash"]
                row["journal_binding_status"] = ("CURRENT_JOURNAL_BOUND" if bound
                    else "RETAINED_PRIOR_BRANCH_RECEIPT_UNAVAILABLE")
            history_complete = all(row["journal_binding_status"] == "CURRENT_JOURNAL_BOUND" for row in acquisitions)
            result["certified_observation"] = {"schema": SCHEMA, "conditional_reuse": self.conditional_reuse,
                "adapter_instance_id": self.adapter_instance_id, "instrumentation_setup": dict(self.instrumentation_setup),
                "ledger_scope": "current adapter instance; all process acquisitions retained, including discarded journal branches",
                "current_journal_history_complete": history_complete,
                "qualification_history_eligible": history_complete,
                "qualification_history_scope": "receipt binding only, not release qualification; an unbound history requires a fresh adapter/run",
                **self.observation_stats(run_id), "acquisitions": acquisitions}
            return result
