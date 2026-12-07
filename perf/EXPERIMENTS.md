# XOR linked list experiment, 2026-12-07

Candidate: `perf/reuse-check-context`, tested at `b57b80d`; baseline: `perf/measurement-framework` at `9afd1d4` (unprofiled) and `c05fca3` (profiled). Candidate reuses a default child-check context between siblings during checking, but not during resolution, where nodes are mutable. Custom recursors remain unchanged. Unit tests: `./mill -j 0 vercors.col.test.testOnly vct.col.ast.util.CheckContextRecursorSpec` (2 passed).

| Trial | Full s | Frontend s | Standalone Silicon s | Full peak tree MiB |
|---|---:|---:|---:|---:|
| Baseline unprofiled | 156.20 | 27.08 | 114.79 | 2620 |
| Candidate unprofiled | 154.79 | 26.23 | 109.73 | 2181 |
| Baseline JFR | 161.85 | 28.79 | 120.57 | 3015 |
| Candidate JFR | 161.50 | 26.91 | 113.12 | 2212 |

Each number is one trial, not a reliable estimate of improvement. The candidate frontend fell 0.85s unprofiled, but a repeat/interleaved experiment is needed; do not conclude an end-to-end speedup. All completed trials verified successfully. Candidate and baseline generated VPR hashes differ: differences include generated numeric identifiers and declaration order, so standalone solver times are not directly controlled for input. Profiling and non-profiling runs must not be pooled; process-tree RSS is approximate. See `results.jsonl` for IDs, exit codes and settings.

JFR execution samples, baseline vs candidate: 2474 vs 2387; `vct` self 418/2474 (16.9%) vs 403/2387 (16.9%); Silicon self 270/2474 (10.9%) vs 309/2387 (12.9%). These counts are multi-threaded sampled CPU activity, not wall-time percentages; sampling is noisy and excludes native Z3. The older baseline was analyzed with JSON instead of the newer depth-one streaming parser, so their categories differ slightly. See the dashboard for the full profile summary.

An early candidate trial (`20261207T200515Z-ca1b15fd`) was interrupted by container OOM during the full profile run; its JFR is empty and it produced no complete record. An unprofiled trial (`20261207T205916Z-2bc7aedc`) was interrupted during standalone Silicon; end-to-end verification had succeeded, but the trial is incomplete. A later trial failed at startup after the environment restart cleared cached dependencies; this failure is retained in the JSONL. The older, unguarded candidate profile (`20261207T212151Z-fbd085d2`) predates the resolution-safety change and is not a measurement of the final candidate. A 3700 MiB sampled tree-RSS guard was added after the OOM; it is approximate and cannot prevent every OOM.
