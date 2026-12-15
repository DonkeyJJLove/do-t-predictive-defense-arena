"""Two non-overlapping seed blocks, with complementary error/size cells."""
import hashlib
import random

def build(b, label):
    assert label in ("trial", "confirm")
    old = {(r["documents"], r["fault"]) for r in b.specs()}
    rows = []
    for n in range(2, 13):
        for fault in b.VALID + b.INVALID:
            if fault in b.INVALID and ((n,fault) in old) != (label == "trial"):
                continue
            identity = f"{label}-{n}-{fault}"
            seed = int(hashlib.sha256(("DO-T-v3.2|" + identity).encode()).hexdigest()[:16], 16) % (2**31)
            rows.append(dict(case_id=identity, documents=n, fault=fault, seed=seed))
    assert len(rows) == len({r["seed"] for r in rows}) == 66
    random.Random("v3.2-order-" + label).shuffle(rows)
    return rows
