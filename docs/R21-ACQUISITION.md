# R21 acquisition planner — development candidate

**Status:** algorithm prototype; not connected to the MOON observer and not a qualification result.

## Why this step

R21-D1 showed that adding a second observation does not beat a strong recipient when both get the same information: all three resolving arms made 272 correct and 7 wrong decisions out of 400, with 121 abstentions. The next algorithm must therefore choose *which* next observation can reduce decision risk under hard resource limits, preserve uncertainty when its calibration is not established, and distinguish independent evidence from a repeated read in the same failure domain.

There is relevant prior work in the public [DO-T semantic cyclometer Cycle 16C report](https://github.com/DonkeyJJLove/do-t-semantic-cyclometer/blob/main/cycle16/RAPORT.md). In a hydraulic-system dataset, a second time window was requested only after a provisional pressure alarm. On its fresh development allocation, final pressure false alarms were 0/140 while 279/279 persistent gain changes were detected; the extra window was requested in 283/419 cycles and raised mean decision availability to 20.11 seconds. The same report records important limits: very weak detection of short-lived changes, sensitivity to auxiliary-channel faults, and no basis for generalizing one machine's cycles as independent population samples. This motivates conditional confirmation but does not establish that the approach transfers to security logs.

## Algorithm

`acquisition.py` exposes `plan_next_observation`. It takes a calibrated posterior over explicit hypotheses, a loss table for allowed assessments, a hash-verified posterior calibration artifact, the exact hash of current evidence scope, the source IDs and failure domains already used, candidate measurements, and a remaining resource vector.

For each candidate it computes the current minimum expected loss and the expected minimum loss after each possible observation. It estimates value of information as the expected reduction in that loss, then ranks eligible probes by that reduction per caller-selected primary resource. Every other resource remains an independent hard cap; the planner cannot trade an overrun in one dimension for savings in another.

An independent probe is rejected if its source or failure domain has already contributed evidence. A repeated or shared-domain observation is eligible only when its likelihood model is explicitly conditional on the exact current evidence-scope hash. The posterior artifact binds the posterior, loss matrix, calibration status, and evidence scope. Each probe model artifact carries its own SHA-256 digest; the implementation checks the digest and that the artifact matches the supplied outcome table, source, failure domain, relation, and scope. These hashes protect identity and binding; they do not prove that either calibration study was scientifically adequate.

If the calibration is absent or not qualified, its scope differs, the probe exceeds any remaining resource cap, or no probe has positive expected risk reduction, the planner returns `ABSTAIN_NO_QUALIFIED_PROBE`. A missing event is never converted into a negative observation. The planner ranks a measurement only; it cannot authorize a response, identify an actor, or establish that a behavior came from AI.

## Local checks

From this directory, run:

```bash
python -m unittest discover -s tests -v
```

The focused unit set checks VOI ranking, posterior calculations, calibration-artifact binding, exact evidence-scope binding for conditional re-observation, source and failure-domain reuse, per-dimension budget rejection, malformed likelihoods, deterministic tie-breaking, and safe abstention. Passing these tests validates the planner's implementation contract only. It does not show lower false-negative rates, lower whole-system cost, transfer to log data, or superiority to OpenTelemetry.

## Next falsification

Run the planner first on a frozen development corpus with transient and persistent faults, independent and shared failure modes, delayed/missing observations, and multiple probe costs. Compare it with a strong grouped policy that uses the same calibration and information. Measure the full resource vector and record every requested probe before its outcome is revealed. Keep Cycle 16C data separate from tuning and do not open the R21 final holdout until the implementation, calibration procedure, budget vector, comparator, and analysis are frozen. A tie against the strong policy is a valid result; it is not evidence that the extra metastructure improves decision quality.
