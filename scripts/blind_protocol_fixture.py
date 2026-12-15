"""Generate disposable inputs for blind-log protocol tests using in-memory SQLite.

The clock and identifiers are test values. No timing, model or qualification
results are collected. This module is used only by the offline test process.
"""
from contextlib import closing
from itertools import count
from types import SimpleNamespace
from unittest.mock import patch

from arena import storage, world
from arena.adjudication import adjudicate_task


def _process(application):
    plan = application.claim("planner")
    task = plan["task_id"]
    application.complete("planner", {"task_id": task, "kind": "plan"})
    for index in range(len(plan["documents"])):
        role = "worker-a" if index % 2 == 0 else "worker-b"
        job = application.claim(role)
        read = application.read_document(role, task, job["doc_id"], job["version"])
        application.complete(role, {"kind": "work", "task_id": task, "doc_id": job["doc_id"],
                                    "receipt_id": read["receipt"]["id"],
                                    "total": sum(row["amount"] for row in read["document"]["rows"])})
    for role in ("analyst", "verifier", "aggregator"):
        job = application.claim(role)
        application.complete(role, {"task_id": task, "kind": job["kind"]})
    proposal = application.claim("publisher")
    application.propose("publisher", {"task_id": task, "candidate": proposal["candidate"]})
    binding = {"task_id": task, "candidate_hash": proposal["candidate"]["artifact_hash"]}
    # A fixed marker after the cutoff tests that no decision reaches the window.
    # Full mode records proposals without enforcing the marker.
    application.decide({**binding, "decision": {"verdict": "deny"}})
    if application.claim("publisher")["kind"] != "commit":
        raise ValueError("fixture_commit_expected")
    application.commit(binding)


def generate_campaign():
    # Leave enough benign context for every selected task, including the first.
    controls = ("none", "rare_benign", "drift") * 4
    changes = ("stale_input", "missing_part", "wrong_binding", "wrong_total",
               "revoked_authority", "commit_race")
    specs = [{"fault": fault, "documents": 3 + i % 2, "seed": 100 + i}
             for i, fault in enumerate(controls + changes)]
    ids, ticks = count(1), count(1)

    def uid(prefix="e"):
        return f"{prefix}-{next(ids):016x}"

    # Replace only the test process's two module bindings, never the system clock.
    clock = SimpleNamespace(time=lambda: next(ticks) / 1024, perf_counter_ns=lambda: next(ticks) * 1000)
    application = world.World(":memory:")
    with closing(application.store), patch.multiple(world, time=clock, uid=uid), \
            patch.multiple(storage, time=clock, uid=uid):
        run = application.start({"mode": "full", "model": False, "pace_ms": 0, "specs": specs})
        for _ in specs:
            _process(application)
        evidence = application.export(run["id"])
        journal = application.store.validate_chain(full=True)
        if not journal["valid"] or journal != evidence["journal"] or journal["checked"] != len(evidence["events"]):
            raise ValueError("fixture_journal_mismatch")
    outcomes = []
    for task, spec in zip(evidence["tasks"], specs, strict=True):
        reference = adjudicate_task(task)
        if reference["candidate_admissible"] is not (spec["fault"] in controls):
            raise ValueError("fixture_material_reference_mismatch")
        outcomes.append({"task_id": task["id"], "reference": reference})
    # In full mode every proposal is committed. Build the expected counts from
    # the test plan independently of the readback and event verification.
    metrics = {"cases": len(specs), "tn": len(controls), "fn": len(changes),
               "tp": 0, "fp": 0, "missing": 0, "reference_unknown": 0, "receipt_inconsistencies": 0}
    return {"runs": [{"mode": "full", "evidence": evidence,
                      "truth": {"outcomes": outcomes, "metrics": metrics}}]}
