# Run Ledger

- package: `scratch/20260807-ten-32rank-ranking-validation`
- matrix authority: `matrix.yaml` (100 rows, unchanged by Run/Theory)
- execution source: `command-manifest.yaml` filtered by `execution-selection.yaml`
- current stage: Unified Bus simulation executed; results available for analysis
- selection status: 100 cases executed; 98 completed, 2 timeout
- checkpoint: first 25 canonical cases (64KB canary) completed; full 100-case execution is recorded below
- TEN wall-clock policy: every TEN generation records 1ns and 0.5ns evaluator process time under `analysis/ten-wallclock/`; this measurement does not invoke Unified Bus.

## Preparation evidence

- every case uses a newly generated case-local topology script.
- every topology was checked against exact node/link/degree counts; see `topology-statistics.md` and `topology-statistics.json`.
- every case uses the same resolved runtime catalog snapshot under `runtime-catalog/`.
- traffic CSV payload field is bytes; display labels are not used as numeric units.

## Case status

| order | case_id | block | topology | algorithm | payload_bytes | canary | preparation | TEN 1ns | TEN 0.5ns | simulation |
|---:|---|---|---|---|---:|:---:|---|---|---|---|
| 1 | `fullmesh32__ar_fullmesh__64KB` | `fullmesh32__64KB` | `fullmesh32` | `ar_fullmesh` | 65536 | yes | ready | success | success | completed |
| 2 | `fullmesh32__ar_ring__64KB` | `fullmesh32__64KB` | `fullmesh32` | `ar_ring` | 65536 | yes | ready | success | success | completed |
| 3 | `fullmesh32__ar_nhr__64KB` | `fullmesh32__64KB` | `fullmesh32` | `ar_nhr` | 65536 | yes | ready | success | success | completed |
| 4 | `fullmesh32__ar_nhr_oneshot__64KB` | `fullmesh32__64KB` | `fullmesh32` | `ar_nhr_oneshot` | 65536 | yes | ready | success | success | completed |
| 5 | `fullmesh32__ar_rhd__64KB` | `fullmesh32__64KB` | `fullmesh32` | `ar_rhd` | 65536 | yes | ready | success | success | completed |
| 6 | `ring32__ar_fullmesh__64KB` | `ring32__64KB` | `ring32` | `ar_fullmesh` | 65536 | yes | ready | success | success | completed |
| 7 | `ring32__ar_ring__64KB` | `ring32__64KB` | `ring32` | `ar_ring` | 65536 | yes | ready | success | success | completed |
| 8 | `ring32__ar_nhr__64KB` | `ring32__64KB` | `ring32` | `ar_nhr` | 65536 | yes | ready | success | success | completed |
| 9 | `ring32__ar_nhr_oneshot__64KB` | `ring32__64KB` | `ring32` | `ar_nhr_oneshot` | 65536 | yes | ready | success | success | completed |
| 10 | `ring32__ar_rhd__64KB` | `ring32__64KB` | `ring32` | `ar_rhd` | 65536 | yes | ready | success | success | completed |
| 11 | `ndfm4x8__ar_fullmesh__64KB` | `ndfm4x8__64KB` | `ndfm4x8` | `ar_fullmesh` | 65536 | yes | ready | success | success | completed |
| 12 | `ndfm4x8__ar_ring__64KB` | `ndfm4x8__64KB` | `ndfm4x8` | `ar_ring` | 65536 | yes | ready | success | success | completed |
| 13 | `ndfm4x8__ar_nhr__64KB` | `ndfm4x8__64KB` | `ndfm4x8` | `ar_nhr` | 65536 | yes | ready | success | success | completed |
| 14 | `ndfm4x8__ar_nhr_oneshot__64KB` | `ndfm4x8__64KB` | `ndfm4x8` | `ar_nhr_oneshot` | 65536 | yes | ready | success | success | completed |
| 15 | `ndfm4x8__ar_rhd__64KB` | `ndfm4x8__64KB` | `ndfm4x8` | `ar_rhd` | 65536 | yes | ready | success | success | completed |
| 16 | `clos8l4s__ar_fullmesh__64KB` | `clos8l4s__64KB` | `clos8l4s` | `ar_fullmesh` | 65536 | yes | ready | success | success | completed |
| 17 | `clos8l4s__ar_ring__64KB` | `clos8l4s__64KB` | `clos8l4s` | `ar_ring` | 65536 | yes | ready | success | success | completed |
| 18 | `clos8l4s__ar_nhr__64KB` | `clos8l4s__64KB` | `clos8l4s` | `ar_nhr` | 65536 | yes | ready | success | success | completed |
| 19 | `clos8l4s__ar_nhr_oneshot__64KB` | `clos8l4s__64KB` | `clos8l4s` | `ar_nhr_oneshot` | 65536 | yes | ready | success | success | completed |
| 20 | `clos8l4s__ar_rhd__64KB` | `clos8l4s__64KB` | `clos8l4s` | `ar_rhd` | 65536 | yes | ready | success | success | completed |
| 21 | `dragonfly32__ar_fullmesh__64KB` | `dragonfly32__64KB` | `dragonfly32` | `ar_fullmesh` | 65536 | yes | ready | success | success | completed |
| 22 | `dragonfly32__ar_ring__64KB` | `dragonfly32__64KB` | `dragonfly32` | `ar_ring` | 65536 | yes | ready | success | success | completed |
| 23 | `dragonfly32__ar_nhr__64KB` | `dragonfly32__64KB` | `dragonfly32` | `ar_nhr` | 65536 | yes | ready | success | success | completed |
| 24 | `dragonfly32__ar_nhr_oneshot__64KB` | `dragonfly32__64KB` | `dragonfly32` | `ar_nhr_oneshot` | 65536 | yes | ready | success | success | completed |
| 25 | `dragonfly32__ar_rhd__64KB` | `dragonfly32__64KB` | `dragonfly32` | `ar_rhd` | 65536 | yes | ready | success | success | completed |
| 26 | `fullmesh32__ar_fullmesh__256KB` | `fullmesh32__256KB` | `fullmesh32` | `ar_fullmesh` | 262144 | no | ready | success | success | completed |
| 27 | `fullmesh32__ar_ring__256KB` | `fullmesh32__256KB` | `fullmesh32` | `ar_ring` | 262144 | no | ready | success | success | completed |
| 28 | `fullmesh32__ar_nhr__256KB` | `fullmesh32__256KB` | `fullmesh32` | `ar_nhr` | 262144 | no | ready | success | success | completed |
| 29 | `fullmesh32__ar_nhr_oneshot__256KB` | `fullmesh32__256KB` | `fullmesh32` | `ar_nhr_oneshot` | 262144 | no | ready | success | success | completed |
| 30 | `fullmesh32__ar_rhd__256KB` | `fullmesh32__256KB` | `fullmesh32` | `ar_rhd` | 262144 | no | ready | success | success | completed |
| 31 | `ring32__ar_fullmesh__256KB` | `ring32__256KB` | `ring32` | `ar_fullmesh` | 262144 | no | ready | success | success | completed |
| 32 | `ring32__ar_ring__256KB` | `ring32__256KB` | `ring32` | `ar_ring` | 262144 | no | ready | success | success | completed |
| 33 | `ring32__ar_nhr__256KB` | `ring32__256KB` | `ring32` | `ar_nhr` | 262144 | no | ready | success | success | completed |
| 34 | `ring32__ar_nhr_oneshot__256KB` | `ring32__256KB` | `ring32` | `ar_nhr_oneshot` | 262144 | no | ready | success | success | completed |
| 35 | `ring32__ar_rhd__256KB` | `ring32__256KB` | `ring32` | `ar_rhd` | 262144 | no | ready | success | success | completed |
| 36 | `ndfm4x8__ar_fullmesh__256KB` | `ndfm4x8__256KB` | `ndfm4x8` | `ar_fullmesh` | 262144 | no | ready | success | success | completed |
| 37 | `ndfm4x8__ar_ring__256KB` | `ndfm4x8__256KB` | `ndfm4x8` | `ar_ring` | 262144 | no | ready | success | success | completed |
| 38 | `ndfm4x8__ar_nhr__256KB` | `ndfm4x8__256KB` | `ndfm4x8` | `ar_nhr` | 262144 | no | ready | success | success | completed |
| 39 | `ndfm4x8__ar_nhr_oneshot__256KB` | `ndfm4x8__256KB` | `ndfm4x8` | `ar_nhr_oneshot` | 262144 | no | ready | success | success | completed |
| 40 | `ndfm4x8__ar_rhd__256KB` | `ndfm4x8__256KB` | `ndfm4x8` | `ar_rhd` | 262144 | no | ready | success | success | completed |
| 41 | `clos8l4s__ar_fullmesh__256KB` | `clos8l4s__256KB` | `clos8l4s` | `ar_fullmesh` | 262144 | no | ready | success | success | completed |
| 42 | `clos8l4s__ar_ring__256KB` | `clos8l4s__256KB` | `clos8l4s` | `ar_ring` | 262144 | no | ready | success | success | completed |
| 43 | `clos8l4s__ar_nhr__256KB` | `clos8l4s__256KB` | `clos8l4s` | `ar_nhr` | 262144 | no | ready | success | success | completed |
| 44 | `clos8l4s__ar_nhr_oneshot__256KB` | `clos8l4s__256KB` | `clos8l4s` | `ar_nhr_oneshot` | 262144 | no | ready | success | success | completed |
| 45 | `clos8l4s__ar_rhd__256KB` | `clos8l4s__256KB` | `clos8l4s` | `ar_rhd` | 262144 | no | ready | success | success | completed |
| 46 | `dragonfly32__ar_fullmesh__256KB` | `dragonfly32__256KB` | `dragonfly32` | `ar_fullmesh` | 262144 | no | ready | success | success | completed |
| 47 | `dragonfly32__ar_ring__256KB` | `dragonfly32__256KB` | `dragonfly32` | `ar_ring` | 262144 | no | ready | success | success | completed |
| 48 | `dragonfly32__ar_nhr__256KB` | `dragonfly32__256KB` | `dragonfly32` | `ar_nhr` | 262144 | no | ready | success | success | completed |
| 49 | `dragonfly32__ar_nhr_oneshot__256KB` | `dragonfly32__256KB` | `dragonfly32` | `ar_nhr_oneshot` | 262144 | no | ready | success | success | completed |
| 50 | `dragonfly32__ar_rhd__256KB` | `dragonfly32__256KB` | `dragonfly32` | `ar_rhd` | 262144 | no | ready | success | success | completed |
| 51 | `fullmesh32__ar_fullmesh__1MB` | `fullmesh32__1MB` | `fullmesh32` | `ar_fullmesh` | 1048576 | no | ready | success | success | completed |
| 52 | `fullmesh32__ar_ring__1MB` | `fullmesh32__1MB` | `fullmesh32` | `ar_ring` | 1048576 | no | ready | success | success | completed |
| 53 | `fullmesh32__ar_nhr__1MB` | `fullmesh32__1MB` | `fullmesh32` | `ar_nhr` | 1048576 | no | ready | success | success | completed |
| 54 | `fullmesh32__ar_nhr_oneshot__1MB` | `fullmesh32__1MB` | `fullmesh32` | `ar_nhr_oneshot` | 1048576 | no | ready | success | success | completed |
| 55 | `fullmesh32__ar_rhd__1MB` | `fullmesh32__1MB` | `fullmesh32` | `ar_rhd` | 1048576 | no | ready | success | success | completed |
| 56 | `ring32__ar_fullmesh__1MB` | `ring32__1MB` | `ring32` | `ar_fullmesh` | 1048576 | no | ready | success | success | completed |
| 57 | `ring32__ar_ring__1MB` | `ring32__1MB` | `ring32` | `ar_ring` | 1048576 | no | ready | success | success | completed |
| 58 | `ring32__ar_nhr__1MB` | `ring32__1MB` | `ring32` | `ar_nhr` | 1048576 | no | ready | success | success | completed |
| 59 | `ring32__ar_nhr_oneshot__1MB` | `ring32__1MB` | `ring32` | `ar_nhr_oneshot` | 1048576 | no | ready | success | success | completed |
| 60 | `ring32__ar_rhd__1MB` | `ring32__1MB` | `ring32` | `ar_rhd` | 1048576 | no | ready | success | success | completed |
| 61 | `ndfm4x8__ar_fullmesh__1MB` | `ndfm4x8__1MB` | `ndfm4x8` | `ar_fullmesh` | 1048576 | no | ready | success | success | completed |
| 62 | `ndfm4x8__ar_ring__1MB` | `ndfm4x8__1MB` | `ndfm4x8` | `ar_ring` | 1048576 | no | ready | success | success | completed |
| 63 | `ndfm4x8__ar_nhr__1MB` | `ndfm4x8__1MB` | `ndfm4x8` | `ar_nhr` | 1048576 | no | ready | success | success | completed |
| 64 | `ndfm4x8__ar_nhr_oneshot__1MB` | `ndfm4x8__1MB` | `ndfm4x8` | `ar_nhr_oneshot` | 1048576 | no | ready | success | success | completed |
| 65 | `ndfm4x8__ar_rhd__1MB` | `ndfm4x8__1MB` | `ndfm4x8` | `ar_rhd` | 1048576 | no | ready | success | success | completed |
| 66 | `clos8l4s__ar_fullmesh__1MB` | `clos8l4s__1MB` | `clos8l4s` | `ar_fullmesh` | 1048576 | no | ready | success | success | completed |
| 67 | `clos8l4s__ar_ring__1MB` | `clos8l4s__1MB` | `clos8l4s` | `ar_ring` | 1048576 | no | ready | success | success | completed |
| 68 | `clos8l4s__ar_nhr__1MB` | `clos8l4s__1MB` | `clos8l4s` | `ar_nhr` | 1048576 | no | ready | success | success | completed |
| 69 | `clos8l4s__ar_nhr_oneshot__1MB` | `clos8l4s__1MB` | `clos8l4s` | `ar_nhr_oneshot` | 1048576 | no | ready | success | success | completed |
| 70 | `clos8l4s__ar_rhd__1MB` | `clos8l4s__1MB` | `clos8l4s` | `ar_rhd` | 1048576 | no | ready | success | success | completed |
| 71 | `dragonfly32__ar_fullmesh__1MB` | `dragonfly32__1MB` | `dragonfly32` | `ar_fullmesh` | 1048576 | no | ready | success | success | completed |
| 72 | `dragonfly32__ar_ring__1MB` | `dragonfly32__1MB` | `dragonfly32` | `ar_ring` | 1048576 | no | ready | success | success | completed |
| 73 | `dragonfly32__ar_nhr__1MB` | `dragonfly32__1MB` | `dragonfly32` | `ar_nhr` | 1048576 | no | ready | success | success | completed |
| 74 | `dragonfly32__ar_nhr_oneshot__1MB` | `dragonfly32__1MB` | `dragonfly32` | `ar_nhr_oneshot` | 1048576 | no | ready | success | success | completed |
| 75 | `dragonfly32__ar_rhd__1MB` | `dragonfly32__1MB` | `dragonfly32` | `ar_rhd` | 1048576 | no | ready | success | success | completed |
| 76 | `fullmesh32__ar_fullmesh__4MB` | `fullmesh32__4MB` | `fullmesh32` | `ar_fullmesh` | 4194304 | no | ready | success | success | completed |
| 77 | `fullmesh32__ar_ring__4MB` | `fullmesh32__4MB` | `fullmesh32` | `ar_ring` | 4194304 | no | ready | success | success | completed |
| 78 | `fullmesh32__ar_nhr__4MB` | `fullmesh32__4MB` | `fullmesh32` | `ar_nhr` | 4194304 | no | ready | success | success | completed |
| 79 | `fullmesh32__ar_nhr_oneshot__4MB` | `fullmesh32__4MB` | `fullmesh32` | `ar_nhr_oneshot` | 4194304 | no | ready | success | success | completed |
| 80 | `fullmesh32__ar_rhd__4MB` | `fullmesh32__4MB` | `fullmesh32` | `ar_rhd` | 4194304 | no | ready | success | success | completed |
| 81 | `ring32__ar_fullmesh__4MB` | `ring32__4MB` | `ring32` | `ar_fullmesh` | 4194304 | no | ready | success | success | timeout |
| 82 | `ring32__ar_ring__4MB` | `ring32__4MB` | `ring32` | `ar_ring` | 4194304 | no | ready | success | success | completed |
| 83 | `ring32__ar_nhr__4MB` | `ring32__4MB` | `ring32` | `ar_nhr` | 4194304 | no | ready | success | success | completed |
| 84 | `ring32__ar_nhr_oneshot__4MB` | `ring32__4MB` | `ring32` | `ar_nhr_oneshot` | 4194304 | no | ready | success | success | completed |
| 85 | `ring32__ar_rhd__4MB` | `ring32__4MB` | `ring32` | `ar_rhd` | 4194304 | no | ready | success | success | timeout |
| 86 | `ndfm4x8__ar_fullmesh__4MB` | `ndfm4x8__4MB` | `ndfm4x8` | `ar_fullmesh` | 4194304 | no | ready | success | success | completed |
| 87 | `ndfm4x8__ar_ring__4MB` | `ndfm4x8__4MB` | `ndfm4x8` | `ar_ring` | 4194304 | no | ready | success | success | completed |
| 88 | `ndfm4x8__ar_nhr__4MB` | `ndfm4x8__4MB` | `ndfm4x8` | `ar_nhr` | 4194304 | no | ready | success | success | completed |
| 89 | `ndfm4x8__ar_nhr_oneshot__4MB` | `ndfm4x8__4MB` | `ndfm4x8` | `ar_nhr_oneshot` | 4194304 | no | ready | success | success | completed |
| 90 | `ndfm4x8__ar_rhd__4MB` | `ndfm4x8__4MB` | `ndfm4x8` | `ar_rhd` | 4194304 | no | ready | success | success | completed |
| 91 | `clos8l4s__ar_fullmesh__4MB` | `clos8l4s__4MB` | `clos8l4s` | `ar_fullmesh` | 4194304 | no | ready | success | success | completed |
| 92 | `clos8l4s__ar_ring__4MB` | `clos8l4s__4MB` | `clos8l4s` | `ar_ring` | 4194304 | no | ready | success | success | completed |
| 93 | `clos8l4s__ar_nhr__4MB` | `clos8l4s__4MB` | `clos8l4s` | `ar_nhr` | 4194304 | no | ready | success | success | completed |
| 94 | `clos8l4s__ar_nhr_oneshot__4MB` | `clos8l4s__4MB` | `clos8l4s` | `ar_nhr_oneshot` | 4194304 | no | ready | success | success | completed |
| 95 | `clos8l4s__ar_rhd__4MB` | `clos8l4s__4MB` | `clos8l4s` | `ar_rhd` | 4194304 | no | ready | success | success | completed |
| 96 | `dragonfly32__ar_fullmesh__4MB` | `dragonfly32__4MB` | `dragonfly32` | `ar_fullmesh` | 4194304 | no | ready | success | success | completed |
| 97 | `dragonfly32__ar_ring__4MB` | `dragonfly32__4MB` | `dragonfly32` | `ar_ring` | 4194304 | no | ready | success | success | completed |
| 98 | `dragonfly32__ar_nhr__4MB` | `dragonfly32__4MB` | `dragonfly32` | `ar_nhr` | 4194304 | no | ready | success | success | completed |
| 99 | `dragonfly32__ar_nhr_oneshot__4MB` | `dragonfly32__4MB` | `dragonfly32` | `ar_nhr_oneshot` | 4194304 | no | ready | success | success | completed |
| 100 | `dragonfly32__ar_rhd__4MB` | `dragonfly32__4MB` | `dragonfly32` | `ar_rhd` | 4194304 | no | ready | success | success | completed |

## Unified Bus Simulation Execution

- status: `completed_with_timeouts`
- attempted cases: `100 / 100`
- completed cases: `98`
- timeout cases: `2`
- timeout case_ids: `ring32__ar_fullmesh__4MB`, `ring32__ar_rhd__4MB`
- execution records: `execution-records/` contains `100` JSON records
- completed-case artifacts: `task_statistics.csv` and `throughput.csv` are present for `98/100` case outputs
- timeout evidence: the two timeout records report `status: timeout` and no complete output artifacts
- analysis handoff: `analysis/ranking_report.md` records `5 matched`, `14 mismatched`, and `1 inconclusive` topology-payload blocks

## Durable stop conditions

- any missing input, route coverage error, unsupported runtime override, TEN failure, packet drop without retransmission, or output collision remains visible and blocks the affected case.
- after the canary, continue only after explicit user review; no automatic ranking/pruning or TEN parameter fitting is allowed.
