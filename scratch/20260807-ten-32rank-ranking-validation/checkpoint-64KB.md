# 64KB Checkpoint

- checkpoint scope: all 25 cases in the 64KB payload block
- execution order: payload-major, topology-major, algorithm-major
- completed: **25/25**; every process returned code `0`
- task completion: every `task_statistics.csv` row count equals the corresponding `traffic.csv` task count; all task start/completion timestamps are present
- result files: all 25 cases have non-empty `task_statistics.csv` and `throughput.csv`
- traces/logs: all 25 cases have non-empty `runlog/` directories and execution console logs
- safety scan: `Potential Deadlock=0`, `deadlock=0`, repeated `buffer full=0`, output collisions=0
- decision: **continue_full_matrix**; the observations below are ranking mismatches/tie resolution only, not safety stops

The interim actual metric is `max(taskCompletesTime(us))` from `task_statistics.csv`, a measured task-level completion proxy. It is used only for the checkpoint direction check; absolute completion-time accuracy is not the experiment claim.

| topology | TEN 1ns ordering | measured 64KB ordering | interim result |
|---|---|---|---|
| `fullmesh32` | `ar_fullmesh < ar_nhr=ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | tie resolved by simulation (`ar_nhr` before `ar_rhd`) |
| `ring32` | `ar_ring < ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | `ar_ring < ar_nhr < ar_fullmesh < ar_nhr_oneshot < ar_rhd` | `ar_rhd`/`ar_nhr_oneshot` pair differs |
| `ndfm4x8` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | matches |
| `clos8l4s` | `ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot < ar_ring` | `ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot < ar_ring` | matches |
| `dragonfly32` | `ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot < ar_ring` | `ar_fullmesh < ar_rhd < ar_nhr < ar_nhr_oneshot < ar_ring` | `ar_nhr`/`ar_rhd` pair differs |

These are interim prediction-vs-actual observations only. No causal explanation or parameter fitting is performed at the checkpoint.
