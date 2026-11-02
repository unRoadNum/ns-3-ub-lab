# Queue rollback integration: one fresh A/B pair

Planning mode: experiment-group. User approval: restore Queue encoding and independent
buffering with full parallel support, then validate one original-case A/B pair (2026-11-03).

Claim: does the integrated Queue rollback retain the isolated experiment's direction of
lower collection CPU and Queue/raw archive size on the original 64-host case?
Control A: pre-change aca8b4266, full-family 3/3 shared-budget Queue; executable and 12 ns-3
libraries frozen before production edits under .scratch/queue-rollback-integration-20261103/baseline-build.
Treatment B: the same base plus the integrated Queue rollback and parallel owner-transfer
adaptation, bound to the recorded source diff and final executable/library hashes.
Changed variable: Queue collection implementation as a whole (encoding, independent buffering,
writer admission and owner-transfer adaptation). Do not assign CPU effects to individual parts.

Fixed controls: exact input files from scratch/20261102-queue-rollback-one-pair/cases/A;
64 hosts, 8 leaf/8 spine, 4032 RTP URMA_WRITE tasks, 3853517 bytes each, on-demand TP,
balanced plus Queue and lifecycle SUMMARY, 3/3, single rank/thread pinned to CPU15,
identical effective seed/run and resolved attributes. Automatic analysis is disabled.
Writer chunks remain 64 KiB, high/low watermarks 1 MiB/512 KiB. Same release compiler,
Protobuf, MPI/MTP support and system libraries; runtime options are copied from the prior manifest.
The old launch arguments use RngSeed=1/RngRun=1; the frozen resolved input remains authoritative
(actual seed10/run1 in the prior experiment). No simulation/network parameter is changed.

Prediction: B reduces collection user+system CPU, Queue bytes and total raw bytes; peak RSS
may increase because Queue encoding state is independent of writer accounting. This prediction
comes from the earlier isolated single-pair result, not from this new run.
Falsification: CPU or Queue bytes fail to decrease, or any canonical/field/order/count proof fails.
Evidence plan: GNU time whole-process user/system/wall/RSS; archive inventory including schema
and manifest, per-family bytes/counts, writer snapshot (excludes independent Queue state),
canonical hash, fresh complete production Python CSV export and ordered per-file oracle hashes.

Matrix: A once, B once, zero warmups, no automatic repeat or replacement samples. The old
single-pair/five-pair measurements are historical context only, never this pair's denominator.
Checkpoint policy: continue_full_matrix on performance mismatch; stop on correctness, I/O,
timeout or resource failure. No new cases or silent retries.
Limits: 3600 seconds per collection/export, 64 GiB package size, 32 GiB free-space reserve.
One continuous exclusive /tmp/openusim-trace-split-20261101/resource.lock spans the full matrix
and logical validation. No concurrent build or test workload. Full raw hashing occurs after
collection timing and before the next case, identically for A/B; full exports follow both runs.

Artifact contract: preserve all inputs, case gates, command manifest, source patch, source
snapshot, build flags and hashes, tool snapshot, oracle, raw outputs, full CSV views, timing,
logs, ledger and failed status. New package paths only; do not modify or delete reference data.
Report total peak RSS separately from writer accounting; do not claim the owner budget bounds
Queue or all process memory. This is descriptive integration evidence, not repeatable speedup
acceptance, final schema freeze, ticket09 closure or default release.

Script contract: prepare.py copies frozen inputs, baseline/current build snapshots and tools,
verifies hashes, checks on-demand cases and compares runtime globals. It refuses existing
prepared outputs and never starts simulations. run_pair.py executes only the two-row sealed
manifest, refuses repeat attempts, supervises time/resources, validates complete outputs and
records failure without inventing replacement runs. All new writes stay within this package.

Preparation attempt1 failed before any simulation: line-based Git filename output escaped a Chinese documentation path. NUL-delimited paths fix the metadata collection; all partial preparations and the error log remain in preparation-attempt-1. No timed sample exists or is reused.
