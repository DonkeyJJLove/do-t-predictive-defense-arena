# R21 manifest validator

The R21 v0.2 protocol requires a public, machine-readable freeze manifest before validation or final holdout labels are opened. `scripts/r21_manifest_validator.py` checks that the manifest pins the four preregistered arms, non-overlapping session splits and hashes, the independent-label-arbiter attestation, the complete per-session resource vector, validation-based baseline choice, OpenTelemetry image/configuration digests, frozen thresholds, and the canonical manifest SHA-256.

Run the check from the repository root:

```bash
python scripts/r21_manifest_validator.py path/to/r21-manifest.json
python -m unittest discover -s tests -p 'test_r21_manifest.py' -v
```

`STRUCTURALLY_READY` means only that the supplied JSON has the required shape and pins. It does not prove that the sessions are independent, the labels are blind, the arbiter is truly isolated, measurements are complete, or a run is scientifically valid. A separate audit must verify those claims against evidence. The tool does not read or reveal labels and cannot authorize the final run.

The final session IDs must come from the frozen source dataset. Do not invent IDs, reuse development/validation sessions, or put synthetic D0 scenarios into the final holdout. Select `grouped_planner` or `otel_full_path` using only the frozen validation summary. If either baseline lacks the same full budget vector or does not meet the preregistered error limits, the manifest remains blocked.

## Current R21 readiness

The preregistered protocol is a plan, not a result. The D0 synthetic mechanism check is development-only and excluded from R21. The final holdout remains unopened until the source data, 400 independent final sessions, complete resource caps, all four arm pins, a qualifying validation baseline, independent adjudication evidence, and the statistical implementation have all been frozen and independently checked.
