# Performance experiments

From the repository root, build outside the measurement, then run:

```
./mill -j 0 vercors.main.runScript
python3 perf/bench.py --label baseline --repetitions 3
python3 perf/bench.py --label baseline-profile --repetitions 1 --jfr
python3 perf/dashboard.py
```

Use the same JDK, machine, affinity and dependencies, and interleave repetitions across revisions for robust comparisons. The runner refuses tracked uncommitted changes. The launchers in `out/` must be freshly built for the recorded commit: the script deliberately excludes Mill/build time. Untracked source changes are not detected. Each run starts a fresh JVM. It uses the FIXES.md xor example, explicit debug mode and flags, and disables result caching (the default). Run the same harness from a common commit on each branch. Results are appended under a file lock to `perf/results.jsonl`, including failures; artifacts/logs and JFRs are in `perf/artifacts/<id>`. Keep these outside Git or archive them separately. Dashboard is generated offline from the JSONL; inspect individual records and logs before interpreting medians. Each record includes commit, input and Viper hashes, commands, Java and environment. Never compare profile and non-profile timings directly.

`full` verifies normally. `frontend` is a separate run with `--skip-backend --backend-file-base`, including parsing, transformations, Silver generation/printing and debug Silver reparse; it does not verify. Each emitted VPR is then run independently through the Silicon runner with bundled Z3. This standalone backend includes JVM startup and Silver parsing, lacks the integrated progress machinery and may differ from integrated backend options. Multiple backends run sequentially; their summed time is not the integrated parallel time. Check logs for semantic outcome, not just timing. Wall time uses a monotonic clock. Peak RSS is sampled every 50ms over the Linux process tree (including Z3), summed across processes; shared pages are counted repeatedly and short peaks can be missed. It is not JVM heap or system peak RSS. Sampler overhead and changing host load affect results. By default, the runner kills the process group if sampled tree RSS exceeds 3700 MiB, and times out each invocation after 600 seconds. Both limits are recorded; configure with `--memory-limit-mib` and `--timeout`. This guard is approximate and cannot guarantee safety: shared RSS is double counted, sampling can miss spikes, and other processes and cgroup file cache consume memory too.

## Backend-only snapshots

Build the checkout, then `python3 perf/backend_bench.py --prepare --label baseline` once. It prints the generated manifest path. Next run `python3 perf/backend_bench.py --manifest <path> --label baseline --repetitions 5 --verifiers 1`. The prepare step generates VPR outside the measurements; each subsequent trial runs only standalone Silicon, appends a `kind: backend-only` record to the same JSONL and the dashboard displays it separately. Each snapshot includes the generation command, input and VPR hashes, and source revision. Do not mutate its VPR; the runner validates hashes. Build the recorded revision first: as with the other runner, it cannot prove the output directory matches the Git revision. Source revision and runner revision are both recorded. Use alternating snapshots on the same machine for a comparison and retain trace runs separately from timing runs.

JFR uses `settings=profile` on the full JVM only. Dashboard reports innermost-frame execution sample counts and percentages (not wall-time attribution); Z3 is a separate native process and is not sampled. Inspect full recordings with `jfr print`. Use repeated non-profile runs for performance, and comparable profile runs for hotspot comparisons. A sample count of zero is not evidence that code was never executed. Profiles are processed via a streaming depth-one JFR dump to limit analysis memory.
