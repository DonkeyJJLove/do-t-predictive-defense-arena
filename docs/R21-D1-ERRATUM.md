# R21-D1 erratum — resolved source discrepancy

**Resolution (17 December 2026):** the recorded runner SHA-256 is exactly reproduced by converting the tracked LF text to CRLF bytes. Git blob `104b193184db8b8b989a5deac913975817764ad8` has LF byte SHA-256 `49ca3593c94cd8115b9300ed29715b01018826590da0c97db5d9cec245fcda80` and reconstructed CRLF byte SHA-256 `48349b0676d0231b9ea0d7e45e18a6fcb5d4021707c52d57b28bb5193df0786a`, exactly the historical pin. The earlier LF hash quoted below was incorrect. No source or receipt is rewritten to achieve the match.

The check also regenerates all 400 synthetic sessions and matches the dataset hash and the frozen plan hash (D1 canonical JSON includes a trailing LF). All four arms' aggregate metrics and paired point differences match when the expected source observations are supplied. This is offline reproduction of the synthetic decision calculation, not an independent replay of the Collector transport or verification of its raw historical export. The latter was not retained here. The cost and holdout limitations remain unchanged.

The verifier accepts the tracked exact bytes or the exact CRLF reconstruction only, and rejects other mismatches. It reports the transport limitation explicitly.

## Original notice (superseded by the resolution above)

**Status: the published development receipt is not reproducible from the runner currently tracked in this repository.** This is an evidence-integrity gap. It does not establish that the reported measurements are false, but the repository cannot currently verify that the tracked runner produced them.

The receipt `evidence/r21-d1-development.json` records runner SHA-256 `48349b0676d0231b9ea0d7e45e18a6fcb5d4021707c52d57b28bb5193df0786a`. The current `scripts/r21_d1.py` hashes to `26c818c600d6aea588f8787a4bd02253485fb3eaa4979da47922343879942f86`. The values differ. The tracked runner at the recorded development-run commits was also checked and does not supply the recorded bytes.

The mismatch is not repaired by editing the historical receipt: doing so would replace a claimed run identity with a different one. The aggregate figures remain in the repository as a historical, unverified development record. They must not be cited as independently reproduced evidence or as qualification of R21, system advantage, or detection effectiveness. D1 was already marked development-only; the R21 final holdout remains unopened and whole-system resource cost remains unmeasured.

To close this gap, recover the exact runner bytes from an independently retained run artifact, verify its digest against the receipt, and add that immutable artifact plus provenance to the evidence package. If those bytes cannot be recovered, supersede D1 with a newly frozen and independently recorded development run; preserve the old receipt and this erratum.

The evidence verifier intentionally fails closed on this mismatch. A failing check is the correct current result; do not weaken the hash check or rewrite the receipt merely to make CI green.

See [the D1 method and result](R21-D1.md) and [the recorded receipt](../evidence/r21-d1-development.json).
