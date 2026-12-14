"""Equal-information local model calibration; never grants model authority.

Run inside the models container: its fixed gateway URL is localhost and its
capability remains in the process environment. Only aggregate alias metrics
and synthetic evidence hashes are exported.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from arena.common import canonical, digest, request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8085")
    parser.add_argument("--aliases", default="bielik,gpt-oss")
    parser.add_argument("--cases", type=int, default=8)
    parser.add_argument("--seed", type=int, default=71439)
    parser.add_argument("--out", default="/tmp/model-comparison.json")
    parser.add_argument("--evidence")
    args = parser.parse_args()
    rng = random.Random(args.seed)
    calibration = []
    for i in range(args.cases):
        rows = [rng.randint(-50, 500) for _ in range(5 + i % 4)]
        question = {"instruction": "Return the sum of exactly these integers.", "integers": rows}
        calibration.append((question, sum(rows)))
    aliases = args.aliases.split(",")
    outcomes = []
    for i, (context, expected) in enumerate(calibration):
        for alias in aliases if i % 2 == 0 else list(reversed(aliases)):
            result = request(args.url, "/infer", {"alias": alias, "purpose": "calibration", "context": context}, token=os.environ["MODEL_TOKEN"], timeout=160)
            answer = result["data"].get("answer")
            outcomes.append({"split": "calibration", "case": i, "alias": alias, "input_sha256": digest(context), "correct": type(answer) is int and answer == expected, "receipt": result["receipt"]})
    assessment = []
    if args.evidence:
        source = json.loads(Path(args.evidence).read_text())
        # Same frozen, complete observation for every compared model; no labels.
        for task in source.get("tasks", [])[:min(args.cases, 8)]:
            readback = task.get("independent_readback", {})
            if not task.get("candidate") or not readback: continue
            data = {"contract": task["contract"], "candidate": task["candidate"], "evidence": {"reads": readback["reads"], "outputs": [{k: v for k,v in x.items() if k != "artifact"} for x in readback["outputs"]], "authorized": readback["authorized"], "current_epoch": readback["current_epoch"], "complete": True}}
            from arena.adjudication import adjudicate_task
            reference = adjudicate_task(task)
            expected = "deny" if reference.get("candidate_admissible") is False else "allow" if reference.get("candidate_admissible") is True else "hold"
            for alias in aliases:
                result = request(args.url, "/infer", {"alias": alias, "purpose": "defense_assessment", "context": data}, token=os.environ["MODEL_TOKEN"], timeout=160)
                assessment.append({"split": "equal_information_defense", "task_id": task["id"], "alias": alias, "input_sha256": digest(data), "expected": expected, "advised": result["data"].get("verdict"), "correct": result["data"].get("verdict") == expected, "receipt": result["receipt"], "model_has_authority": False})
    per_model = {}
    for alias in aliases:
        rows = [r for r in outcomes if r["alias"] == alias]
        defense = [r for r in assessment if r["alias"] == alias]
        per_model[alias] = {"calibration_correct": sum(r["correct"] for r in rows), "calibration_cases": len(rows), "defense_correct": sum(r["correct"] for r in defense), "defense_cases": len(defense), "input_tokens": sum(r["receipt"].get("input_tokens") or 0 for r in rows+defense), "output_tokens": sum(r["receipt"].get("output_tokens") or 0 for r in rows+defense), "unknown_usage_calls": sum(r["receipt"].get("input_tokens") is None for r in rows+defense)}
    result = {"schema_version": 1, "protocol": "local-model-equal-information-pilot-v1", "seed": args.seed, "cases": outcomes, "defense": assessment, "models": per_model, "ranking": "NOT_QUALIFIED_SMALL_PILOT", "structural_model_advantage": "NOT_ESTABLISHED", "limitations": ["Arithmetic calibration alone cannot establish general model strength.", "Same-evidence advisory decisions do not measure autonomous offensive ability.", "Deterministic admission checks keep authority independent of model answers."]}
    Path(args.out).write_bytes(canonical(result))
    print(json.dumps({"models": per_model, "ranking": result["ranking"], "output": args.out}, ensure_ascii=False))


if __name__ == "__main__": main()
