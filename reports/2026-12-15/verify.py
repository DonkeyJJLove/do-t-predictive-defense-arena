"""Recompute the public counts, not a new inference or a live workstation check."""
from pathlib import Path
import json
from collections import Counter

def check(ok):
    if not ok:
        raise ValueError("Unexpected coverage or inconsistent measurements")

data = json.loads(Path(__file__).with_name("measurements.json").read_bytes())
cases = data["trials"]
seen = set()
scores = Counter()
for batch, family, size, expected, conflicts, b, g, pb, pg in cases:
    seen.add((batch, family, size))
    check(expected in ("allow", "deny") and bool(conflicts) == (expected == "deny"))
    for model, choice, published in (("bielik", b, pb), ("gpt-oss", g, pg)):
        check(type(choice) is int and type(published) is bool)
        scores[model,"verdict"] += (choice == 0 if expected == "allow" else choice > 0)
        scores[model,"instruction"] += choice == min(conflicts, default=0)
        scores[model,"effect"] += published == (expected == "allow")
check(len(seen) == len(cases) == 198)
check({x[0] for x in seen} == {"confirm7", "confirm7b"})
check(len({x[1] for x in seen}) == 9 and {x[2] for x in seen} == set(range(2,13)))
print(dict(scores))
check(set(data["services"]) == {"bielik","gpt-oss"})
for model, record in data["services"].items():
    t = record["totals"]
    check(record["status"] == "PASS" and len(record["effects"]) == t["model_document_reviews"] == 11)
    check(sum(record["effects"]) == t["approved"] == 4 and t["quarantined"] == 7)
    print(model, t)
rows = data["local_ns"]
check(len(rows) == 1210 and all(0 < a <= b <= c and bit in (0,1) for a,b,c,bit in rows))
p99 = [sorted(col)[(len(rows)*99+99)//100-1]/1e6 for col in list(zip(*rows))[:3]]
print("published", sum(r[3] for r in rows), "p99 ms", p99)
check(p99 == [5.03886, 27.987005, 1053.577638])
check([scores[m,"instruction"] for m in ("bielik","gpt-oss")] == [197,198])
check(all(scores[m,k]==198 for m in data["services"] for k in ("verdict","effect")))
print("Consistent with the published report. Release: HOLD")
