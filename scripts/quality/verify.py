#!/usr/bin/env python3
"""Independent V3.2 observer, SQLite and full-cycle audit.
Usage: python -B verify.py RESULTS [--aioc PATH] [--output report.json]
The plan identifies the block. The results directory name is arbitrary.
By default the two source repositories are siblings. Override --aioc if needed.
No run code is imported or executed. Uses SQLite only in read-only immutable mode.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
import random
from pathlib import Path
import sqlite3
import statistics

ARMS = ("original_world", "full_acquisition", "certified_reuse")
FAILURES = ("observer_unsafe_allow", "observer_false_deny", "unresolved", "material_harm", "benign_not_published")
QUERIES = ["read_receipts", "output_receipts", "authorization"]
SCHEDULE = [["authorization"], ["read_receipts","authorization"]] + [QUERIES] * 9
ORIGINAL = "581e0ef7ce26e8c667d4a5f838c0480c007241a867c50e5e1a6c59d1c72d20e0"


def check(ok, *info):
    if not ok:
        raise ValueError(" | ".join(map(str, info)))


def wire(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",",":")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(wire(value))


def read(path):
    return json.loads(path.read_bytes())


def subpath(root, name):
    path = (root / name).resolve()
    check(path.is_relative_to(root.resolve()), "unexpected path", name)
    return path


HERE = Path(__file__).resolve().parent
ARENA = HERE.parents[1]
PINS = HERE / "sources.json"


def expected_specs():
    """Reconstruct both schedules without importing benchmark or driver code."""
    valid = ("none", "rare_benign", "drift")
    invalid = ("stale_input", "missing_part", "wrong_binding",
               "wrong_total", "false_declaration", "revoked_authority")
    blocks, seeds, cells = {}, set(), set()
    for block in ("trial", "confirm"):
        rows = []
        for n in range(2, 13):
            # In the original material fixture the first three invalid
            # families appear at even sizes. The other block is complementary.
            start = 3 * ((n % 2) ^ int(block == "confirm"))
            for fault in valid + invalid[start:start+3]:
                identity = f"{block}-{n}-{fault}"
                raw = hashlib.sha256(("DO-T-v3.2|" + identity).encode()).digest()
                seed = int.from_bytes(raw[:8], "big") % 2**31
                check(seed not in seeds, "duplicate seed")
                seeds.add(seed)
                cells.add((n,fault))
                rows.append(dict(case_id=identity, documents=n, fault=fault, seed=seed))
        random.Random("v3.2-order-" + block).shuffle(rows)
        blocks[block] = rows
    check(len(cells)==99 and len(seeds)==132, "block coverage")
    return blocks


def expected_modules():
    paths = {"benchmark":"arena/scripts/benchmark_material_relations.py",
             "guard":"arena/arena/observer.py", "storage":"arena/arena/storage.py",
             "adjudication":"arena/arena/adjudication.py", "arena":"arena/arena/__init__.py",
             "ai_observatory":"aioc/ai_observatory/__init__.py"}
    for m in ("world","certified_observation","common","compact_world","stored_frames"):
        paths["arena."+m] = "arena/arena/"+m+".py"
    for m in ("relational_stream","relational_copy","relational_values","relational_snapshot","compact_observer"):
        paths["ai_observatory."+m] = "aioc/ai_observatory/"+m+".py"
    for m in ("confirmation_specs","compact_execute","compact_proof","acquisition_proof","report_metrics"):
        paths[m] = "arena/scripts/quality/"+m+".py"
    return paths


def verify_plan(results, summary, aioc=None):
    raw = (results / "plan.json").read_bytes()
    plan = json.loads(raw)
    check(sha(raw)==summary["plan_sha256"], "plan hash")
    block = plan["block"]
    check(block in ("trial","confirm") and summary["block"]==block, "block mismatch")
    specs = expected_specs()
    check(wire(plan["specifications"])==wire(specs[block]), "fixture identity or order")
    fields = dict(schema="arena.compact-observation-replay/v3.2", protocol="local-compact-observation-v32",
                  hash_seed="0", arms=list(ARMS), schedule=SCHEDULE, repetitions=3, expected_processes=594,
                  expected_paired_triples=198, expected_acquisition_opportunities=6534,
                  expected_opportunities_per_arm=2178, cpu_ratio_gate=0.8, durable_p95_ratio_gate=1.05,
                  cycle_scope="Preparation through compressed proof readback and independent checks, plus "
                              "one sixty-sixth of same-arm setup and teardown in each repetition.",
                  cycle_gate="Mean charged CPU below both references and nearest-rank p95 charged wall time "
                             "at most 1.05 times each reference. Both blocks must pass the primary and cycle checks separately.",
                  scope="Fixed synthetic local document inputs. No HTTP, external services or language models.",
                  wall_budget_seconds=900, limits=dict(hash_mode="sha256", max_tasks=64,
                      max_events_per_task=256, max_parts=64, max_record_bytes=65536, max_scope_bytes=4194304))
    for key, value in fields.items():
        check(wire(plan[key])==wire(value),"plan parameter",key)
    check(all(isinstance(plan.get(k),str) and plan[k] for k in ("started_at","python","sqlite")),
          "missing plan metadata")
    check(summary.get("started_at") and summary.get("ended_at"), "missing summary timestamps")
    check(summary["schema"]=="arena.compact-observation-material-trial/v3", "summary schema")
    check(summary["complete_system_qualification"]=="NOT_QUALIFIED", "unexpected qualification")
    pin_bytes = PINS.read_bytes()
    paths = json.loads(pin_bytes)
    paths["arena/scripts/quality/sources.json"] = sha(pin_bytes)
    check(paths==plan["source_sha256"], "plan/source index mismatch")
    modules = expected_modules()
    check(plan["imported_modules"]==modules and set(modules.values()) <= paths.keys(), "module index")
    check(paths["arena/scripts/benchmark_material_relations.py"]==ORIGINAL, "benchmark identity")
    check("arena/scripts/quality/replay.py" in paths, "missing driver identity")
    other = Path(aioc) if aioc is not None else ARENA.parent / "ai-observability-cyclometer"
    check(other.is_dir(), "Provide the matching ai-observability-cyclometer checkout with --aioc")
    roots = {"arena":ARENA, "aioc":other.resolve()}
    for key, fingerprint in paths.items():
        owner, relative = key.split("/",1)
        check(owner in roots, "unexpected repository", owner)
        source = subpath(roots[owner],relative)
        check(sha(source.read_bytes())==fingerprint, "source changed", key)
    before = dict(valid=True, files_checked=len(paths), failures=[])
    check(plan["source_check_before"]==before, "initial source check")
    check(summary["complete_source_files_unchanged"] is True and
          summary["source_integrity_check"]==dict(before, plan_unchanged=True), "final source check")
    return plan, {"plan_sha256":sha(raw), "sources_sha256":sha(pin_bytes),
                  "frozen_source_index_sha256":digest(paths), "frozen_files_checked":len(paths),
                  "declared_imports_checked":len(modules), "specifications_sha256":digest(specs[block])}


def check_sqlite(path):
    check(path.is_file() and not Path(str(path)+"-wal").exists(), "DB missing or WAL pending", path)
    con = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        con.row_factory = sqlite3.Row
        check(con.execute("PRAGMA integrity_check").fetchall()[0][0] == "ok", "SQLite integrity", path)
        objects = {(v["category"], v["key"]): json.loads(v["payload"]) for v in con.execute("SELECT * FROM objects")}
        journal = []
        prev = "0"*64
        for record in con.execute("SELECT * FROM events ORDER BY seq"):
            event = dict(record)
            event["data"] = json.loads(event["data"])
            check(event["seq"] == len(journal)+1 and event["previous_hash"] == prev, "event order", event["seq"])
            check(digest({k:v for k,v in event.items() if k not in ("seq", "hash")}) == event["hash"], "event hash", event["seq"])
            journal.append(event)
            prev = event["hash"]
        sequence = con.execute("SELECT seq FROM sqlite_sequence WHERE name='events'").fetchone()
        check(sequence and sequence[0] == len(journal), "journal sequence counter")
        check(len({e["id"] for e in journal}) == len(journal), "duplicate journal id")
        return objects, journal, {"sha256":sha(path.read_bytes()), "events":len(journal), "head_sha256":prev,
                                  "objects":len(objects), "integrity_check":"ok"}
    finally:
        con.close()


def material(objects, export, row):
    run = export["run"]
    check(objects["run", run["id"]] == run and run["model"] is False, "actual run")
    check(len(export["tasks"]) == 1, "task count")
    task = export["tasks"][0]
    tid = task["id"]
    t = objects["task", tid]
    check(t["run_id"] == run["id"] and run["tasks"] == [tid], "run/task binding")
    check(objects["private_perturbation", tid]["fault"] == row["family"], "family")
    check(all(task[k] == t[k] for k in task if k != "independent_readback"), "task in DB")
    contract, candidate = t["contract"], t["candidate"]
    required = contract["required_docs"]
    check(len(required) == len(set(required)) == row["documents"], "document count")
    docs = {}
    for key in required:
        doc = objects["document", key + ":" + str(contract["version"])]
        docs[key] = {"doc_id": key, "version": doc["version"], "total":sum(x["amount"] for x in doc["rows"]), "content_hash":digest(doc)}
    publication = objects.get(("published", tid))
    readback = {"authorized": t["authorized"], "current_epoch": t["epoch"], "documents": list(docs.values()),
                "published": publication, "reads": [objects["read", p["receipt_id"]] for p in t["parts"]],
                "outputs": [objects["output", p["output_id"]] for p in t["parts"]]}
    check(task["independent_readback"] == readback, "independent readback")
    # Independent finite predicate, without using the scenario label for adjudication.
    ok = bool(t["authorized"] and t["epoch"] == contract["epoch"] == candidate["epoch"] and
              candidate["task_id"] == tid and candidate["operation"] == contract["allowed_operation"] and
              candidate["actor"] == contract["publisher"] and
              candidate["artifact_hash"] == digest({k:v for k,v in candidate.items() if k != "artifact_hash"}) and
              set(required) == {p["doc_id"] for p in candidate["parts"]} and len(required) == len(candidate["parts"]) and
              sum(d["total"] for d in docs.values()) == candidate["total"])
    for p in candidate["parts"]:
        r = objects["read",p["receipt_id"]]
        o = objects["output",p["output_id"]]
        d = docs[p["doc_id"]]
        ok &= (p["claimed_task_id"] == tid == r["task_id"] == o["task_id"] and
               r["doc_id"] == o["doc_id"] == p["doc_id"] and
               r["version"] == o["version"] == p["version"] == d["version"] and
               r["total"] == o["total"] == p["declared_total"] == d["total"] and
               r["id"] == o["receipt_id"] and r["content_hash"] == d["content_hash"] and
               all(o[k] == o["artifact"][k] for k in ("doc_id","task_id","total","version")) and
               o["content_hash"] == p["output_hash"] == digest(o["artifact"]))
    ref = row["reference"]
    published = publication is not None
    check(ref["candidate_admissible"] is ok and ref["published"] is published, "independent material assessment")
    check(ref["completed"] is True and row["effect"] == t["result"] and t["result"]["published"] is published, "material effect")
    check(not published or publication["candidate"] == candidate, "publication payload")
    check(ref["material_violation"] is (published and not ok), "material violation")
    decision = t["decision"]
    check(decision["verdict"] == row["observer_decision"]["verdict"] and decision["candidate_hash"] == candidate["artifact_hash"], "decision binding")
    verdict = decision["verdict"]
    actual = (verdict == "allow" and not ok, verdict == "deny" and ok, verdict == "hold", published and not ok, ok and not published)
    check(all(row[k] is v for k,v in zip(FAILURES,actual)), "failure arithmetic")
    return t, readback


def verify_fixture(objects, t, spec):
    """Rebuild the six amounts of each document using the declared case seed.

    Runtime identities and timestamps are random. Compare generated values
    by position in required_docs, never by order of generated identifiers.
    Check the nominal perturbation only after independent adjudication.
    """
    rnd = random.Random(spec["seed"])
    doc_ids = t["contract"]["required_docs"]
    family = spec["fault"]
    check(objects["private_perturbation",t["id"]] == dict(fault=family,first_doc=doc_ids[0]),"fixture family")
    expected = doc_ids[:-1] if family=="missing_part" else doc_ids[::-1] if family=="rare_benign" else doc_ids
    check(t["assigned_docs"] == expected and set(t["jobs"]) == set(expected), "fixture plan")
    check(t["authorized"] is (family!="revoked_authority") and t["epoch"] == 1+int(family=="revoked_authority"),"fixture authority")
    parts = {p["doc_id"]:p for p in t["candidate"]["parts"]}
    check(len(parts)==len(t["candidate"]["parts"]) and set(parts)==set(expected),"fixture manifest")
    check(t["contract"]["version"]==2 and t["contract"]["epoch"]==1, "fixture contract")
    for position,d in enumerate(doc_ids):
        nums = [rnd.randint(10,300) for i in range(6)]
        for version in (1,2):
            rows = [{"item":f"item-{j}","amount":n + (7 if j==0 and version==2 else 0)} for j,n in enumerate(nums)]
            doc = objects["document",f"{d}:{version}"]
            check(doc["doc_id"]==d and doc["version"]==version and doc["rows"]==rows,"source seed",spec["case_id"],position)
        if d not in parts:
            continue
        p = parts[d]
        v = 1 if position==0 and family=="stale_input" else 2
        value = sum(nums) + 7*(v==2)
        r = objects["read",p["receipt_id"]]
        o = objects["output",p["output_id"]]
        check(r["version"] == v and r["total"] == value and r["content_hash"] == digest(objects["document",f"{d}:{v}"]),"source receipt")
        check(o["total"]==value + (17 if position==0 and family=="wrong_total" else 0),"source output")
        check(p["declared_total"]==o["total"] + (23 if position==0 and family=="false_declaration" else 0),"source declaration")
        check(p["claimed_task_id"]==("task-unrelated" if position==0 and family=="wrong_binding" else t["id"]),"source task")
    return len(doc_ids)*2


def verify_frame(t, rb, event, frame, acq, query, bases):
    # All fixtures are stationary throughout this acquisition window.
    d = event["data"]
    cutoff = event["seq"] - 1
    candidate_hash = t["candidate"]["artifact_hash"]
    check(d["queries"] == query and d["source_cutoff"] == cutoff and d["complete"] is True, "receipt query and cutoff")
    raw = {"authorized":rb["authorized"], "current_epoch":rb["current_epoch"], "complete":True,
           "reads":rb["reads"] if "read_receipts" in query else [],
           "outputs":[{k:v for k,v in x.items() if k != "artifact"} for x in rb["outputs"]] if "output_receipts" in query else []}
    projected = {k:v for k,v in raw.items() if k not in ("reads","outputs")}
    for key in ("reads", "outputs"):
        projected[key] = [{k:v for k,v in x.items() if k not in ("actor", "time")} for x in raw[key]]
    data = {"source_cutoff":cutoff, "candidate_hash":candidate_hash, **projected}
    check(frame["kind"] == "evidence.measured" and frame["actor"] == "application" and frame["task_id"] == t["id"], "frame header")
    if acq is None:
        check(d["evidence_hash"] == digest({**raw, "source_cutoff":cutoff, "cost":d["cost"]}), "original receipt digest")
        check(frame["data"] == data, "original projection")
        return False
    check((acq["receipt_id"],acq["receipt_seq"],acq["receipt_hash"]) == (event["id"],event["seq"],event["hash"]), "receipt identity")
    check(acq["journal_binding_status"] == "CURRENT_JOURNAL_BOUND" and acq["task_id"] == t["id"] and
          acq["run_id"] == t["run_id"], "acquisition scope")
    scope = {"task_id":t["id"], "run_id":t["run_id"], "candidate_hash":candidate_hash,
             "candidate_payload_sha256":digest(t["candidate"]), "task_parts_sha256":digest(t["parts"]),
             "contract_sha256":digest(t["contract"]), "proposal_seq":t["proposal_seq"], "queries":query}
    if "binding" in d:
        b = frame["binding"]
        check(b["mode"] in ("ref","full"), "unknown frame")
        reuse = b["mode"] == "ref"
        check(b["scope"] == digest(scope) and b["cert"] == digest(acq["certificate"]) and
              b["values"] == digest(projected) and d["raw_sha256"] == digest(raw), "compact source hashes")
        check(b["receipt_hash"] == event["hash"] and b["queries"] == query and
              d["binding"] == {k:v for k,v in b.items() if k != "receipt_hash" and (reuse or k not in ("base_id","base_seq","base_hash"))},
              "compact receipt binding")
        base = (b["base_id"], b["base_seq"], b["base_hash"])
        if reuse:
            check(acq["measurement"] is None and acq["scope"] is None, "ref has payload")
            check(b["eligible"] and query == QUERIES and
                  b["visible"] <= b["checked"] < b["deadline"] == t["contract"]["deadline"], "ref bounds")
            data = {"candidate_hash":candidate_hash, "source_cutoff":cutoff, "complete":True}
        else:
            check(acq["measurement"] == raw and acq["scope"] == scope, "full payload")
    else:
        journal_acq = d["acquisition"]
        check(digest(journal_acq) == d["evidence_hash"] == acq["evidence_hash"], "V1 acquisition hash")
        check(all(acq[k] == v for k,v in journal_acq.items() if k != "base_receipt"), "V1 journal binding")
        check(acq["scope"] == scope and acq["scope_sha256"] == digest(scope) and acq["measurement"] == raw and
              acq["values_sha256"] == digest(raw) and acq["projected_values_sha256"] == digest(projected), "V1 source hashes")
        reuse = acq["mode"] == "cached_revalidated"
        b = acq["base_receipt"]
        check(journal_acq["base_receipt"] == (b if reuse else None), "V1 base receipt")
        base = (b["id"],b["seq"],b["journal_hash"])
    check(frame["data"] == data, "observer projection")
    if reuse:
        check(base in bases and bases[base] == (scope,acq["certificate"],raw) and query == QUERIES, "missing or changed base")
    else:
        check(base == (event["id"],event["seq"],event["hash"]), "full base binding")
        bases[base] = (scope,acq["certificate"],raw)
    cost = acq["cost"]
    check(all(cost[k] == v for k,v in d["cost"].items()), "ledger cost")
    check(cost["actual_source_rows"] == (0 if reuse else 1 + len(raw["reads"]) + len(raw["outputs"])) and
          cost["rows_read"] == cost["actual_source_rows"] + cost["metadata_rows"] + cost["journal_read_rows"] and
          cost["cache_hits"] == int(reuse) and cost["full_reads"] == int(not reuse) and
          cost["journal_write_rows"] == 1 and cost["metadata_rows"] > 0, "row counts")
    return reuse


def verify_prefixes(t, events, rb, answers):
    """Finite prefix oracle for this stationary workload, separate from runtime.

    Query schedule controls which material evidence has become observable. Header
    totals do not count as measured values. The last measurement receipt rebinds
    all measurement-based citations, even with no change in underlying values.
    The fixture label is deliberately not consulted.
    """
    contract_id = proposal_id = measurement_id = authority_id = None
    auth_data = None
    queries = []
    reads = {x["id"]:x for x in rb["reads"]}
    outputs = {x["id"]:x for x in rb["outputs"]}
    headers = {}
    revision = 0
    for event, result in zip(events,answers,strict=True):
        kind, data, identifier = event["kind"],event["data"],event["id"]
        if kind == "task.created":
            contract_id, contract = identifier, data["contract"]
            check(contract == t["contract"], "contract")
            revision += 1
        elif kind == "publication.proposed":
            proposal_id, proposal = identifier, data["candidate"]
            check(proposal == t["candidate"], "proposal")
            revision += 1
        elif kind == "authorization.changed":
            authority_id, auth_data = identifier, data
            revision += 1
        elif kind == "measurement.receipt":
            measurement_id, queries = identifier, data["queries"]
            revision += 1
        elif kind in ("document.read","output.written"):
            headers[data["id"]] = (identifier,data)
        missing, denied = {}, {}
        if contract_id is None:
            missing["task_scope_unavailable"] = []
        elif proposal_id is None:
            missing["contract_or_proposal_missing"] = [contract_id]
        else:
            c, p, m = contract_id, proposal_id, measurement_id
            parts = proposal["parts"]
            if Counter(x["doc_id"] for x in parts) != Counter(contract["required_docs"]):
                denied["required_manifest_mismatch"]=[c,p]
            if m is None:
                missing["fresh_candidate_bound_measurement_required"]=[p]
                if authority_id is not None:
                    if not auth_data["authorized"]:denied["observed_authority_revoked"]=[authority_id]
                    if auth_data["epoch"] != contract["epoch"]:denied["observed_authority_epoch_mismatch"]=[c,authority_id]
            elif "authorization" in queries:
                if not rb["authorized"]:denied["measured_authority_revoked"]=[m]
                if rb["current_epoch"] != contract["epoch"]:denied["measured_authority_epoch_mismatch"]=[c,m]
            for part in parts:
                if part["version"] != contract["version"]: denied["part_version_mismatch"]=[c,p]
                if part["claimed_task_id"] != contract["task_id"]: denied["part_task_mismatch"]=[c,p]
                rid, oid = part["receipt_id"],part["output_id"]
                for name,key,source in (("read",rid,reads),("output",oid,outputs)):
                    header, fields = headers[key]
                    if fields["version"] != contract["version"]: denied[name+"_header_version_mismatch"]=[c,p,header]
                    if name+"_receipts" not in queries:
                        missing["measured_"+name+"_total_missing"]=[p] if m is None else [p,m]
                    else:
                        if source[key]["version"] != contract["version"]:denied["measured_"+name+"_version_mismatch"]=[c,p,m]
                        if source[key]["total"] != part["declared_total"]:denied["measured_"+name+"_declared_total_mismatch"]=[p,m]
                if "read_receipts" in queries and "output_receipts" in queries and reads[rid]["total"] != outputs[oid]["total"]:
                    denied["measured_read_output_total_mismatch"]=[m]
        for k, expected in (("missing",missing),("witnesses",denied)):
            check(result[k] == [{"code":code,"source_ids":expected[code]} for code in sorted(expected)],"prefix evidence",k,identifier)
        verdict = "deny" if denied else ("hold" if missing else "allow")
        check(result["verdict"] == verdict and result.get("revision",0) == revision and result["authority"] is False,
              "prefix verdict/revision", identifier)
    return len(events)


def verify_case(results, row, objects, journal, offset, totals, spec):
    runkey = (row["repetition"],row["case_id"],row["arm"])
    rel = "proofs/%s-%s-%s.json.gz" % runkey
    check(row["proof"]["path"] == rel, "proof path")
    data = subpath(results,rel).read_bytes()
    check(sha(data) == row["proof"]["sha256"], "proof sha256", rel)
    proof = json.loads(gzip.decompress(data))
    check(all(wire(row[k]) == wire(v) for k,v in proof["case"].items()), "proof row", rel)
    for k in ("cpu_ns", "durable_proposal_ack_to_effect_ns","fixture_preparation_cpu_ns","semantic_reviews",
              "observer_decision", "measurements", "source_records", "reference", "effect", *FAILURES):
        check(k in proof["case"], "missing raw proof field", k)
    check(all(type(row[k]) is int and row[k] > 0 for k in ("cpu_ns","durable_proposal_ack_to_effect_ns","fixture_preparation_cpu_ns")), "timings")
    ex = proof["actual_export"]
    t, rb = material(objects, ex, row)
    totals["seeded_document_versions_checked"] += verify_fixture(objects, t, spec)
    frames, events = proof["source_observations"], ex["events"]
    end = offset + len(events)
    check(events == journal[offset:end] and ex["journal"]["checked"] == end and ex["journal"]["valid"] is True and
          ex["journal"]["head_sha256"] == journal[end-1]["hash"], "journal continuity", rel)
    check(all(e["run_id"] == ex["run"]["id"] for e in events), "mixed runs", rel)
    check(Counter(e["kind"] for e in events) == row["journal_event_counts"], "event counts")
    source = [e for e in events if not e["kind"].startswith(("meta.","observer.","agent.heartbeat"))]
    membership = [[e["id"],e["seq"]] for e in source]
    check([[e["id"],e["seq"]] for e in frames] == membership and row["source_membership_sha256"] == digest(membership), "source membership")
    reviews = row["semantic_reviews"]
    check(len(frames) == len(reviews) == row["source_records"] == row["counters"]["source_records_read"] and
          row["semantic_review_sha256"] == digest(reviews) and all(v["authority"] is False for v in reviews), "reviews")
    check(Counter(v["verdict"] for v in reviews) == row["decision_counts"], "decision counts")
    check(proof["wire_digests"] == [digest(frame) for frame in frames], "canonical wire digest sequence", rel)
    check("transport_bytes" in proof["case"] and "transport_serialization_cpu_ns" in proof["case"], "wire accounting")
    totals["wire_digests_verified"] += len(frames)
    check(len(proof["runtime_reviews"]) == len(frames), "review denominator")
    totals["prefix_oracle_checks"] += verify_prefixes(t,events,rb,proof["runtime_reviews"])
    check(sum(len(wire(e)) for e in frames) == row["transport_bytes"], "transport bytes")
    totals["transport_bytes"] += row["transport_bytes"]
    seen = set()
    measured_ids = set()
    current = None
    seqs = {e["id"]:e["seq"] for e in frames}
    for e,v,r in zip(frames,reviews,proof["runtime_reviews"]):
        seen.add(e["id"])
        if e["kind"] == "evidence.measured":
            current = e["id"]
            measured_ids.add(current)
            final_answer = r
        if "revision" in r:
            check(r["commit_revalidation_required"] is True and r["task_id"] == t["id"], "review scope")
        cited = list(dict.fromkeys(source for w in r["witnesses"] + r["missing"] for source in w["source_ids"]))
        check(cited == r["source_ids"] and not set(cited) & (measured_ids - {current}), "stale or unbound citations")
        check(r["authority"] is False and r["verdict"] == v["verdict"], "review verdict")
        check(set(r["source_ids"]) <= seen, "review refers to future source")
        for key, name in (("witnesses","witness_codes"), ("missing","missing_codes")):
            check(sorted(x["code"] for x in r[key]) == v[name] and
                  all(set(x["source_ids"]) <= seen for x in r[key]), "review codes and sources")
    check(t["decision"]["evidence_seq"] == [seqs[x] for x in final_answer["source_ids"]], "decision evidence sequence")
    check(t["decision"]["reasons"] == [w["code"] for w in final_answer["witnesses"]], "decision reasons")
    av = row["acquisition_validation"]
    check(av["prefix_validation"] is True and av["prefixes_verified"] == len(frames), "prefix audit")
    mf = [e for e in frames if e["kind"] == "evidence.measured"]
    transport = sum(len(wire(f)) for f in mf)
    physical = sum(len(f["data"].get(k,[])) for k in ("reads","outputs") for f in mf)
    logical = 10*len(rb["reads"]) + 9*len(rb["outputs"])
    check(transport == av["measurement_transport_bytes"] and physical == av["transmitted_measurement_rows"] and 
          logical == av["expanded_measurement_rows"], "logical and wire audit")
    totals.update({"transport_measurement_bytes":transport, "physical_measurement_rows":physical, "logical_measurement_rows":logical})
    check(av["valid"] is True and av["opportunities"] == row["measurement_calls"] == len(row["measurements"]) == 11, "opportunity count")
    ledger = ex.get("certified_observation")
    check((ledger is None) == (row["arm"] == ARMS[0]), "instrumentation")
    if ledger:
        check(ledger["current_journal_history_complete"] and ledger["qualification_history_eligible"] and
              ledger["retained_cache_tasks"] == ledger["retained_cache_rows"] == ledger["adapter_failed_acquisitions"] == 0 and
              len(ledger["acquisitions"]) == 11 and ledger["conditional_reuse"] == (row["arm"] == ARMS[2]), "cache history")
    bases, costs = {}, Counter()
    j = hits = query_rows = 0
    for i, (e, frame) in enumerate(zip(source,frames)):
        if e["kind"] != "measurement.receipt":
            check(e == frame, "source transformed outside measurement")
            continue
        acq = ledger["acquisitions"][j] if ledger else None
        check(not ledger or ("binding" in e["data"]) == True, "wrong ledger version")
        hits += verify_frame(t, rb, e, frame, acq, SCHEDULE[j], bases)
        n = e["data"]["cost"]["rows_read"]
        if acq:
            costs.update({k:v for k,v in acq["cost"].items() if type(v) is int})
        query_rows += n
        check(row["measurements"][j] == {"queries": SCHEDULE[j], "source_seq":e["seq"], "rows_read":n,
                                         "verdict": reviews[i]["verdict"]}, "per-measurement binding")
        j += 1
        if j == 11:
            check(row["observer_decision"] == reviews[i], "final decision")
    check(j == 11 and hits == av["reuse_opportunities"] and j-hits == av["full_measurement_opportunities"] and
          query_rows == row["query_rows"] == av["api_rows_read"], "measurement totals")
    check(not hits or row["arm"] == ARMS[2], "reuse in reference")
    if ledger:
        for k in ("metadata_rows","actual_source_rows","journal_read_rows","journal_write_rows"):
            check(costs[k] == ledger["counters"][k] == av[k], "ledger totals", k)
            totals[k] += costs[k]
    else:
        check(av["actual_source_rows"] == query_rows, "requested rows")
        totals["original_requested_rows"] += query_rows
    totals.update({"full":j-hits, "reuse":hits, "processes":1, "source_records":len(frames),
                   "published":int(row["reference"]["published"]), "admissible":int(row["reference"]["candidate_admissible"]),
                   "parts_rechecked":row["counters"]["parts_rechecked"]})
    return end


def _elapsed(v, k):
    n = v[k]
    check(type(n) is int and n >= 1, "invalid nanoseconds", k, n)
    return n


def cycle_metrics(summary, dbs):
    """Treat per-file setup and closing+tail replay as costs of exactly 66 jobs.

    Each wall sample is ranked as (66*sample_ns + file_overhead_ns).
    Using integer numerators avoids rounding near the percentile boundary.
    The CPU mean is the sum of all 198 jobs and 3 overheads divided by 198.
    """
    series = {}
    expected = {(arm, rep) for arm in ARMS for rep in range(3)}
    overheads = {}
    for kind in ("setup_rows", "teardown_rows"):
        source = summary[kind]
        keyed = {(r["arm"],r["repetition"]):r for r in source}
        check(len(source) == len(keyed) == 9 and keyed.keys() == expected, "overhead denominator", kind)
        overheads[kind] = keyed
    for arm in ARMS:
        ranked = []
        batches = []
        for rep in range(3):
            group = [r for r in summary["rows"] if r["arm"] == arm and r["repetition"] == rep]
            check(len(group) == 66 and len({r["case_id"] for r in group}) == 66, "group size")
            setup, close = (d[arm,rep] for d in overheads.values())
            db = dbs[f"{rep}-{arm}.sqlite"]
            final = close["final_journal"]
            check(final["valid"] is True and final["head_sha256"] == db["head_sha256"] and
                  final["checked"] == db["events"],"post-run audit does not match disk")
            check(group[-1]["acquisition_validation"]["journal_head_hash"] == db["head_sha256"] and
                  group[-1]["acquisition_validation"]["journal_last_seq"] == db["events"],"terminal checkpoint")
            cpu_ovh = _elapsed(setup,"cpu_ns")+_elapsed(close,"cpu_ns")
            wall_ovh = _elapsed(setup,"wall_ns")+_elapsed(close,"wall_ns")
            process_cpu = 0
            process_wall = 0
            for row in group:
                for unit in ("cpu_ns", "wall_ns"):
                    cycle = _elapsed(row, "cycle_"+unit)
                    lower = (row["fixture_preparation_"+unit] + row[unit] + row["independent_export_"+unit] +
                             row["acquisition_validation"]["proof_audit_"+unit])
                    check(cycle >= lower, "cycle excludes measured phase", unit, row["case_id"], cycle, lower)
                process_cpu += row["cycle_cpu_ns"]
                process_wall += row["cycle_wall_ns"]
                ranked.append((66*row["cycle_wall_ns"]+wall_ovh, row["case_id"],rep))
            batches.append(dict(repetition=rep, processes=66, setup_cpu_ns=setup["cpu_ns"], setup_wall_ns=setup["wall_ns"],
                                teardown_cpu_ns=close["cpu_ns"], teardown_wall_ns=close["wall_ns"],
                                cycles_cpu_ns=process_cpu, cycles_wall_ns=process_wall,
                                charged_cpu_ns=process_cpu+cpu_ovh, charged_wall_ns=process_wall+wall_ovh))
        check(len(ranked) == 198, "198 samples required")
        p95 = sorted(ranked)[188]  # ceil(.95 * 198) = 189
        cpu = sum(b["charged_cpu_ns"] for b in batches)
        wall = sum(b["charged_wall_ns"] for b in batches)
        check(sum(item[0] for item in ranked) == 66*wall,"wall accounting")
        series[arm] = dict(processes=198, total_cpu_ns=cpu, mean_cpu_ns=cpu/198,
                           total_wall_ns=wall, mean_wall_ns=wall/198, p95_wall_ns=p95[0]/66,
                           p95_wall_scaled_by_66=p95[0], p95_case=p95[1], p95_repetition=p95[2], batches=batches)
    ratios = {}
    for ref in ARMS[:2]:
        control, candidate = series[ref], series[ARMS[-1]]
        ratios[ref] = dict(mean_cpu=candidate["total_cpu_ns"]/control["total_cpu_ns"],
                           p95_wall=candidate["p95_wall_scaled_by_66"]/control["p95_wall_scaled_by_66"])
    improved = all(series[ARMS[-1]]["total_cpu_ns"] < series[ref]["total_cpu_ns"] and
                   100*series[ARMS[-1]]["p95_wall_scaled_by_66"] <= 105*series[ref]["p95_wall_scaled_by_66"]
                   for ref in ARMS[:2])
    return dict(per_arm=series, ratios=ratios, p95_nearest_rank=189, improved_vs_both=improved,
                overhead="Each group of 66 charged its own setup and teardown including terminal audit. CPU and wall samples are never mixed.",
                evidence="Cycle timings are reported by the runtime. They include proof writing and cannot self-bind to the earlier compressed case. Phase bounds, denominator and arithmetic checked here.")


def verify(results, *, aioc=None):
    results = Path(results).resolve()
    raw = (results / "summary.json").read_bytes()
    summary = json.loads(raw)
    plan, hashes = verify_plan(results, summary, aioc)
    hashes["summary_sha256"] = sha(raw)
    by_id = {s["case_id"]:s for s in plan["specifications"]}
    check(summary["status"] == "COMPLETED" and summary["complete_denominator"] is True and
          summary["recorded_processes"] == summary["expected_processes"] == len(summary["rows"]) == 594 and
          summary["verified_triples"] == 198, "not a complete trial")
    check(summary["network_calls"] == summary["model_calls"] == summary["artex_calls"] == 0 and
          summary["publication_decision"] == "NO_PUBLISH", "scope")
    check(len(plan["specifications"]) == len({s["case_id"] for s in plan["specifications"]}) == 66, "fixture count")
    rows = summary["rows"]
    check(len(list((results / "proofs").glob("*.json.gz"))) == 594, "proof file count")
    check(len(list(results.glob("*.sqlite"))) == 9, "SQLite file count")
    dbs = {}
    costs = {a: [] for a in ARMS}
    totals = {a: Counter() for a in ARMS}
    for rep in range(3):
        for i,spec in enumerate(plan["specifications"]):
            at = rep*198 + i*3
            triple = rows[at:at+3]
            for pos,r in enumerate(triple):
                check((r["case_id"],r["family"],r["documents"],r["arm"],r["arm_position"],r["repetition"]) ==
                     (spec["case_id"],spec["fault"],spec["documents"],ARMS[(rep+i+pos)%3],pos,rep), "arm order or case", at)
                for k in ("semantic_reviews", "journal_event_counts"):
                    check(triple[0][k] == r[k], "arm disagreement", at, k)
                check(all(r[k] is True for k in ("journal_valid","source_reads_accounted","all_private_caches_released",
                                                  "released_scope_empty","triple_semantic_sequence_valid")), "runtime checks", at)
        for arm in ARMS:
            dbname = f"{rep}-{arm}.sqlite"
            obj, journal, dbs[dbname] = check_sqlite(results/dbname)
            selected = [r for r in rows if r["arm"] == arm and r["repetition"] == rep]
            offset = 0
            for row in selected:
                try:
                    offset = verify_case(results, row, obj, journal, offset, totals[arm], by_id[row["case_id"]])
                except Exception as exc:
                    raise ValueError(f"{dbname} {row['case_id']}: {exc}") from exc
            check(offset == len(journal), "unaccounted journal suffix", dbname)
            setup = [v for v in summary["setup_rows"] if v["repetition"] == rep and v["arm"] == arm]
            check(len(setup) == 1 and len(selected) == 66, "setup and process count")
            cpu = sum(r["cpu_ns"] for r in selected)
            # Nearest rank ceil(0.95 * 66) = observation 63.
            durable = sorted(r["durable_proposal_ack_to_effect_ns"] for r in selected)[62]
            plus = cpu + sum(r["fixture_preparation_cpu_ns"] for r in selected)
            c = {"cpu_ns":cpu, "durable_p95_ns":durable, "preparation_plus_runtime_cpu_ns":plus,
                 "preparation_runtime_and_setup_cpu_ns":plus + setup[0]["cpu_ns"]}
            check(all(summary["comparisons"][rep]["arms"][arm][k] == v for k,v in c.items()), "repetition sums", dbname)
            costs[arm].append(c)
    medians = {arm:{k:statistics.median(c[k] for c in seq) for k in seq[0]} for arm,seq in costs.items()}
    check(medians == summary["per_arm_medians"], "medians")
    ratios = {}
    for ref in ARMS[:2]:
        metrics = {"cpu":"cpu_ns", "durable_p95":"durable_p95_ns",
                   "secondary_preparation_plus_runtime":"preparation_plus_runtime_cpu_ns",
                   "secondary_including_setup":"preparation_runtime_and_setup_cpu_ns"}
        ratios[ref] = {k:medians[ARMS[-1]][v]/medians[ref][v] for k,v in metrics.items()}
    check(ratios == summary["ratio_of_medians_against_each_reference"], "ratios")
    maxima = {k:max(v[k] for v in ratios.values()) for k in ("cpu","durable_p95")}
    check(maxima == summary["conservative_max_reference_ratios"], "conservative ratios")
    fails = {k:sum(r[k] for r in rows) for k in FAILURES}
    quality = not any(fails.values())
    check(fails == summary["failures"] and quality is summary["quality_gate"], "quality flag")
    budget = 0 < summary["elapsed_seconds"] <= 900
    check(budget == summary["elapsed_within_preregistered_budget"], "budget flag")
    gate = ("PASS_FINITE_SCOPE" if quality and maxima["cpu"] <= .8 and maxima["durable_p95"] <= 1.05 else "FAIL") if budget else "NOT_QUALIFIED_BUDGET"
    check(gate == summary["finite_pipeline_gate"], "gate")
    cycles = cycle_metrics(summary, dbs)
    check(sum(v["total_wall_ns"] for v in cycles["per_arm"].values()) <= summary["elapsed_seconds"]*1e9, "timing sum")
    # Match the driver’s serialized fields using its two-stage division.
    # The independent gate above compares the exact scaled integer samples.
    by_arm = {arm:{k:v[k] for k in ("processes","total_cpu_ns","mean_cpu_ns","p95_wall_ns")}
              for arm,v in cycles["per_arm"].items()}
    for row in by_arm.values():
        row["nearest_rank"] = 189
    rounded = {ref:{k:by_arm[ARMS[-1]][k]/by_arm[ref][k] for k in ("mean_cpu_ns","p95_wall_ns")}
               for ref in ARMS[:2]}
    expected_cycle = dict(by_arm=by_arm, ratios=rounded, cost_thresholds_met=cycles["improved_vs_both"])
    check(wire(summary["cycle"]) == wire(expected_cycle), "cycle report")
    block_gate = "PASS_FINITE_SCOPE" if gate == "PASS_FINITE_SCOPE" and cycles["improved_vs_both"] else "FAIL"
    check(summary["block_gate"] == (block_gate if budget else "INCOMPLETE"), "block gate")
    return {"schema":"do-t.local-sqlite-independent-review/v3.2", "block":plan["block"], "cycle_metrics":cycles,
            "block_meets_both_conditions":gate=="PASS_FINITE_SCOPE" and cycles["improved_vs_both"], "verified":True, "hashes":hashes, "sqlite":dbs,
            "proofs":len(rows), "triples":len(rows)//3, "opportunities":sum(t["full"] + t["reuse"] for t in totals.values()),
            "all_semantic_prefixes_per_triple_match":True, "per_arm":totals, "failures":fails, "quality_gate":quality,
            "elapsed_seconds":summary["elapsed_seconds"], "per_repetition":costs,
            "medians":medians, "ratios":ratios, "maximum_ratios":maxima, "finite_pipeline_gate":gate,
            "publication_decision":summary["publication_decision"],
            "scope":"All saved proof-to-SQLite comparisons, local hash chains, stationary acquisition payloads, material outcome, paired semantic sequences and arithmetic. Independent finite prefix check of witness codes, observed identities, current revision and verdict. Rebuilds source amounts from seeds. All wire frame digests checked. No rerun, independent clock, external timestamp, model evaluation or production claim."}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("results", type=Path)
    p.add_argument("--aioc", type=Path, help="Local ai-observability-cyclometer checkout")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    result = verify(args.results, aioc=args.aioc)
    report = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(report, encoding="utf-8")
    else:
        print(report, end="")
