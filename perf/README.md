# Performance experiments

From the repository root, build outside the measurement, then run:

```
./mill -j 0 vercors.main.runScript
python3 perf/bench.py --label baseline --repetitions 3
python3 perf/bench.py --label baseline-profile --repetitions 1 --jfr
python3 perf/dashboard.py
```

Use the same JDK, machine, affinity and dependencies, and interleave repetitions across revisions for robust comparisons. The runner refuses tracked uncommitted changes. The launchers in `out/` must be freshly built for the recorded commit: the script deliberately excludes Mill/build time. Untracked source changes are not detected. Each run starts a fresh JVM. It uses the FIXES.md xor example, explicit debug mode and flags, and disables result caching (the default). Run the same harness from a common commit on each branch. Results are appended under a file lock to `perf/results.jsonl`, including failures; artifacts/logs and JFRs are in `perf/artifacts/<id>`. Keep these outside Git or archive them separately. Dashboard is generated offline from the JSONL; inspect individual records and logs before interpreting medians. Each record includes commit, input and Viper hashes, commands, Java and environment. Never compare profile and non-profile timings directly.

`full` verifies normally. `frontend` is a separate run with `--skip-backend --backend-file-base`, including parsing, transformations, Silver generation/printing and debug Silver reparse; it does not verify. Each emitted VPR is then run independently through the Silicon runner with bundled Z3. This standalone backend includes JVM startup and Silver parsing, lacks the integrated progress machinery and may differ from integrated backend options. Multiple backends run sequentially; their summed time is not the integrated parallel time. Check logs for semantic outcome, not just timing. Wall time uses a monotonic clock. Peak RSS is sampled every 50ms over the Linux process tree (including Z3), summed across processes; shared pages are counted repeatedly and short peaks can be missed. It is not JVM heap or system peak RSS. Sampler overhead and changing host load affect results.

JFR uses `settings=profile` on the full JVM only. Dashboard reports innermost-frame execution sample counts and percentages (not wall-time attribution); Z3 is a separate native process and is not sampled. Inspect full recordings with `jfr print`. Use repeated non-profile runs for performance, and comparable profile runs for hotspot comparisons. A sample count of zero is not evidence that code was never executed.
