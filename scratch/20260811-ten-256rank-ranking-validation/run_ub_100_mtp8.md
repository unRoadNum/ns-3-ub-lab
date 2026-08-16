# UB 100-Case MTP Runner

`run_ub_100_mtp8.sh` executes the selected formal matrix cases serially with
eight MTP threads. It reads case order and commands from `matrix.yaml`,
`command-manifest.yaml`, and `execution-selection.yaml`; it does not invent or
remove matrix rows.

Because these AllReduce traffic files contain phase dependencies, every
manifest command uses the same positive
`--dependency-visibility-delay=10ns`. This is an MTP dependency-visibility
control, not a change to `traffic.csv`'s `phase_delay` or link propagation
delay.

The simulation limit is an external wall-clock watchdog. Its enforcement window
starts when UB prints `[case] Run case:` and ends when it prints
`[run] Simulation finished.`. If the case never reaches the start marker, the
watchdog falls back to process launch time so a broken startup cannot wait
forever. Trace parsing after the finish marker is excluded. The authoritative
per-case comparison metric is parsed from UB's internal summary as
`ub_run_wallclock_seconds` (`[summary] run`), with the exact boundary defined by
the UB program itself.

The runner consumes stdout through a streaming filter. The transient FIFO is
created under the WSL filesystem (`/tmp`) because the experiment package is
on `/mnt/d`, whose Windows-backed filesystem does not support `mkfifo`.
High-frequency
`Simulation time progress` lines are omitted from `console.log`; one warning
sample is retained in `progress-warning-sample.log`. This prevents a stalled
case from growing the log to multiple gigabytes or forcing the watchdog to
rescan the entire file. Marker files in each result directory drive the
watchdog. On timeout it terminates the complete process group, waits up to 30
seconds for both the process group and launcher shell, force-kills any
remaining members, writes `status.json` with `status: timeout`, and continues
to the next matrix case. The launcher-shell wait is bounded so a stale child
cannot block the matrix indefinitely.

The formal package currently has `ub_simulation_authorized: true`, so the
selected cases are authorized to run. Dry-run is always safe:

```bash
cd /mnt/d/Project/ns-3-ub/scratch/20260811-ten-256rank-ranking-validation
bash ./run_ub_100_mtp8.sh --dry-run
```

After authorization, run the complete selected matrix:

```bash
cd /mnt/d/Project/ns-3-ub/scratch/20260811-ten-256rank-ranking-validation
bash ./run_ub_100_mtp8.sh
```

Cases with an existing successful `status.json` are skipped. Failed, timeout,
or incomplete cases are eligible for retry; use `--rerun` when a partial output
directory must also be intentionally regenerated. A bounded single-case test is available with
`--run-one <case-id>`; it still requires authorization for normal execution.
To resume strictly after a recorded case without retrying it, use
`--after-case <case-id>`. This filters the authorized manifest in matrix order
without removing or rewriting matrix rows.

Per-case runner logs and status records are stored under
`simulation/ub-run-results-mtp8/<case-id>/`. UB summaries and TaskTrace remain under
the corresponding case directory. PacketTrace, PortTrace, and QueueTrace are
disabled by the case `network_attribute.txt` configuration; the cleanup step
also removes any unexpected non-TaskTrace files.

The default entry point is the MTP=8 profile. The watchdog can be overridden for
a bounded retry with `UB_SIM_TIMEOUT_SECONDS` (seconds); a timeout is recorded as
`status: timeout` and never as a measured completion time. The separate single-thread
profile is:

```bash
bash ./run_ub_100_mtp1.sh --dry-run
bash ./run_ub_100_mtp1.sh
```

It uses `--mtp-threads=1`, `--dependency-visibility-delay=0ns`, and writes
runner records under `simulation/ub-run-results-mtp1/`. Both profiles still
share the matrix and manifest; the simulator output under `cases/<case-id>/`
is shared and may be overwritten by a rerun.
