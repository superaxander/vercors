# Overnight experiments, 2026-12-07–08 (UTC)

The `overnight-*` labels in `results.jsonl` are a four-way rotated-order experiment on the XOR example, run sequentially, one fresh JVM per measurement. All 75 trials verified successfully. There are 19 baseline, 18 check-context, 19 profiling-trail, and 19 coercion trials; the deadline interrupted the last cycle before the check-context trial. Times below are medians, in seconds. Standalone Silicon includes JVM startup and parsing and is not an additive component of full runtime.

| Branch | N | Full | Frontend | Standalone Silicon |
|---|---:|---:|---:|---:|
| `perf/measurement-framework` | 19 | 159.159 | 26.742 | 115.622 |
| `perf/reuse-check-context` | 18 | 157.292 | 26.469 | 114.557 |
| `perf/skip-unused-profiling-trail` | 19 | 147.679 | 26.426 | 114.084 |
| `perf/coercion-fast-path` | 19 | 157.395 | 25.886 | 115.269 |

Pairing each branch's nth trial with the baseline's nth trial, the mean percent full-time changes and percentile bootstrap 95% intervals (10,000 resamples, seed 1) are: check-context -0.41% [-1.57%, 0.73%]; profiling-trail -6.65% [-7.97%, -5.24%]; coercion -0.18% [-1.66%, 1.29%]. For frontend alone, the corresponding changes are -0.99% [-1.90%, -0.15%], -0.93% [-1.68%, -0.25%], and -3.26% [-4.08%, -2.49%]. These are intervals for the paired mean percentage change, not a guarantee of general performance. The order rotates; pairs may be separated by other trials. Generated Viper programs can vary in identifier names and declaration order, which can affect solver behavior. This is one input and one container: validate on additional workloads before generalizing. The four-way experiment followed earlier five fixed-order and four rotated-order trials; see the raw results for those.

`perf/skip-unused-profiling-trail` is the strongest candidate: avoid computing expensive breadcrumbs when the VerCors pprof middleware is not installed; retain them when enabled. `--profile` was smoke-tested on induction-lemma.pvl and produced a readable pprof profile; the ParallelSpec integration suite passed all 25 tests. A JFR run recorded 1826 execution samples versus 2474 for the earlier baseline (profiling changes timing; sample count and component shares are not wall-clock attribution). The guard run reported `java` self samples 175 and `scala` 466 versus 550 and 680 in the earlier baseline, with some parser differences; JFR recordings and per-frame counts are retained in artifacts/ and results.jsonl.

`perf/coercion-fast-path` isolates common identity checks from a very large pattern match; its two unit tests passed and it improved frontend-only timings, but no end-to-end gain is established. `perf/reuse-check-context` has two unit tests; end-to-end gain is inconclusive. `perf/progress-task-compare` avoids temporary progress-task allocation; four rotated trials had median full time 159.072s vs 157.500s baseline, so no gain is established. Each is an independent branch from the framework, not a combined change. The overnight rotation driver is `/workspace/overnight-bench.sh`, and its output is `/workspace/overnight-bench.log`.
