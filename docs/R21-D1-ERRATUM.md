# R21-D1 erratum — runner hash does not verify

**Status: the published development receipt is not reproducible from the runner currently tracked in this repository.** This is an evidence-integrity gap. It does not establish that the reported measurements are false, but the repository cannot currently verify that the tracked runner produced them.

The receipt `evidence/r21-d1-development.json` records runner SHA-256 `48349b0676d0231b9ea0d7e45e18a6fcb5d4021707c52d57b28bb5193df0786a`. The current `scripts/r21_d1.py` hashes to `26c818c600d6aea588f8787a4bd02253485fb3eaa4979da47922343879942f86`. The values differ. The tracked runner at the recorded development-run commits was also checked and does not supply the recorded bytes.

The mismatch is not repaired by editing the historical receipt: doing so would replace a claimed run identity with a different one. The aggregate figures remain in the repository as a historical, unverified development record. They must not be cited as independently reproduced evidence or as qualification of R21, system advantage, or detection effectiveness. D1 was already marked development-only; the R21 final holdout remains unopened and whole-system resource cost remains unmeasured.

To close this gap, recover the exact runner bytes from an independently retained run artifact, verify its digest against the receipt, and add that immutable artifact plus provenance to the evidence package. If those bytes cannot be recovered, supersede D1 with a newly frozen and independently recorded development run; preserve the old receipt and this erratum.

The evidence verifier intentionally fails closed on this mismatch. A failing check is the correct current result; do not weaken the hash check or rewrite the receipt merely to make CI green.

See [the D1 method and result](R21-D1.md) and [the recorded receipt](../evidence/r21-d1-development.json).
