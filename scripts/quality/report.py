"""Recheck both blocks and write a compact local operator report for confirmation."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path

NAMES = {"original_world": "baseline", "full_acquisition": "full", "certified_reuse": "candidate"}


def encode(record):
    return json.dumps(record, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def render(first, second, date):
    """Build only from two completed audits, with a matching source manifest."""
    manifest = {}
    for name, result in (("trial", first), ("confirm", second)):
        if not (result["block"] == name and result["verified"] is True
                and result["block_meets_both_conditions"] is True and result["quality_gate"] is True
                and result["all_semantic_prefixes_per_triple_match"] is True
                and result["triples"] == 198 and len(result["sqlite"]) == 9
                and set(result["per_arm"]) == set(NAMES) and not any(result["failures"].values())):
            raise ValueError(f"{name} incomplete or outside the measured thresholds")
        manifest[name] = {k:result["hashes"][k] for k in
                          ("frozen_source_index_sha256","plan_sha256","summary_sha256")}
        for arm, totals in result["per_arm"].items():
            if not (totals["admissible"] == totals["published"] == 99 and totals["processes"] == 198
                    and totals["prefix_oracle_checks"] == totals["source_records"]):
                raise ValueError(f"{name}/{arm} denominator mismatch")
    if manifest["trial"]["frozen_source_index_sha256"] != manifest["confirm"]["frozen_source_index_sha256"]:
        raise ValueError("the two source sets differ")
    if manifest["trial"]["summary_sha256"] == manifest["confirm"]["summary_sha256"]:
        raise ValueError("repeated block")
    out = dict(schema="arena-quality-v1", trial="V3.2-confirm", date=date, arms=3, repeats=3,
               runs=594, cases=66, allow=33, deny=33, mismatches=0, effects_mismatches=0,
               verified_journals=len(second["sqlite"]),
               verified_prefixes=sum(x["prefix_oracle_checks"] for x in second["per_arm"].values()),
               manifest=manifest, manifest_sha256=hashlib.sha256(encode(manifest)).hexdigest())
    for arm, label in NAMES.items():
        data = second["cycle_metrics"]["per_arm"][arm]
        out[label] = {"cpu_ms": data["mean_cpu_ns"]/1e6, "p95_ms": data["p95_wall_ns"]/1e6}
    return out


def main():
    from verify import verify
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--trial", required=True, type=Path)
    cli.add_argument("--confirm", required=True, type=Path)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--aioc", type=Path, help="Local ai-observability-cyclometer checkout")
    args = cli.parse_args()
    first, second = verify(args.trial, aioc=args.aioc), verify(args.confirm, aioc=args.aioc)
    stamp = json.loads((args.confirm/"summary.json").read_bytes())["ended_at"]
    report = render(first, second, datetime.fromisoformat(stamp).date().isoformat())
    payload = encode(report) + b"\n"
    if args.output.exists():
        raise FileExistsError("Use a new report path. Existing evidence is preserved.")
    with args.output.open("xb") as f:
        f.write(payload)
    print(hashlib.sha256(payload).hexdigest(), args.output)


if __name__ == "__main__":
    main()
