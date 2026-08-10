# Right-Censored Ranking Sensitivity

This is a supplementary sensitivity view. The strict measured result in `analysis/ranking_report.md` is unchanged and remains primary.

## Censoring rule

- target case: `ring32__ar_fullmesh__4MB`
- durable stop evidence: `execution-attempts/ring32__ar_fullmesh__4MB/attempt-01/execution-record.json` and `execution-attempts/ring32__ar_fullmesh__4MB/attempt-01/console.log`
- observed simulation time: `89.8597s`
- right-censored statement: `T_ring32__ar_fullmesh__4MB > 89.8597s = 89859700us`
- the log reports no task completion through the censoring time; no exact completion time is imputed
- a censored-vs-measured pair is scored only when the measured completion time is below the censor lower bound

## Aggregate

- sensitivity pairwise agreement: **179/200 = 89.50%**
- sensitivity mismatches: `21`
- measured relations: `196`; lower-bound-inferred relations: `4`; unknown relations: `0`
- this percentage is not a measured completion-time result and must not replace the strict primary rate

## Block comparison

| block | strict status | sensitivity status | TEN order | right-censored actual order | matched | mismatched | inferred |
|---|---|---|---|---|---:|---:|---:|
| `fullmesh32__64KB` | `mismatched` | `mismatched` | `ar_fullmesh < ar_nhr=ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | 9/10 | 1 | 0 |
| `ring32__64KB` | `mismatched` | `mismatched` | `ar_ring < ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | `ar_ring < ar_nhr < ar_fullmesh < ar_nhr_oneshot < ar_rhd` | 9/10 | 1 | 0 |
| `ndfm4x8__64KB` | `matched` | `matched` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | 10/10 | 0 | 0 |
| `clos8l4s__64KB` | `matched` | `matched` | `ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot < ar_ring` | `ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot < ar_ring` | 10/10 | 0 | 0 |
| `dragonfly32__64KB` | `mismatched` | `mismatched` | `ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot < ar_ring` | `ar_fullmesh < ar_rhd < ar_nhr < ar_nhr_oneshot < ar_ring` | 9/10 | 1 | 0 |
| `fullmesh32__256KB` | `mismatched` | `mismatched` | `ar_fullmesh < ar_nhr=ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | 9/10 | 1 | 0 |
| `ring32__256KB` | `mismatched` | `mismatched` | `ar_ring < ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | `ar_ring < ar_nhr < ar_fullmesh < ar_nhr_oneshot < ar_rhd` | 9/10 | 1 | 0 |
| `ndfm4x8__256KB` | `matched` | `matched` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | 10/10 | 0 | 0 |
| `clos8l4s__256KB` | `mismatched` | `mismatched` | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot < ar_ring` | 8/10 | 2 | 0 |
| `dragonfly32__256KB` | `mismatched` | `mismatched` | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot < ar_ring` | 9/10 | 1 | 0 |
| `fullmesh32__1MB` | `mismatched` | `mismatched` | `ar_fullmesh < ar_nhr=ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | 9/10 | 1 | 0 |
| `ring32__1MB` | `mismatched` | `mismatched` | `ar_ring < ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | `ar_ring < ar_nhr < ar_fullmesh < ar_nhr_oneshot < ar_rhd` | 9/10 | 1 | 0 |
| `ndfm4x8__1MB` | `matched` | `matched` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | 10/10 | 0 | 0 |
| `clos8l4s__1MB` | `mismatched` | `mismatched` | `ar_fullmesh < ar_ring < ar_nhr < ar_rhd < ar_nhr_oneshot` | `ar_nhr < ar_ring < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | 7/10 | 3 | 0 |
| `dragonfly32__1MB` | `mismatched` | `mismatched` | `ar_fullmesh < ar_nhr < ar_ring < ar_rhd < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | 9/10 | 1 | 0 |
| `fullmesh32__4MB` | `mismatched` | `mismatched` | `ar_fullmesh < ar_nhr=ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_ring < ar_rhd < ar_nhr_oneshot` | 8/10 | 2 | 0 |
| `ring32__4MB` | `inconclusive` | `right_censored_mismatched` | `ar_ring < ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | `ar_ring < ar_nhr < ar_nhr_oneshot < ar_rhd < ar_fullmesh(>89859700us)` | 7/10 | 3 | 4 |
| `ndfm4x8__4MB` | `matched` | `matched` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | 10/10 | 0 | 0 |
| `clos8l4s__4MB` | `mismatched` | `mismatched` | `ar_ring < ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot` | `ar_ring < ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | 9/10 | 1 | 0 |
| `dragonfly32__4MB` | `mismatched` | `mismatched` | `ar_fullmesh < ar_ring < ar_nhr < ar_rhd < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_ring < ar_rhd < ar_nhr_oneshot` | 9/10 | 1 | 0 |

For `ring32__4MB`, the lower bound is far above the four completed peers, so the censored `ar_fullmesh` is certified to be slower than each peer for this ordering comparison. Its exact completion time remains unknown.

The right-censored view is a sensitivity analysis only. It does not change the primary strict result, does not turn the stopped case into a completed case, and does not claim TEN absolute-time accuracy.
