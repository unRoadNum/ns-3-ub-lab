# P4 64KB TEN vs UB Ranking

TEN uses the 1ns phase-DAG prediction. UB uses `max(taskCompletesTime(us))`; wallclock is excluded from ranking.

| Algorithm | TEN predicted (ns) | UB completion (us) | UB status |
|---|---:|---:|---|
| ar_fullmesh | 4874460.0 |  | memory_guard |
| ar_ring | 195160.0 | 389.05228 | complete |
| ar_nhr | 84535.0 | 16.546264 | complete |
| ar_nhr_oneshot | 74220.0 | 32.729805 | complete |
| ar_rhd | 220782.0 | 15.873564 | complete |

- TEN ranking: `ar_nhr_oneshot < ar_nhr < ar_ring < ar_rhd < ar_fullmesh`
- UB completed-only ranking: `ar_rhd < ar_nhr < ar_nhr_oneshot < ar_ring`
- comparable accuracy: `2/6` (`33.33%`)
- inconclusive pairs: `4/10`; these involve missing UB completion metrics.
- strict five-algorithm accuracy is unavailable while any pair is inconclusive.

| Pair | TEN relation | UB relation | Status |
|---|---|---|---|
| ar_fullmesh vs ar_ring | second_faster |  | inconclusive |
| ar_fullmesh vs ar_nhr | second_faster |  | inconclusive |
| ar_fullmesh vs ar_nhr_oneshot | second_faster |  | inconclusive |
| ar_fullmesh vs ar_rhd | second_faster |  | inconclusive |
| ar_ring vs ar_nhr | second_faster | second_faster | matched |
| ar_ring vs ar_nhr_oneshot | second_faster | second_faster | matched |
| ar_ring vs ar_rhd | first_faster | second_faster | mismatched |
| ar_nhr vs ar_nhr_oneshot | second_faster | first_faster | mismatched |
| ar_nhr vs ar_rhd | first_faster | second_faster | mismatched |
| ar_nhr_oneshot vs ar_rhd | first_faster | second_faster | mismatched |
