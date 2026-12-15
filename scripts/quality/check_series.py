"""Reopen four complete blocks, recompute their checks and report the joint result.

Run after timing. This process never writes to the gateway or changes the evidence.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

BLOCKS = ("first-trial", "first-confirm", "repeat-trial", "repeat-confirm")


def combine(items):
    if set(items) != set(BLOCKS):
        raise ValueError("Both pairs of blocks are required")
    if len({v["hashes"]["summary_sha256"] for v in items.values()}) != len(BLOCKS):
        raise ValueError("A repeated file is not a second run")
    if len({v["hashes"]["frozen_source_index_sha256"] for v in items.values()}) != 1:
        raise ValueError("All four blocks must use the same code")
    specs = {}
    totals = {"runs":0, "journals":0, "event_prefixes":0, "measurements":0}
    blocks = {}
    for key in BLOCKS:
        item = items[key]
        block = key.split("-")[1]
        fingerprint = item["hashes"]["specifications_sha256"]
        if item["block"] != block or specs.setdefault(block, fingerprint) != fingerprint:
            raise ValueError("Unexpected block or change in repeated cases")
        if (item["verified"] is not True or item["proofs"] != 594 or item["triples"] != 198
                or len(item["sqlite"]) != 9 or item["opportunities"] != 6534):
            raise ValueError("Incomplete coverage in " + key)
        totals["runs"] += item["proofs"]
        totals["journals"] += len(item["sqlite"])
        totals["measurements"] += item["opportunities"]
        totals["event_prefixes"] += sum(r["prefix_oracle_checks"] for r in item["per_arm"].values())
        blocks[key] = {"summary_sha256":item["hashes"]["summary_sha256"],
                       "quality":item["quality_gate"], "primary":item["finite_pipeline_gate"],
                       "cycle":item["cycle_metrics"]["improved_vs_both"],
                       "passed":item["block_meets_both_conditions"]}
    if len(set(specs.values())) != 2:
        raise ValueError("Trial and confirmation must use distinct cases")
    return {"schema":"arena.quality-series/v3.2", "blocks":blocks, "totals":totals,
            "quality":all(x["quality"] is True for x in blocks.values()),
            "all_thresholds_met":all(x["passed"] is True and x["quality"] is True and x["cycle"] is True
                                     and x["primary"]=="PASS_FINITE_SCOPE" for x in blocks.values()),
            "scope":"Two fixed SQLite document suites, repeated. No services or language models."}


def main():
    from verify import verify
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--aioc", type=Path)
    args = parser.parse_args()
    result = combine({k:verify(args.directory/k, aioc=args.aioc) for k in BLOCKS})
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0 if result["all_thresholds_met"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
