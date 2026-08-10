# Ranking Comparison Analysis

- comparison mode: `absolute-sweep`
- TEN metric: 1ns phase-DAG prediction; 0.5ns convergence is recorded in `ten-predictions/ten_block_summary.csv`
- actual metric: `max(taskCompletesTime(us))` from `task_statistics.csv`
- pairwise tie handling: exact equality is a third relation; it is not forced into an arbitrary order
- block status counts: `{"inconclusive": 1, "matched": 5, "mismatched": 14}`

| block | status | TEN order (1ns) | actual order | matched pairs | mismatched pairs |
|---|---|---|---|---:|---:|
| `fullmesh32__64KB` | **mismatched** | `ar_fullmesh < ar_nhr=ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | 9/10 | 1 |
| `ring32__64KB` | **mismatched** | `ar_ring < ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | `ar_ring < ar_nhr < ar_fullmesh < ar_nhr_oneshot < ar_rhd` | 9/10 | 1 |
| `ndfm4x8__64KB` | **matched** | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | 10/10 | 0 |
| `clos8l4s__64KB` | **matched** | `ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot < ar_ring` | `ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot < ar_ring` | 10/10 | 0 |
| `dragonfly32__64KB` | **mismatched** | `ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot < ar_ring` | `ar_fullmesh < ar_rhd < ar_nhr < ar_nhr_oneshot < ar_ring` | 9/10 | 1 |
| `fullmesh32__256KB` | **mismatched** | `ar_fullmesh < ar_nhr=ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | 9/10 | 1 |
| `ring32__256KB` | **mismatched** | `ar_ring < ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | `ar_ring < ar_nhr < ar_fullmesh < ar_nhr_oneshot < ar_rhd` | 9/10 | 1 |
| `ndfm4x8__256KB` | **matched** | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | 10/10 | 0 |
| `clos8l4s__256KB` | **mismatched** | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot < ar_ring` | 8/10 | 2 |
| `dragonfly32__256KB` | **mismatched** | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot < ar_ring` | 9/10 | 1 |
| `fullmesh32__1MB` | **mismatched** | `ar_fullmesh < ar_nhr=ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | 9/10 | 1 |
| `ring32__1MB` | **mismatched** | `ar_ring < ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | `ar_ring < ar_nhr < ar_fullmesh < ar_nhr_oneshot < ar_rhd` | 9/10 | 1 |
| `ndfm4x8__1MB` | **matched** | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | 10/10 | 0 |
| `clos8l4s__1MB` | **mismatched** | `ar_fullmesh < ar_ring < ar_nhr < ar_rhd < ar_nhr_oneshot` | `ar_nhr < ar_ring < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | 7/10 | 3 |
| `dragonfly32__1MB` | **mismatched** | `ar_fullmesh < ar_nhr < ar_ring < ar_rhd < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_rhd < ar_ring < ar_nhr_oneshot` | 9/10 | 1 |
| `fullmesh32__4MB` | **mismatched** | `ar_fullmesh < ar_nhr=ar_rhd < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_ring < ar_rhd < ar_nhr_oneshot` | 8/10 | 2 |
| `ring32__4MB` | **inconclusive** | `ar_ring < ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | `unavailable` | 5/6 | 1 |
| `ndfm4x8__4MB` | **matched** | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | `ar_fullmesh < ar_rhd < ar_nhr < ar_ring < ar_nhr_oneshot` | 10/10 | 0 |
| `clos8l4s__4MB` | **mismatched** | `ar_ring < ar_fullmesh < ar_nhr < ar_rhd < ar_nhr_oneshot` | `ar_ring < ar_nhr < ar_fullmesh < ar_rhd < ar_nhr_oneshot` | 9/10 | 1 |
| `dragonfly32__4MB` | **mismatched** | `ar_fullmesh < ar_ring < ar_nhr < ar_rhd < ar_nhr_oneshot` | `ar_fullmesh < ar_nhr < ar_ring < ar_rhd < ar_nhr_oneshot` | 9/10 | 1 |

`inconclusive` means at least one matrix case has no complete measured task result; it is not treated as a match or mismatch.
Absolute completion time is reported as evidence for ordering only, not as a claim of TEN absolute-time accuracy.
