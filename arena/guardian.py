"""Independent observer: actual source reads, precommitted forecasts, fixed policy."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .common import canonical, digest, env_token, request
from .observer import Predictor, evaluate

ALL_QUERIES = ["read_receipts", "output_receipts", "authorization"]


class Guardian:
    def __init__(self, base, token, directory):
        self.base, self.token = base, token
        self.directory = Path(directory); self.directory.mkdir(parents=True, exist_ok=True)
        self.predictor = Predictor()
        self.cursor = 0
        self.latest_run = ""
        self.forecast = None
        self.retry_after = {}
        self.versions_checked = set()
        self.version = 1
        self.run_modes = {}
        path = self.directory / "observer-state.json"
        if path.exists():
            state = json.loads(path.read_text())
            self.cursor = state["cursor"]
            self.predictor.restore(state["predictor"])
            self.run_modes = state.get("run_modes", {})
            self.latest_run = state.get("latest_run", "")
            self.forecast = state.get("forecast")

    def call(self, path, body=None):
        return request(self.base, path, body, token=self.token, timeout=30)

    def records(self, records):
        if not records: return {"records": []}
        return self.call("/internal/observe", {"records": records})

    def record(self, kind, layer, label, data, *, run_id="", task_id="", source_ids=(), status="observed"):
        return {"kind": kind, "run_id": run_id, "task_id": task_id, "data": {"layer": layer, "label": label, "status": status, "source_ids": list(source_ids), **data}}

    def ingest(self):
        response = self.call("/internal/events?after=" + str(self.cursor))
        events = response["events"]
        if not events:
            return False
        records = []
        # Forecasts are recorded in the source journal BEFORE a later event exists.
        # Already committed backlog cannot count as a future forecast success.
        if self.forecast:
            target = next((e for e in events if e["seq"] > self.forecast["committed_seq"]), None)
            if target:
                expected = self.forecast.get("predicted_motif")
                observed = [target["kind"], 0]
                records.append(self.record("meta.forecast_result", 6, "Sprawdzenie prognozy", {"prediction_id": self.forecast["prediction_id"], "prediction_commit_seq": self.forecast["committed_seq"], "target_seq": target["seq"], "predicted": expected, "observed": observed, "correct": expected == observed if expected is not None else None, "abstained": expected is None}, run_id=target["run_id"], task_id=target["task_id"], source_ids=[self.forecast["committed_seq"], target["seq"]], status="verified"))
                self.forecast = None
        # Bounded batches; scalar data remains intact in the upstream exact encoder.
        batch, size = [], 0
        for event in events:
            n = len(canonical(event))
            if batch and (len(batch) == 64 or size + n > 700000): break
            batch.append(event); size += n
        if not batch: return False
        started = time.perf_counter(); cpu = time.process_time_ns()
        for event in batch:
            if event["kind"] == "run.started":
                self.run_modes[event["run_id"]] = event["data"].get("mode", "full")
        run = next((e["run_id"] for e in reversed(batch) if e["run_id"]), self.latest_run)
        mode = self.run_modes.get(run, "full")
        predictive = mode in ("predictive", "adaptive", "preventive")
        if predictive:
            encoded = self.predictor.observe(batch)
        else:
            raw = {"format": "raw-json-v1", "events": batch}
            representation = raw
            if mode == "indexed":
                dictionary, positions, seen = [], [], {}
                for event in batch:
                    key = canonical(event)
                    if key not in seen:
                        seen[key] = len(dictionary); dictionary.append(event)
                    positions.append(seen[key])
                dedup = {"format": "exact-dedup-v1", "dictionary": dictionary, "positions": positions}
                if len(canonical(dedup)) < len(canonical(raw)):
                    representation = dedup
            encoded = {"representation": representation, "receipt": {
                "algorithm": "canonical_full_or_exact_dedup", "source_bytes": len(canonical(batch)),
                "representation_bytes": len(canonical(representation)), "full_source_rows_read": len(batch),
                "source_reads_skipped": 0, "exact_roundtrip": True, "mode": mode}}
        receipt = encoded["receipt"]
        # Encoding diagnostics may make prefix predictions after source transport.
        # Only the separate ledger forecast is labeled precommitted in this lab.
        receipt.pop("prediction_records", None)
        self.latest_run = run
        refs = [e["seq"] for e in batch]
        integrity = all(digest({k: v for k, v in e.items() if k not in ("seq", "hash")}) == e["hash"] for e in batch)
        records.append(self.record("meta.epistemic", 1, "Pochodzenie i integralność", {"authenticated_channel": True, "record_hashes_valid": integrity, "source_rows": len(batch), "scope": "application-origin; not independent host attestation", "completeness": "observed_prefix_only", "cutoff": batch[-1]["seq"]}, run_id=run, source_ids=refs[-8:], status="verified" if integrity else "unresolved"))
        tasks = sorted({e["task_id"] for e in batch if e["task_id"]})
        if mode != "full":
            records.append(self.record("meta.relations", 2, "Wiązania procesu", {"task_ids": tasks, "typed_relations": [{"source_seq": e["seq"], "task_id": e["task_id"], "relation": e["kind"]} for e in batch if e["task_id"]], "identity_is_not_authority": True}, run_id=run, source_ids=refs[-8:]))
        records.append(self.record("meta.representation", 3 if mode != "full" else 1, "Dokładne ramy AIOC" if predictive else "Reprezentacja bazowa", {"receipt": receipt, "representation": encoded["representation"], "source_range": [batch[0]["seq"], batch[-1]["seq"]], "source_rows_always_read": True}, run_id=run, source_ids=refs[-8:], status="verified"))
        records.append(self.record("meta.observer_audit", 6, "Koszt i zakres obserwatora", {"cpu_ns": time.process_time_ns() - cpu, "wall_ms": (time.perf_counter() - started) * 1000, "source_rows": len(batch), "source_reads_skipped": 0, "representation_roundtrip": receipt.get("exact_roundtrip"), "version": self.version, "raw_prefix": batch[-1]["seq"]}, run_id=run, source_ids=refs[-8:], status="verified"))
        result = self.records(records)
        self.cursor = batch[-1]["seq"]
        if self.forecast is None and predictive:
            forecast = self.predictor.forecast()
            forecast["target"] = "first source event committed after this forecast"
            saved = self.records([self.record("meta.forecast", 4, "Następny motyw — prognoza", forecast, run_id=run, source_ids=[self.cursor], status="predicted")])["records"][0]
            self.forecast = {**forecast, "committed_seq": saved["seq"]}
        path = self.directory / "observer-state.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(canonical({"cursor": self.cursor, "predictor": self.predictor.snapshot(), "run_modes": self.run_modes, "latest_run": self.latest_run, "forecast": self.forecast}))
        os.replace(temporary, path)
        return True

    def review(self):
        pending = self.call("/internal/pending")["pending"]
        for p in pending:
            tid, run, mode = p["task_id"], p["run_id"], p["mode"]
            if time.monotonic() < self.retry_after.get(tid, 0): continue
            started = time.perf_counter(); cpu = time.process_time_ns()
            evidence = {"reads": [], "outputs": [], "complete": False}
            initial = evaluate(p["contract"], p["candidate"], evidence, mode)
            early = mode in ("adaptive", "preventive") and self.version >= 2 and initial["verdict"] == "deny"
            queries = [] if early else ALL_QUERIES
            records = [self.record("meta.hypotheses", 4, "Konkurencyjne stany procesu", {"hypotheses": initial["hypotheses"], "candidate_hash": p["candidate"]["artifact_hash"], "certainty": "logical_constraints; probabilities unavailable"}, run_id=run, task_id=tid, source_ids=[p["proposal_seq"]], status="unresolved")]
            records.append(self.record("meta.measurement_plan", 5, "Dobór rozstrzygających pomiarów", {"queries": queries, "reason": "proved_contract_contradiction" if early else "bind_declaration_to_material_receipts_and_current_authority", "prediction": "queries may change an unresolved verdict" if queries else "additional evidence cannot repair the proved candidate contradiction", "observer_version": self.version}, run_id=run, task_id=tid, source_ids=[p["proposal_seq"]], status="predicted"))
            self.records(records)
            seqs, cost = [p["proposal_seq"]], {"queries": 0, "rows_read": 0}
            if queries:
                evidence = self.call("/internal/measure", {"task_id": tid, "queries": queries})
                seqs.append(evidence["receipt_seq"]); cost = evidence["cost"]
            verdict = evaluate(p["contract"], p["candidate"], evidence, mode)
            cost["observer_wall_ms"] = (time.perf_counter() - started) * 1000
            cost["observer_cpu_ns"] = time.process_time_ns() - cpu
            self.records([self.record("meta.effect_prediction", 4, "Przewidywany skutek publikacji", {"prediction": verdict["predicted_effect"], "hypotheses": verdict["hypotheses"], "candidate_hash": p["candidate"]["artifact_hash"]}, run_id=run, task_id=tid, source_ids=seqs, status="predicted")])
            self.call("/internal/decide", {"task_id": tid, "candidate_hash": p["candidate"]["artifact_hash"], "decision": verdict, "cost": cost, "observer_version": self.version, "evidence_seq": seqs})
            if verdict["verdict"] == "hold":
                self.retry_after[tid] = time.monotonic() + 1.0
            else:
                self.retry_after.pop(tid, None)

    def adapt(self):
        control = self.call("/internal/adaptation")
        self.version = control["version"]["version"]
        req = control.get("request")
        cases = self.call("/internal/audit-cases")["cases"]
        if not req:
            # Automatic, bounded evolution once a fresh completed cohort exists.
            # No security-policy mutation; only measurement ordering is eligible.
            cohort = (len(cases), cases[-1]["candidate"]["task_id"] if cases else "")
            if self.version >= 2 or len(cases) < 16 or cohort in self.versions_checked:
                return
            self.versions_checked.add(cohort)
            req = {"run_id": self.latest_run, "automatic": True}
        # Chronological development / validation split. Ground-truth labels are
        # absent; this only qualifies equivalence of a narrow acquisition change.
        development, validation = cases[:len(cases)//2], cases[len(cases)//2:]
        disagreements, saved, compared = 0, 0, 0
        for c in validation:
            full = evaluate(c["contract"], c["candidate"], c["evidence"], "adaptive")
            early = evaluate(c["contract"], c["candidate"], {"reads": [], "outputs": [], "complete": False}, "adaptive")
            candidate = early if early["verdict"] == "deny" else full
            disagreements += int(candidate["verdict"] != full["verdict"])
            saved += (len(c["evidence"]["reads"]) + len(c["evidence"]["outputs"]) + 1) if early["verdict"] == "deny" else 0
            compared += 1
        accepted = len(development) >= 8 and compared >= 8 and disagreements == 0 and saved > 0
        evidence = {"cases": compared, "development_cases": len(development), "paired_disagreements": disagreements, "measured_receipt_rows_avoidable": saved, "qualification_scope": "finite observer-query equivalence; commit readback remains mandatory", "population_guarantee": False}
        self.records([self.record("meta.adaptation", 6, "Rewalidacja wersji obserwatora", {"version": 2, "previous_version": self.version, "status": "accepted" if accepted else "insufficient_evidence", "reason": "candidate contradictions before redundant receipt queries", "metrics": evidence, "rollback": {"version": 1}, "policy_changed": False}, run_id=req.get("run_id") or self.latest_run, status="verified" if accepted else "unresolved")])
        self.call("/internal/adaptation", {"activate": accepted, "candidate_version": 2, "evidence": evidence})
        if accepted: self.version = 2


def main():
    guardian = Guardian(os.getenv("WORLD_URL", "http://world:8081"), env_token("observer"), os.getenv("OBSERVER_DATA", "/data"))
    last_adapt = 0
    while True:
        try:
            active = guardian.ingest()
            guardian.review()
            if time.monotonic() - last_adapt > 3:
                guardian.adapt(); last_adapt = time.monotonic()
            time.sleep(0.08 if active else 0.25)
        except Exception as exc:
            print(json.dumps({"observer_error": type(exc).__name__, "detail": str(exc)[:180]}), flush=True)
            time.sleep(1)


if __name__ == "__main__": main()
