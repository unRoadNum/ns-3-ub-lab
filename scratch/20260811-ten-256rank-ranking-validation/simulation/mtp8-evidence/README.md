# MTP8 Evidence Archive

- Source result profile: `simulation/ub-run-results-mtp8/`
- MTP profile: `mtp_threads=8`, `dependency-visibility-delay=10ns`
- Matrix cases archived: 100
- Successful cases: 96
- Timeout cases: 4
- Cases with a numeric UB simulated completion metric: 96
- TaskTrace files archived: 0 (intentionally excluded)

`case_completion_metrics.csv` records the per-case UB virtual completion metric as
`max(taskCompletesTime(us))` from the TaskTrace-derived `task_statistics.csv`.
It is intentionally blank for timeout cases. This is not wallclock time.

Only runner status records and parsed `task_statistics.csv`/`throughput.csv`
summaries are archived as case evidence. TaskTrace, PacketTrace, PortTrace,
and QueueTrace are not copied.
