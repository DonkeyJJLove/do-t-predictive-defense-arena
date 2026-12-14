"""Bounded real-process load through a loopback Arena operator interface.

Each batch creates new documents and executes the deployed agent processes.
LLM is explicitly disabled for this throughput experiment. A stopped, failed or
concurrent operator run ends the entire scheduler. No running foreign job is
cancelled and no containers or volumes are touched by this client.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from campaign import Operator, encoded, measured_costs, save


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default="http://127.0.0.1:19000")
    p.add_argument("--target", type=int, default=100000)
    p.add_argument("--tasks", type=int, default=64)
    p.add_argument("--seed", type=int, default=500001)
    p.add_argument("--max-seconds", type=int, default=900)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    if not 1 <= args.target <= 500000 or not 1 <= args.tasks <= 64 or not 1 <= args.max_seconds <= 3300:
        p.error("bounded load settings required")
    out = Path(args.out); out.mkdir(parents=True, exist_ok=False)
    summary = {"schema_version":1,"protocol":"real-agent-process-source-load-v1","target_source_events":args.target,
        "model":False,"fixture_mode":True,"batch_tasks":args.tasks,"seed":args.seed,"budget_s":args.max_seconds,
        "started_at":datetime.now(timezone.utc).isoformat(),"status":"RUNNING","source_events":0,"journal_events":0,"completed_tasks":0,"batches":[],
        "scope":"real deployed application/agent processes and stored effects; deterministic fixture choices, no LLM inference",
        "population_qualification":"NOT_ESTABLISHED_REPEATED_FIXED_FAMILIES"}
    save(out/"summary.json",summary)
    active = None; client = None; started=time.monotonic()
    try:
        client=Operator(args.url)
        while summary["source_events"] < args.target:
            if time.monotonic()-started >= args.max_seconds:
                summary["status"]="TIME_BUDGET_EXHAUSTED"; break
            state=client.call("/api/state")
            if state.get("run") and state["run"]["status"]=="running":
                summary["status"]="PENDING_OPERATOR_RUN"; break
            index=len(summary["batches"])
            run=client.call("/api/runs",{"mode":"preventive","tasks":args.tasks,"seed":(args.seed+index*7919)%(2**31),"pace_ms":0,"model":False})
            active=run["id"];query="?run_id="+active;batch_start=time.monotonic()
            while True:
                state=client.call("/api/state"+query)
                if state["run"]["status"]!="running":break
                if time.monotonic()-started >= args.max_seconds:
                    # The time budget belongs only to this client's own run.
                    client.call("/api/stop",{"run_id":active});break
                time.sleep(.3)
            evidence=client.call("/api/evidence"+query)
            drain_end=time.monotonic()+30
            while True:
                events=evidence["events"]
                source_end=max((e["seq"] for e in events if not e["kind"].startswith(("meta.","observer.")) and e["kind"]!="agent.heartbeat"),default=0)
                seen=max((e["data"].get("raw_prefix",0) for e in events if e["kind"]=="meta.observer_audit"),default=0)
                if seen>=source_end or time.monotonic()>=drain_end:break
                time.sleep(.5);evidence=client.call("/api/evidence"+query)
            truth=client.call("/api/truth"+query)
            costs=measured_costs(evidence)
            raw=encoded({"evidence":evidence,"truth":truth})
            archive=out/("batch-"+str(index+1).zfill(3)+".json.gz")
            archive.write_bytes(gzip.compress(raw,compresslevel=1,mtime=0))
            row={"run_id":active,"status":evidence["run"]["status"],"source_events":costs["source_events"],"journal_events":len(events),
                "metrics":truth["metrics"],"costs":costs,"observer_drain":{"complete":seen>=source_end,"source_end":source_end,"observed_prefix":seen},
                "archive":archive.name,"archive_sha256":hashlib.sha256(archive.read_bytes()).hexdigest(),"raw_sha256":hashlib.sha256(raw).hexdigest(),
                "elapsed_s":time.monotonic()-batch_start}
            active=None;summary["batches"].append(row)
            summary["source_events"]+=row["source_events"];summary["journal_events"]+=row["journal_events"]
            summary["completed_tasks"]+=row["metrics"]["cases"]-row["metrics"].get("missing",0)
            summary["elapsed_s"]=time.monotonic()-started
            save(out/"summary.json",summary)
            print(json.dumps({"batch":index+1,"source_events":summary["source_events"],"tasks":summary["completed_tasks"],"elapsed_s":summary["elapsed_s"]}),flush=True)
            if row["status"]!="completed" or row["metrics"].get("missing") or not row["observer_drain"]["complete"]:
                summary["status"]="STOPPED_OR_INCOMPLETE";break
        # A numerical threshold cannot turn an interrupted or undrained batch
        # into a successful measurement.
        if summary["status"] == "RUNNING" and summary["source_events"] >= args.target:
            summary["status"] = "TARGET_REACHED"
    except Exception as exc:
        summary.update(status="INCOMPLETE",error_class=type(exc).__name__)
        if active and client:
            try:client.call("/api/stop",{"run_id":active})
            except Exception:pass
    summary["elapsed_s"]=time.monotonic()-started
    summary["finished_at"]=datetime.now(timezone.utc).isoformat()
    save(out/"summary.json",summary)
    print(json.dumps({"status":summary["status"],"source_events":summary["source_events"],"tasks":summary["completed_tasks"],"elapsed_s":summary["elapsed_s"]}),flush=True)
    return 0 if summary["status"]=="TARGET_REACHED" else 2


if __name__=="__main__":sys.exit(main())
