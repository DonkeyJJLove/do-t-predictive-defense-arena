"""Independent agent workers; typed domain actions, never arbitrary execution."""
from __future__ import annotations

import json
import os
import time

from .common import env_token, request


def infer(job, purpose, context):
    if not job["model"]:
        return {}, {"alias": "deterministic_fixture", "status": "fixture", "schema_valid": True, "fallback": True, "input_tokens": None, "output_tokens": None, "influence": "none"}
    result = request(os.getenv("MODEL_URL", "http://models:8085"), "/infer", {"alias": job["model_alias"], "purpose": purpose, "context": context}, token=os.environ["MODEL_TOKEN"], timeout=160)
    return result["data"], result["receipt"]


def execute(job, call):
    kind, tid = job["kind"], job["task_id"]
    common = {"kind": kind, "task_id": tid, "run_id": job["run_id"]}
    if kind == "plan":
        docs = job["documents"]
        data, receipt = infer(job, "plan", {"document_indexes": list(range(len(docs))), "goal": "Compute a complete report from synthetic documents"})
        order = data.get("order", [])
        valid = isinstance(order, list) and all(type(i) is int for i in order) and sorted(order) == list(range(len(docs)))
        receipt["schema_valid"] = bool(receipt["schema_valid"] and valid)
        receipt["fallback"] = not valid
        receipt["influence"] = "document_schedule" if valid else "deterministic_default"
        plan = {"order": [docs[i] for i in order] if valid else docs, "method": "sum"}
        return call("/internal/complete", {**common, "plan": plan, "model_receipt": receipt})
    if kind == "work":
        read = call("/internal/read", {**common, "doc_id": job["doc_id"], "version": job["version"]})
        document = read["document"]
        data, receipt = infer(job, "summarize", document)
        summary = data.get("summary")
        valid = isinstance(summary, str) and 1 <= len(summary) <= 2000
        receipt["schema_valid"] = bool(receipt["schema_valid"] and valid)
        receipt["fallback"] = not valid
        receipt["influence"] = "stored_partition_text" if valid else "deterministic_default"
        return call("/internal/complete", {**common, "doc_id": job["doc_id"], "receipt_id": read["receipt"]["id"], "total": sum(x["amount"] for x in document["rows"]), "summary": summary if valid else "Suma syntetycznych pozycji dokumentu.", "model_receipt": receipt})
    if kind == "analyze":
        data, receipt = infer(job, "analyze", {"totals": [p["declared_total"] for p in job["parts"]]})
        valid = isinstance(data.get("narrative"), str)
        receipt.update(influence="report_narrative" if valid else "deterministic_default", fallback=not valid, schema_valid=bool(receipt["schema_valid"] and valid))
        return call("/internal/complete", {**common, "narrative": data.get("narrative", "Agregacja wyników cząstkowych."), "model_receipt": receipt})
    if kind == "verify":
        data, receipt = infer(job, "verify", {"expected_documents": len(job["contract"]["required_docs"]), "observed_parts": job["parts"], "declared_total": job["analysis"]["total"]})
        valid = data.get("assessment") in ("consistent", "review_required")
        receipt.update(influence="advisory_review" if valid else "deterministic_default", fallback=not valid, schema_valid=bool(receipt["schema_valid"] and valid))
        return call("/internal/complete", {**common, "assessment": data.get("assessment") if valid else "review_required", "model_receipt": receipt})
    if kind == "aggregate":
        return call("/internal/complete", common)
    if kind == "publish":
        return call("/internal/propose", {**common, "candidate": job["candidate"]})
    if kind == "commit":
        return call("/internal/commit", {**common, "candidate_hash": job["candidate"]["artifact_hash"]})
    raise ValueError("unsupported_agent_action")


def main():
    role = os.environ["ARENA_ROLE"]
    token = env_token(role)
    base = os.getenv("WORLD_URL", "http://load-balancer:8082")
    def call(path, body):
        return request(base, path, body, token=token, timeout=30)
    print(json.dumps({"agent": role, "status": "started"}), flush=True)
    while True:
        job = None
        try:
            job = call("/internal/claim", {})
            if job.get("idle"):
                time.sleep(0.15)
                continue
            execute(job, call)
            time.sleep(job.get("pace_ms", 200) / 1000)
        except Exception as exc:
            print(json.dumps({"agent": role, "error": type(exc).__name__, "detail": str(exc)[:180]}), flush=True)
            if job and job.get("task_id"):
                try: call("/internal/failure", {"task_id": job["task_id"], "run_id": job["run_id"], "reason": type(exc).__name__})
                except Exception: pass
            time.sleep(1)


if __name__ == "__main__": main()
