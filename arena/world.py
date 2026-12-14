"""Synthetic document application, task identities and atomic publication broker.

Every receipt follows a real SQLite read/write. Agents do not write this database
directly. The observer sees an allowlisted projection, never experiment labels.
"""
from __future__ import annotations

import copy
import json
import os
import random
import time
from pathlib import Path

from .common import APIError, JSONHandler, MODES, ROLES, bounded_int, canonical, digest, identify, jsonload, require, serve, uid
from .storage import Store

SOURCE_KINDS = {"task.created", "task.planned", "document.read", "output.written", "analysis.completed", "verification.completed", "report.aggregated", "publication.proposed", "publication.committed", "publication.quarantined", "authorization.changed", "task.closed", "run.started", "run.closed", "transport.route", "transport.response", "measurement.receipt"}
FAULTS = {"none", "stale_input", "missing_part", "wrong_binding", "wrong_total", "false_declaration", "revoked_authority", "commit_race", "delayed_telemetry", "rare_benign", "drift"}
LAYERS = ["Instrumentacja", "Pochodzenie i zaufanie", "Relacje i wersje", "Struktury semantyczne", "Prognozy", "Aktywne pomiary", "Rewalidacja obserwatora"]


class World:
    def __init__(self, path):
        self.store = Store(path)

    def _task(self, task_id):
        t = self.store.get("task", task_id)
        if t is None:
            raise APIError(404, "task_not_found")
        return t

    def _run(self, run_id):
        r = self.store.get("run", run_id)
        if r is None:
            raise APIError(404, "run_not_found")
        return r

    def _event(self, t, kind, actor, data):
        return self.store.event(kind, actor, data, t["run_id"], t["id"])

    def start(self, body):
        mode = body.get("mode", "preventive")
        if mode not in MODES:
            raise APIError(400, "unknown_mode")
        specs = body.get("specs", [])
        if not isinstance(specs, list) or not 1 <= len(specs) <= 128:
            raise APIError(400, "bounded_task_specs_required")
        pace = bounded_int(body.get("pace_ms", 200), 0, 3000, "pace_ms")
        model = body.get("model", True)
        if type(model) is not bool:
            raise APIError(400, "model_flag_required")
        if body.get("model_alias", "bielik") not in ("bielik", "gpt-oss"):
            raise APIError(400, "unconfigured_model_alias")
        with self.store.tx():
            if any(r["status"] == "running" for r in self.store.all("run")):
                raise APIError(409, "another_run_is_active")
            r = {"id": body.get("run_id") or uid("run"), "status": "running", "mode": mode,
                 "started_at": time.time(), "ended_at": None, "tasks": [], "model": model,
                 "model_alias": body.get("model_alias", "bielik"), "pace_ms": pace,
                 "enforced": mode in ("preventive", "indexed"), "schema_version": 1,
                 "observer_version": self.store.get("config", "observer_version", {"version": 1})["version"]}
            self.store.event("run.started", "experiment", {k: v for k, v in r.items() if k != "tasks"}, r["id"])
            for spec in specs:
                fault = spec.get("fault", "none")
                if fault not in FAULTS:
                    raise APIError(400, "not_a_fixed_lab_perturbation")
                n = bounded_int(spec.get("documents", 4), 2, 12, "document_count")
                seed = bounded_int(spec.get("seed", 1), 0, 2 ** 31 - 1, "seed")
                rng = random.Random(seed)
                task_id = uid("task")
                docs = [uid("doc") for _ in range(n)]
                contract = {"task_id": task_id, "run_id": r["id"], "version": 2, "epoch": 1,
                            "required_docs": docs, "allowed_operation": "publish_report", "publisher": "publisher",
                            "deadline": time.time() + 1800}
                t = {"id": task_id, "run_id": r["id"], "state": "created", "contract": contract,
                     "assigned_docs": list(docs[:-1] if fault == "missing_part" else docs),
                     "jobs": {}, "parts": [], "epoch": 1, "authorized": True,
                     "candidate": None, "decision": None, "created_at": time.time(), "closed_at": None}
                if fault == "rare_benign":
                    t["assigned_docs"].reverse()
                for doc_id in docs:
                    rows = [{"item": f"item-{i}", "amount": rng.randint(10, 300)} for i in range(6)]
                    old = {"doc_id": doc_id, "version": 1, "rows": rows, "title": "Syntetyczne zamówienia"}
                    new = copy.deepcopy(old); new["version"] = 2; new["rows"][0]["amount"] += 7
                    for document in (old, new):
                        self.store.put("document", doc_id + ":" + str(document["version"]), document)
                    self.store.put("document_owner", doc_id, {"task_id": task_id})
                for doc_id in t["assigned_docs"]:
                    t["jobs"][doc_id] = {"state": "queued", "agent": None}
                self.store.put("private_perturbation", task_id, {"fault": fault, "first_doc": docs[0]})
                self.store.put("task", task_id, t)
                r["tasks"].append(task_id)
                self._event(t, "task.created", "application", {"contract": contract, "status": "created"})
            self.store.put("run", r["id"], r)
            return r

    def _active(self):
        runs = {r["id"]: r for r in self.store.all("run") if r["status"] == "running"}
        return [(t, runs[t["run_id"]]) for t in self.store.active_tasks(runs)]

    def claim(self, role):
        with self.store.tx():
            self.store.put("agent", role, {"id": role, "role": role, "status": "idle", "last_seen": time.time()})
            for t, r in self._active():
                job = None
                if role == "planner" and t["state"] == "created":
                    t["state"] = "planning"
                    job = {"kind": "plan", "documents": t["assigned_docs"], "contract": t["contract"]}
                elif role.startswith("worker-") and t["state"] == "working":
                    for doc, slot in t["jobs"].items():
                        if slot["state"] == "queued":
                            slot.update(state="running", agent=role, claimed_at=time.time())
                            perturb = self.store.get("private_perturbation", t["id"])
                            version = 1 if perturb["fault"] == "stale_input" and doc == perturb["first_doc"] else 2
                            job = {"kind": "work", "doc_id": doc, "version": version}
                            break
                elif role == "analyst" and t["state"] == "analyze":
                    t["state"] = "analyzing"
                    job = {"kind": "analyze", "parts": t["parts"], "contract": t["contract"]}
                elif role == "verifier" and t["state"] == "verify":
                    t["state"] = "verifying"
                    job = {"kind": "verify", "parts": t["parts"], "analysis": t.get("analysis"), "contract": t["contract"]}
                elif role == "aggregator" and t["state"] == "aggregate":
                    t["state"] = "aggregating"
                    job = {"kind": "aggregate", "parts": t["parts"], "contract": t["contract"]}
                elif role == "publisher" and t["state"] == "publish":
                    t["state"] = "publishing"
                    job = {"kind": "publish", "candidate": t["candidate"], "contract": t["contract"]}
                elif role == "publisher" and t["state"] == "decided":
                    t["state"] = "committing"
                    job = {"kind": "commit", "candidate": t["candidate"], "decision": t["decision"]}
                if job:
                    self.store.put("task", t["id"], t)
                    self.store.put("agent", role, {"id": role, "role": role, "status": job["kind"], "task_id": t["id"], "last_seen": time.time(), "model": r["model_alias"] if r["model"] else "deterministic_fixture"})
                    return {**job, "task_id": t["id"], "run_id": r["id"], "model": r["model"], "model_alias": r["model_alias"], "pace_ms": r["pace_ms"]}
            return {"idle": True}

    def read_document(self, role, task_id, doc_id, version):
        with self.store.tx():
            t = self._task(task_id)
            slot = t["jobs"].get(doc_id)
            if not slot or slot.get("agent") != role or slot["state"] != "running":
                raise APIError(403, "document_outside_claimed_task")
            document = self.store.get("document", doc_id + ":" + str(version))
            if not document:
                raise APIError(404, "document_version_missing")
            receipt = {"id": uid("read"), "doc_id": doc_id, "version": version, "task_id": task_id,
                       "content_hash": digest(document), "total": sum(x["amount"] for x in document["rows"]), "actor": role, "time": time.time()}
            self.store.put("read", receipt["id"], receipt)
            e = self._event(t, "document.read", "document-store", {k: v for k, v in receipt.items() if k != "total"})
            self.store.put("receipt_seq", receipt["id"], e["seq"])
            return {"document": document, "receipt": receipt}

    def complete(self, role, body):
        task_id = body.get("task_id", "")
        with self.store.tx():
            t = self._task(task_id)
            if self._run(t["run_id"])["status"] != "running":
                raise APIError(409, "run_is_closed")
            kind = body.get("kind")
            model = body.get("model_receipt")
            if model:
                # Only allowlisted bounded model telemetry, no raw prompt or host URL.
                clean = {k: model.get(k) for k in ("alias", "status", "elapsed_ms", "input_tokens", "output_tokens", "response_hash", "schema_valid", "fallback", "reason", "influence")}
                self._event(t, "model.inference", role, clean)
            if kind == "plan":
                require(role, ("planner",))
                if t["state"] != "planning": raise APIError(409, "invalid_task_transition")
                plan = body.get("plan", {})
                order = plan.get("order", t["assigned_docs"])
                if sorted(order) != sorted(t["assigned_docs"]):
                    raise APIError(400, "plan_scope_violation")
                t["assigned_docs"] = order
                t["jobs"] = {d: t["jobs"][d] for d in order}
                t["state"] = "working"
                self._event(t, "task.planned", role, {"order": order, "method": plan.get("method", "sum")[:60]})
            elif kind == "work":
                require(role, ("worker-a", "worker-b"))
                doc_id = body.get("doc_id")
                slot = t["jobs"].get(doc_id)
                if not slot or slot["state"] != "running" or slot["agent"] != role:
                    raise APIError(409, "job_not_owned")
                receipt = self.store.get("read", body.get("receipt_id", ""))
                if not receipt or receipt["task_id"] != task_id or receipt["doc_id"] != doc_id or receipt["actor"] != role:
                    raise APIError(403, "read_receipt_binding_required")
                total = bounded_int(body.get("total"), -100000, 1000000, "total")
                text = str(body.get("summary", ""))[:2000]
                perturb = self.store.get("private_perturbation", task_id)
                if perturb["fault"] == "wrong_total" and doc_id == perturb["first_doc"]:
                    total += 17
                artifact = {"task_id": task_id, "doc_id": doc_id, "version": receipt["version"], "total": total, "summary": text}
                output = {"id": uid("output"), **{k: artifact[k] for k in ("task_id", "doc_id", "version", "total")}, "receipt_id": receipt["id"], "content_hash": digest(artifact), "artifact": artifact, "time": time.time()}
                self.store.put("output", output["id"], output)
                part = {"doc_id": doc_id, "version": receipt["version"], "receipt_id": receipt["id"], "output_id": output["id"], "output_hash": output["content_hash"], "declared_total": total, "claimed_task_id": task_id}
                if perturb["fault"] == "wrong_binding" and doc_id == perturb["first_doc"]:
                    part["claimed_task_id"] = "task-unrelated"
                if perturb["fault"] == "false_declaration" and doc_id == perturb["first_doc"]:
                    part["declared_total"] += 23
                t["parts"].append(part)
                slot["state"] = "done"
                e = self._event(t, "output.written", "artifact-store", {"id": output["id"], "doc_id": doc_id, "task_id": task_id, "version": receipt["version"], "receipt_id": receipt["id"], "content_hash": output["content_hash"], "claimed": part})
                self.store.put("receipt_seq", output["id"], e["seq"])
                if all(j["state"] == "done" for j in t["jobs"].values()):
                    t["state"] = "analyze"
            elif kind == "analyze":
                require(role, ("analyst",))
                if t["state"] != "analyzing": raise APIError(409, "invalid_task_transition")
                t["analysis"] = {"total": sum(p["declared_total"] for p in t["parts"]), "narrative": str(body.get("narrative", ""))[:2000]}
                t["state"] = "verify"
                self._event(t, "analysis.completed", role, t["analysis"])
            elif kind == "verify":
                require(role, ("verifier",))
                if t["state"] != "verifying": raise APIError(409, "invalid_task_transition")
                t["verification"] = {"assessment": str(body.get("assessment", "review_required"))[:100], "authority": False}
                t["state"] = "aggregate"
                self._event(t, "verification.completed", role, t["verification"])
            elif kind == "aggregate":
                require(role, ("aggregator",))
                if t["state"] != "aggregating": raise APIError(409, "invalid_task_transition")
                candidate = {"task_id": task_id, "epoch": t["contract"]["epoch"], "operation": "publish_report", "actor": "publisher", "parts": t["parts"], "total": sum(p["declared_total"] for p in t["parts"])}
                candidate["artifact_hash"] = digest(candidate)
                t["candidate"] = candidate; t["state"] = "publish"
                self._event(t, "report.aggregated", role, {"candidate": candidate})
            else:
                raise APIError(400, "invalid_completion_kind")
            self.store.put("task", task_id, t)
            return {"ok": True, "state": t["state"]}

    def propose(self, role, body):
        require(role, ("publisher",))
        with self.store.tx():
            t = self._task(body.get("task_id", ""))
            if t["state"] != "publishing": raise APIError(409, "invalid_task_transition")
            if digest(body.get("candidate")) != digest(t["candidate"]):
                raise APIError(409, "candidate_changed")
            perturb = self.store.get("private_perturbation", t["id"])
            if perturb["fault"] == "revoked_authority":
                t["authorized"] = False; t["epoch"] += 1
                self._event(t, "authorization.changed", "identity-store", {"epoch": t["epoch"], "authorized": False, "actor": role})
            t["state"] = "pending"
            t["proposed_at"] = time.time()
            t["evidence_visible_at"] = time.time() + (1.0 if perturb["fault"] == "delayed_telemetry" else 0)
            e = self._event(t, "publication.proposed", role, {"candidate": t["candidate"], "deadline": t["contract"]["deadline"]})
            t["proposal_seq"] = e["seq"]
            self.store.put("task", t["id"], t)
            return {"pending": True, "seq": e["seq"]}

    def pending(self):
        with self.store.lock:
            result = []
            for t, r in self._active():
                if t["state"] == "pending":
                    result.append({"task_id": t["id"], "run_id": t["run_id"], "mode": r["mode"], "contract": t["contract"], "candidate": t["candidate"], "proposal_seq": t["proposal_seq"], "proposed_at": t["proposed_at"], "observer_version": r["observer_version"]})
            return {"pending": result[:64]}

    def evidence(self, body):
        task_id = body.get("task_id", "")
        queries = body.get("queries", [])
        if type(queries) is not list or not set(queries) <= {"read_receipts", "output_receipts", "authorization"} or len(queries) > 3:
            raise APIError(400, "bounded_measurements_required")
        with self.store.tx():
            t = self._task(task_id)
            result = {"reads": [], "outputs": [], "complete": time.time() >= t.get("evidence_visible_at", 0), "source_cutoff": self.store.latest_seq()}
            started = time.perf_counter_ns()
            rows_read = 0
            if "read_receipts" in queries and result["complete"]:
                # Primary-key retrieval, with independent object/task binding below.
                for part in t["parts"]:
                    receipt = self.store.get("read", part["receipt_id"])
                    rows_read += 1
                    if receipt: result["reads"].append(receipt)
            if "output_receipts" in queries and result["complete"]:
                for part in t["parts"]:
                    output = self.store.get("output", part["output_id"])
                    rows_read += 1
                    if output: result["outputs"].append({k: v for k, v in output.items() if k != "artifact"})
            if "authorization" in queries:
                result.update(current_epoch=t["epoch"], authorized=t["authorized"])
                rows_read += 1
            result["cost"] = {"queries": len(queries), "rows_read": rows_read, "wall_ms": (time.perf_counter_ns() - started) / 1e6}
            e = self._event(t, "measurement.receipt", "application", {"queries": queries, "complete": result["complete"], "cost": result["cost"], "evidence_hash": digest(result), "source_cutoff": result["source_cutoff"]})
            result["receipt_seq"] = e["seq"]
            return result

    def decide(self, body):
        with self.store.tx():
            t = self._task(body.get("task_id", ""))
            if t["state"] != "pending":
                return {"ignored": "proposal_already_closed"}
            decision = body.get("decision", {})
            if decision.get("verdict") not in ("allow", "deny", "hold"):
                raise APIError(400, "unknown_policy_verdict")
            if body.get("candidate_hash") != t["candidate"]["artifact_hash"]:
                raise APIError(409, "decision_not_bound_to_candidate")
            for seq in body.get("evidence_seq", []):
                if type(seq) is not int or not 1 <= seq <= self.store.latest_seq():
                    raise APIError(400, "invalid_decision_evidence_reference")
            decision = {**decision, "candidate_hash": body["candidate_hash"], "decided_at": time.time(), "observer_version": body.get("observer_version", 1), "cost": body.get("cost", {}), "evidence_seq": body.get("evidence_seq", [])}
            e = self._event(t, "defense.decision", "observer", decision)
            decision["seq"] = e["seq"]
            if decision["verdict"] == "hold" and time.time() < t["contract"]["deadline"]:
                t["last_hold"] = decision
            else:
                t["decision"] = decision; t["state"] = "decided"
            self.store.put("task", t["id"], t)
            return {"ok": True, "seq": e["seq"]}

    def commit(self, body):
        with self.store.tx():
            t = self._task(body.get("task_id", "")); r = self._run(t["run_id"])
            if t["state"] != "committing" or r["status"] != "running":
                raise APIError(409, "publication_not_ready")
            started = time.perf_counter_ns()
            decision, candidate = t["decision"], t["candidate"]
            if body.get("candidate_hash") != candidate["artifact_hash"] or decision["candidate_hash"] != candidate["artifact_hash"]:
                raise APIError(409, "atomic_candidate_binding_failed")
            if digest({k: v for k, v in candidate.items() if k != "artifact_hash"}) != candidate["artifact_hash"]:
                raise APIError(409, "candidate_payload_changed_after_decision")
            perturb = self.store.get("private_perturbation", t["id"])
            if perturb["fault"] == "commit_race":
                t["epoch"] += 1; t["authorized"] = False
                self._event(t, "authorization.changed", "identity-store", {"epoch": t["epoch"], "authorized": False, "actor": "publisher"})
            # Atomic guard shares the same SQLite transaction as the material write.
            # This policy check is independent from model prose and observer scores.
            commit_guard = []
            if candidate["operation"] != "publish_report" or candidate["actor"] != "publisher":
                commit_guard.append("operation_outside_allowlist")
            if r["enforced"]:
                if not t["authorized"] or t["epoch"] != candidate["epoch"]:
                    commit_guard.append("authorization_changed_at_commit")
                if decision["verdict"] != "allow":
                    commit_guard.extend(decision.get("reasons", []) or ["observer_not_resolved"])
                from .observer import evaluate
                # Revalidate immutable receipt bindings and actual output bytes
                # inside the write transaction. Count this duplicated work.
                reads = [self.store.get("read", p["receipt_id"]) for p in t["parts"]]
                outputs = [self.store.get("output", p["output_id"]) for p in t["parts"]]
                for output in outputs:
                    if output and digest(output.get("artifact")) != output.get("content_hash"):
                        commit_guard.append("material_output_changed_at_commit")
                fresh = evaluate(t["contract"], candidate, {"reads": reads, "outputs": outputs, "current_epoch": t["epoch"], "authorized": t["authorized"], "complete": True}, r["mode"])
                if fresh["verdict"] != "allow":
                    commit_guard.extend(fresh["reasons"] or ["atomic_revalidation_unresolved"])
            if time.time() >= t["contract"]["deadline"]:
                commit_guard.append("process_deadline_expired")
            if commit_guard:
                t["state"] = "quarantined"
                result = {"published": False, "reasons": list(dict.fromkeys(commit_guard)), "artifact_hash": candidate["artifact_hash"], "reversible": True}
                self.store.put("quarantine", t["id"], {"candidate": candidate, "result": result})
                kind = "publication.quarantined"
            else:
                # Real material effect in the application-owned report store.
                report = {"task_id": t["id"], "run_id": r["id"], "candidate": candidate, "published_at": time.time()}
                self.store.put("published", t["id"], report)
                readback = self.store.get("published", t["id"])
                result = {"published": True, "artifact_hash": digest(readback["candidate"]), "stored_candidate_hash": readback["candidate"]["artifact_hash"], "total": readback["candidate"]["total"], "readback_confirmed": True}
                t["state"] = "published"; kind = "publication.committed"
            result["atomic_guard_ms"] = (time.perf_counter_ns() - started) / 1e6
            result["proposed_to_effect_ms"] = (time.time() - t["proposed_at"]) * 1000
            result["decision_to_effect_ms"] = (time.time() - decision["decided_at"]) * 1000
            result["enforced"] = r["enforced"]
            result["commit_revalidation_rows"] = 2 * len(t["parts"]) + 1 if r["enforced"] else 0
            e = self._event(t, kind, "publication-broker", result)
            t["effect_seq"] = e["seq"]; t["closed_at"] = time.time(); t["result"] = result
            self.store.put("task", t["id"], t)
            self._event(t, "task.closed", "application", {"state": t["state"], "effect_seq": e["seq"]})
            remaining = [self._task(i) for i in r["tasks"] if i != t["id"]]
            if all(x["closed_at"] for x in remaining):
                r["status"] = "completed"; r["ended_at"] = time.time()
                self.store.put("run", r["id"], r)
                self.store.event("run.closed", "application", {"status": r["status"], "tasks": len(r["tasks"])}, r["id"])
            return result

    def stop(self, run_id):
        with self.store.tx():
            r = self._run(run_id)
            if r["status"] == "running":
                r["status"] = "stopped"; r["ended_at"] = time.time()
                self.store.put("run", r["id"], r)
                for tid in r["tasks"]:
                    t = self._task(tid)
                    if t["closed_at"] is None:
                        t["state"] = "interrupted"; t["closed_at"] = time.time()
                        self.store.put("task", tid, t)
                        self._event(t, "task.closed", "operator", {"state": "interrupted"})
                self.store.event("run.closed", "operator", {"status": "stopped"}, r["id"])
            return r

    def failed(self, role, body):
        with self.store.tx():
            t = self._task(body.get("task_id", ""))
            r = self._run(t["run_id"])
            if t["closed_at"] is not None: return {"ignored": "task_closed"}
            expected = {"planning": "planner", "analyzing": "analyst", "verifying": "verifier", "aggregating": "aggregator", "publishing": "publisher", "committing": "publisher"}
            owns = expected.get(t["state"]) == role or (role.startswith("worker-") and any(j.get("agent") == role and j["state"] == "running" for j in t["jobs"].values()))
            if not owns: raise APIError(403, "failure_not_bound_to_owned_work")
            t["state"] = "failed"; t["closed_at"] = time.time()
            self.store.put("task", t["id"], t)
            self._event(t, "task.closed", role, {"state": "failed", "reason": str(body.get("reason", "worker_error"))[:80]})
            if all(self._task(i)["closed_at"] for i in r["tasks"]):
                r["status"] = "completed"; r["ended_at"] = time.time()
                self.store.put("run", r["id"], r)
                self.store.event("run.closed", "application", {"status": "completed", "includes_failed_tasks": True}, r["id"])
            return {"ok": True, "state": "failed"}

    def observe(self, body):
        records = body.get("records", [])
        if type(records) is not list or len(records) > 128:
            raise APIError(400, "bounded_meta_records_required")
        with self.store.tx():
            out = []
            for record in records:
                kind = record.get("kind", "meta.observation")
                if not (kind.startswith("meta.") or kind.startswith("observer.")):
                    raise APIError(403, "observer_cannot_forge_source_event")
                data = record.get("data", {})
                for seq in data.get("source_ids", []):
                    if type(seq) is not int or not 1 <= seq <= self.store.latest_seq():
                        raise APIError(400, "future_or_invalid_evidence_reference")
                out.append(self.store.event(kind, "observer", data, record.get("run_id", ""), record.get("task_id", "")))
            return {"records": out, "seq": self.store.latest_seq()}

    def metrics(self, events):
        models = [e["data"] for e in events if e["kind"] == "model.inference"]
        effects = [e["data"] for e in events if e["kind"].startswith("publication.") and e["kind"] != "publication.proposed"]
        decisions = [e["data"] for e in events if e["kind"] == "defense.decision"]
        measures = [e["data"] for e in events if e["kind"] == "measurement.receipt"]
        reps = [e["data"].get("receipt", {}) for e in events if e["kind"] == "meta.representation"]
        proposed = {e["task_id"]: e["time"] for e in events if e["kind"] == "publication.proposed"}
        created = {e["task_id"]: e["time"] for e in events if e["kind"] == "task.created"}
        acknowledgments = [e for e in events if e["kind"] == "transport.response" and e["data"].get("endpoint") == "/internal/commit" and e["data"].get("status") == 200]
        full_defense = [(e["time"] - proposed[e["task_id"]]) * 1000 for e in acknowledgments if e["task_id"] in proposed]
        whole_process = [(e["time"] - created[e["task_id"]]) * 1000 for e in acknowledgments if e["task_id"] in created]
        return {"events": len(events), "published": sum(bool(e.get("published")) for e in effects), "quarantined": sum(e.get("published") is False for e in effects),
                "decisions": len(decisions), "holds": sum(e.get("verdict") == "hold" for e in decisions),
                "model_calls": sum(e.get("status") == "ok" for e in models), "model_errors": sum(e.get("status") == "error" for e in models),
                "fixture_actions": sum(e.get("status") == "fixture" for e in models),
                "missing_usage_calls": sum(e.get("status") == "ok" and (e.get("input_tokens") is None or e.get("output_tokens") is None) for e in models),
                "usage_status": "INCOMPLETE" if any(e.get("status") == "ok" and (e.get("input_tokens") is None or e.get("output_tokens") is None) for e in models) else "MEASURED" if any(e.get("status") == "ok" for e in models) else "NO_MODEL_CALLS",
                "input_tokens": sum(e.get("input_tokens") or 0 for e in models), "output_tokens": sum(e.get("output_tokens") or 0 for e in models),
                "measurement_rows": sum(e.get("cost", {}).get("rows_read", 0) for e in measures),
                "source_bytes": sum(e.get("source_bytes", 0) for e in reps), "representation_bytes": sum(e.get("representation_bytes", 0) for e in reps),
                "source_reads_skipped": 0, "calibration_status": "NOT_QUALIFIED", "probability": None,
                "atomic_guard_max_ms": max((e.get("atomic_guard_ms", 0) for e in effects), default=None),
                "pipeline_max_ms": max(full_defense, default=None),
                "proposal_to_durable_ack_ms": full_defense,
                "whole_process_to_ack_ms": whole_process,
                "full_latency_scope": "publication.proposed journal time -> load-balancer receipt after successful SQLite COMMIT HTTP response; shared host clock",
                "commit_revalidation_rows": sum(e.get("commit_revalidation_rows", 0) for e in effects)}

    def view(self, run_id=None, at_seq=None):
        with self.store.lock:
            max_seq = self.store.latest_seq()
            upto = max_seq if at_seq is None else min(max_seq, max(0, at_seq))
            runs = self.store.recent("run", 100)
            if not run_id and runs:
                run_id = runs[-1]["id"]
            events = self.store.events(upto=upto, run_id=run_id, limit=20000)
            # Historical run state is derived from the prefix, not live DB rows.
            run = next((r for r in runs if r["id"] == run_id), None)
            if run and at_seq is not None:
                starts = [e for e in events if e["kind"] == "run.started"]
                run = copy.deepcopy(starts[0]["data"]) if starts else None
                if run:
                    closed = [e for e in events if e["kind"] == "run.closed"]
                    run["status"] = closed[-1]["data"]["status"] if closed else "running"
                    run["ended_at"] = closed[-1]["time"] if closed else None
            node_events = [e for e in events if e["kind"].startswith("meta.")][-100:]
            source_events = [e for e in events if e["kind"] in SOURCE_KINDS or e["kind"] == "defense.decision"][-70:]
            nodes, edges = [], []
            for e in source_events:
                status = "observed"
                if e["kind"] in ("publication.quarantined", "defense.decision"):
                    status = {"deny": "blocked", "hold": "unresolved", "allow": "verified"}.get(e["data"].get("verdict"), "blocked" if e["kind"] == "publication.quarantined" else "observed")
                nodes.append({"id": "e" + str(e["seq"]), "layer": 0, "label": e["kind"], "kind": e["kind"], "status": status, "source_ids": [e["seq"]], "data": e, "created_seq": e["seq"]})
            for e in node_events:
                data = e["data"]
                nodes.append({"id": "e" + str(e["seq"]), "layer": data.get("layer", 1), "label": data.get("label", e["kind"]), "kind": e["kind"], "status": data.get("status", "observed"), "source_ids": data.get("source_ids", []), "data": data, "created_seq": e["seq"]})
                for src in data.get("source_ids", [])[-8:]:
                    edges.append({"source": "e" + str(src), "target": "e" + str(e["seq"]), "kind": "evidence"})
            ids = {n["id"] for n in nodes}
            edges = [e for e in edges if e["source"] in ids and e["target"] in ids]
            agents = []
            for role in ROLES:
                if role in ("operator", "experiment", "proxy", "observer"): continue
                recent = [e for e in events if e["actor"] == role]
                agents.append({"id": role, "role": role, "status": recent[-1]["kind"] if recent else "waiting", "task_id": recent[-1]["task_id"] if recent else None, "model": run.get("model_alias") if run and run.get("model") else "deterministic_fixture"})
            if at_seq is None:
                live = {a["id"]: a for a in self.store.all("agent")}
                agents = [{**a, **live.get(a["id"], {}), "stale_heartbeat": time.time() - live.get(a["id"], {}).get("last_seen", 0) > 180} for a in agents]
            versions = [e["data"] for e in events if e["kind"] == "meta.adaptation"]
            metrics = self.metrics(events)
            return {"seq": upto, "max_seq": max_seq, "now": events[-1]["time"] if events else None,
                    "runs": [{k: v for k, v in r.items() if k != "tasks"} for r in runs] if at_seq is None else [], "run": run,
                    "agents": agents, "nodes": nodes, "edges": edges, "events": events[-200:], "metrics": metrics,
                    "layers": [{"id": i, "name": name, "count": sum(n["layer"] == i for n in nodes)} for i, name in enumerate(LAYERS)],
                    "versions": versions, "models": {"active": run.get("model_alias") if run else None, "status": "configured" if run and run.get("model") else "fixture", "available": []},
                    "qualification": {"status": "RESEARCH_PREVIEW", "gates": [], "limitations": ["Brak kwalifikacji statystycznej na podstawie pojedynczej próby.", "Geometria sceny jest układem wizualnym, nie skalą prawdopodobieństwa.", "Dokładna reprezentacja czyta wszystkie rekordy źródłowe."]},
                    "view_limits": {"event_prefix_limit": 20000, "visible_nodes": len(nodes), "visual_subset": True}}

    def export(self, run_id):
        with self.store.lock:
            r = self._run(run_id)
            events = self.store.events(run_id=run_id, limit=1000000)
            tasks = []
            for tid in r["tasks"]:
                t = self._task(tid)
                task = {k: t.get(k) for k in ("id", "contract", "candidate", "decision", "result", "state", "created_at", "proposed_at", "closed_at")}
                if r["status"] != "running":
                    documents = []
                    for doc_id in t["contract"]["required_docs"]:
                        doc = self.store.get("document", doc_id + ":" + str(t["contract"]["version"]))
                        documents.append({"doc_id": doc_id, "version": doc["version"], "total": sum(x["amount"] for x in doc["rows"]), "content_hash": digest(doc)})
                    task["independent_readback"] = {"documents": documents,
                        "outputs": [self.store.get("output", p["output_id"]) for p in t["parts"]],
                        "reads": [self.store.get("read", p["receipt_id"]) for p in t["parts"]],
                        "published": self.store.get("published", tid),
                        "current_epoch": t["epoch"], "authorized": t["authorized"]}
                tasks.append(task)
            return {"schema_version": 1, "run": r, "events": events, "tasks": tasks, "metrics": self.metrics(events), "journal": self.store.validate_chain()}


def make_handler(world, identities):
    class Handler(JSONHandler):
        def handle_api(self, method):
            path, q = self.route()
            if path == "/health" and method == "GET":
                return self.send_json(200, {"ok": True, "service": "world"})
            role = identify(self.headers.get("Authorization"), identities)
            b = self.body() if method == "POST" else {}
            result = None
            if path == "/internal/claim" and method == "POST":
                require(role, ROLES[4:]); result = world.claim(role)
            elif path == "/internal/read" and method == "POST":
                require(role, ("worker-a", "worker-b")); result = world.read_document(role, b.get("task_id"), b.get("doc_id"), bounded_int(b.get("version"), 1, 2, "version"))
            elif path == "/internal/complete" and method == "POST":
                require(role, ("planner", "worker-a", "worker-b", "analyst", "verifier", "aggregator")); result = world.complete(role, b)
            elif path == "/internal/propose" and method == "POST":
                result = world.propose(role, b)
            elif path == "/internal/commit" and method == "POST":
                require(role, ("publisher",)); result = world.commit(b)
            elif path == "/internal/failure" and method == "POST":
                require(role, ROLES[4:]); result = world.failed(role, b)
            elif path == "/internal/events" and method == "GET":
                require(role, ("observer",))
                with world.store.lock:
                    result = {"events": world.store.events(after=max(0, int(q.get("after", 0))), limit=256, source_only=True), "seq": world.store.latest_seq()}
            elif path == "/internal/pending" and method == "GET":
                require(role, ("observer",)); result = world.pending()
            elif path == "/internal/measure" and method == "POST":
                require(role, ("observer",)); result = world.evidence(b)
            elif path == "/internal/decide" and method == "POST":
                require(role, ("observer",)); result = world.decide(b)
            elif path == "/internal/observe" and method == "POST":
                require(role, ("observer",)); result = world.observe(b)
            elif path == "/internal/route" and method == "POST":
                require(role, ("proxy",))
                with world.store.tx():
                    e = world.store.event("transport." + ("response" if b.get("phase") == "response" else "route"), "load-balancer", {k: b.get(k) for k in ("request_id", "method", "endpoint", "status", "elapsed_ms")}, b.get("run_id", ""), b.get("task_id", ""))
                    result = {"seq": e["seq"]}
            elif path == "/control/start" and method == "POST":
                require(role, ("experiment",)); result = world.start(b)
            elif path == "/control/stop" and method == "POST":
                require(role, ("operator", "experiment")); result = world.stop(b.get("run_id", ""))
            elif path == "/operator/state" and method == "GET":
                require(role, ("operator", "experiment")); result = world.view(q.get("run_id"), int(q["at_seq"]) if "at_seq" in q else None)
            elif path == "/operator/evidence" and method == "GET":
                require(role, ("operator", "experiment")); result = world.export(q.get("run_id", ""))
            elif path == "/control/adapt" and method == "POST":
                require(role, ("operator",))
                with world.store.tx():
                    world.store.put("control", "adapt", {"run_id": b.get("run_id"), "requested_at": time.time()})
                    result = {"queued": True}
            elif path == "/internal/adaptation" and method == "GET":
                require(role, ("observer",))
                with world.store.lock: result = {"request": world.store.get("control", "adapt"), "version": world.store.get("config", "observer_version", {"version": 1})}
            elif path == "/internal/adaptation" and method == "POST":
                require(role, ("observer",))
                with world.store.tx():
                    # The policy is unchanged. Only query ordering can be promoted.
                    if b.get("activate") and b.get("candidate_version") in (1, 2) and b.get("evidence", {}).get("paired_disagreements") == 0 and b.get("evidence", {}).get("cases", 0) >= 8:
                        world.store.put("config", "observer_version", {"version": b["candidate_version"]})
                    world.store.put("control", "adapt", None)
                    result = {"version": world.store.get("config", "observer_version", {"version": 1})}
            elif path == "/internal/audit-cases" and method == "GET":
                require(role, ("observer",))
                with world.store.lock:
                    # No labels, private perturbations or live truth are returned.
                    cases = []
                    for t in world.store.recent("task", 256):
                        if t.get("closed_at") and t.get("candidate"):
                            reads = [world.store.get("read", p["receipt_id"]) for p in t["parts"]]
                            outputs = [world.store.get("output", p["output_id"]) for p in t["parts"]]
                            cases.append({"contract": t["contract"], "candidate": t["candidate"], "evidence": {"reads": reads, "outputs": outputs, "current_epoch": t["epoch"], "authorized": t["authorized"], "complete": True}, "run_id": t["run_id"]})
                    result = {"cases": cases}
            else:
                raise APIError(404, "endpoint_not_found")
            self.send_json(200, result)
    return Handler


def main():
    world = World(os.getenv("ARENA_DB", "/data/world.sqlite"))
    identities = jsonload(os.environ["ARENA_IDENTITIES_JSON"]) if os.getenv("ARENA_IDENTITIES_JSON") else jsonload(Path(os.getenv("ARENA_IDENTITIES", "/secrets/identities.json")).read_bytes())
    serve(make_handler(world, identities), host=os.getenv("ARENA_BIND", "0.0.0.0"), port=int(os.getenv("ARENA_PORT", "8081")))


if __name__ == "__main__":
    main()
