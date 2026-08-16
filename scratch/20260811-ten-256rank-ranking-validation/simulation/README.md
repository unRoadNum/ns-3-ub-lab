# UB Result Roots

`ub-run-results-mtp8/` is the archived result root for the completed MTP=8
run. It contains 100 case status directories, using
`--dependency-visibility-delay=10ns`: 96 successful cases and 4 watchdog
timeouts.

`ub-run-results-mtp1/` is reserved for the separate single-thread run. Its
runner records should use `--mtp-threads=1` and
`--dependency-visibility-delay=0ns`.

`mtp8-evidence/` is the independent MTP=8 evidence snapshot. It contains all
100 case status records, the per-case UB simulated completion metric, and the
parsed `task_statistics.csv`/`throughput.csv` files. TaskTrace files are not
included in this archive.
The virtual completion metric is `max(taskCompletesTime(us))`, separate from
`ub_run_wallclock_seconds`, and is blank for the four watchdog timeouts.

Run it from the package root with:

```bash
bash ./run_ub_100_mtp1.sh --dry-run
bash ./run_ub_100_mtp1.sh
```

The case directories under `../cases/` still contain the shared simulator
outputs and may be overwritten by a rerun. The MTP8 evidence snapshot is
independent of those directories. The two result roots keep the runner logs,
status records, commands, and wallclock records separate.
