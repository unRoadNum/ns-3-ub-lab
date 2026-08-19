# Run Ledger

- package: `scratch/20260811-ten-256rank-ranking-validation`
- repo root: `D:/Project/ns-3-ub` / WSL path `/mnt/d/Project/ns-3-ub`
- planning mode: `experiment-group`
- matrix authority: `matrix.yaml` (100 rows; unchanged by Run/Theory)
- command authority: `command-manifest.yaml` (100 case commands; 300 nested TEN prediction commands)
- shared runtime snapshot hash: `43f74021f585756f7e6dac79b310a84b02e6cddfe1a2f19b9f3143be9ee9f882`
- observability: `balanced`; final retained traces are TaskTrace only
- pre_run_theory: `completed; 300/300 TEN prediction commands successful`
- simulation status: `not started; waiting for stage 4 approval`
- checkpoint: pause after the first 25 cases at 64KB

## Status Semantics
- `planned`: package row exists but preparation has not started
- `ready`: case inputs pass preparation validation
- `success`: requested stage completed with required artifacts
- `failed`: explicit error; row remains visible
- `skipped`: explicit user selection; row remains visible
- `inconclusive`: missing or incomplete evidence prevents a ranking decision

## Case Status

| order | case_id | block | topology | algorithm | payload_bytes | preparation | TEN 1ns | TEN 10ns | TEN 100ns | simulation |
|---:|---|---|---|---|---:|---|---|---|---|---|
| 1 | `fullmesh256__ar_fullmesh__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | pending approval |
| 2 | `fullmesh256__ar_ring__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_ring` | 65536 | generated_and_validated | success | success | success | pending approval |
| 3 | `fullmesh256__ar_nhr__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | pending approval |
| 4 | `fullmesh256__ar_nhr_oneshot__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | pending approval |
| 5 | `fullmesh256__ar_rhd__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | pending approval |
| 6 | `ring256__ar_fullmesh__64KB` | `ring256__64KB` | `ring256` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | pending approval |
| 7 | `ring256__ar_ring__64KB` | `ring256__64KB` | `ring256` | `ar_ring` | 65536 | generated_and_validated | success | success | success | pending approval |
| 8 | `ring256__ar_nhr__64KB` | `ring256__64KB` | `ring256` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | pending approval |
| 9 | `ring256__ar_nhr_oneshot__64KB` | `ring256__64KB` | `ring256` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | pending approval |
| 10 | `ring256__ar_rhd__64KB` | `ring256__64KB` | `ring256` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | pending approval |
| 11 | `ndfm16x16__ar_fullmesh__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | pending approval |
| 12 | `ndfm16x16__ar_ring__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_ring` | 65536 | generated_and_validated | success | success | success | pending approval |
| 13 | `ndfm16x16__ar_nhr__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | pending approval |
| 14 | `ndfm16x16__ar_nhr_oneshot__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | pending approval |
| 15 | `ndfm16x16__ar_rhd__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | pending approval |
| 16 | `clos32l8s__ar_fullmesh__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | pending approval |
| 17 | `clos32l8s__ar_ring__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_ring` | 65536 | generated_and_validated | success | success | success | pending approval |
| 18 | `clos32l8s__ar_nhr__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | pending approval |
| 19 | `clos32l8s__ar_nhr_oneshot__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | pending approval |
| 20 | `clos32l8s__ar_rhd__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | pending approval |
| 21 | `dragonfly256-custom__ar_fullmesh__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | pending approval |
| 22 | `dragonfly256-custom__ar_ring__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_ring` | 65536 | generated_and_validated | success | success | success | pending approval |
| 23 | `dragonfly256-custom__ar_nhr__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | pending approval |
| 24 | `dragonfly256-custom__ar_nhr_oneshot__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | pending approval |
| 25 | `dragonfly256-custom__ar_rhd__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | pending approval |
| 26 | `fullmesh256__ar_fullmesh__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | pending approval |
| 27 | `fullmesh256__ar_ring__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_ring` | 262144 | generated_and_validated | success | success | success | pending approval |
| 28 | `fullmesh256__ar_nhr__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | pending approval |
| 29 | `fullmesh256__ar_nhr_oneshot__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | pending approval |
| 30 | `fullmesh256__ar_rhd__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | pending approval |
| 31 | `ring256__ar_fullmesh__256KB` | `ring256__256KB` | `ring256` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | pending approval |
| 32 | `ring256__ar_ring__256KB` | `ring256__256KB` | `ring256` | `ar_ring` | 262144 | generated_and_validated | success | success | success | pending approval |
| 33 | `ring256__ar_nhr__256KB` | `ring256__256KB` | `ring256` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | pending approval |
| 34 | `ring256__ar_nhr_oneshot__256KB` | `ring256__256KB` | `ring256` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | pending approval |
| 35 | `ring256__ar_rhd__256KB` | `ring256__256KB` | `ring256` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | pending approval |
| 36 | `ndfm16x16__ar_fullmesh__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | pending approval |
| 37 | `ndfm16x16__ar_ring__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_ring` | 262144 | generated_and_validated | success | success | success | pending approval |
| 38 | `ndfm16x16__ar_nhr__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | pending approval |
| 39 | `ndfm16x16__ar_nhr_oneshot__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | pending approval |
| 40 | `ndfm16x16__ar_rhd__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | pending approval |
| 41 | `clos32l8s__ar_fullmesh__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | pending approval |
| 42 | `clos32l8s__ar_ring__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_ring` | 262144 | generated_and_validated | success | success | success | pending approval |
| 43 | `clos32l8s__ar_nhr__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | pending approval |
| 44 | `clos32l8s__ar_nhr_oneshot__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | pending approval |
| 45 | `clos32l8s__ar_rhd__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | pending approval |
| 46 | `dragonfly256-custom__ar_fullmesh__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | pending approval |
| 47 | `dragonfly256-custom__ar_ring__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_ring` | 262144 | generated_and_validated | success | success | success | pending approval |
| 48 | `dragonfly256-custom__ar_nhr__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | pending approval |
| 49 | `dragonfly256-custom__ar_nhr_oneshot__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | pending approval |
| 50 | `dragonfly256-custom__ar_rhd__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | pending approval |
| 51 | `fullmesh256__ar_fullmesh__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 52 | `fullmesh256__ar_ring__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 53 | `fullmesh256__ar_nhr__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 54 | `fullmesh256__ar_nhr_oneshot__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 55 | `fullmesh256__ar_rhd__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 56 | `ring256__ar_fullmesh__4MB` | `ring256__4MB` | `ring256` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 57 | `ring256__ar_ring__4MB` | `ring256__4MB` | `ring256` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 58 | `ring256__ar_nhr__4MB` | `ring256__4MB` | `ring256` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 59 | `ring256__ar_nhr_oneshot__4MB` | `ring256__4MB` | `ring256` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 60 | `ring256__ar_rhd__4MB` | `ring256__4MB` | `ring256` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 61 | `ndfm16x16__ar_fullmesh__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 62 | `ndfm16x16__ar_ring__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 63 | `ndfm16x16__ar_nhr__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 64 | `ndfm16x16__ar_nhr_oneshot__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 65 | `ndfm16x16__ar_rhd__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 66 | `clos32l8s__ar_fullmesh__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 67 | `clos32l8s__ar_ring__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 68 | `clos32l8s__ar_nhr__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 69 | `clos32l8s__ar_nhr_oneshot__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 70 | `clos32l8s__ar_rhd__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 71 | `dragonfly256-custom__ar_fullmesh__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 72 | `dragonfly256-custom__ar_ring__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 73 | `dragonfly256-custom__ar_nhr__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 74 | `dragonfly256-custom__ar_nhr_oneshot__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 75 | `dragonfly256-custom__ar_rhd__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | pending approval |
| 76 | `fullmesh256__ar_fullmesh__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 77 | `fullmesh256__ar_ring__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 78 | `fullmesh256__ar_nhr__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 79 | `fullmesh256__ar_nhr_oneshot__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 80 | `fullmesh256__ar_rhd__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 81 | `ring256__ar_fullmesh__16MB` | `ring256__16MB` | `ring256` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 82 | `ring256__ar_ring__16MB` | `ring256__16MB` | `ring256` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 83 | `ring256__ar_nhr__16MB` | `ring256__16MB` | `ring256` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 84 | `ring256__ar_nhr_oneshot__16MB` | `ring256__16MB` | `ring256` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 85 | `ring256__ar_rhd__16MB` | `ring256__16MB` | `ring256` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 86 | `ndfm16x16__ar_fullmesh__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 87 | `ndfm16x16__ar_ring__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 88 | `ndfm16x16__ar_nhr__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 89 | `ndfm16x16__ar_nhr_oneshot__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 90 | `ndfm16x16__ar_rhd__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 91 | `clos32l8s__ar_fullmesh__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 92 | `clos32l8s__ar_ring__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 93 | `clos32l8s__ar_nhr__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 94 | `clos32l8s__ar_nhr_oneshot__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 95 | `clos32l8s__ar_rhd__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 96 | `dragonfly256-custom__ar_fullmesh__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 97 | `dragonfly256-custom__ar_ring__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 98 | `dragonfly256-custom__ar_nhr__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 99 | `dragonfly256-custom__ar_nhr_oneshot__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | pending approval |
| 100 | `dragonfly256-custom__ar_rhd__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | pending approval |

## Durable Rules
- matrix rows and manifest commands are never deleted, merged, hidden, or pruned by theory results
- no UB simulation command has run in stage 2
- TEN prediction stage completed after input generation; no UB simulation command has run
- a failed or incomplete case is retained and cannot silently contribute a ranking relation
- no output directory may be shared by two case IDs or by two TEN quantums

## Input Generation Completion
- generated and validated: `100/100` cases
- no `./ns3 run` command was executed
- TEN prediction was executed in the subsequent TEN stage; this section records input generation only
- all case inputs use the shared runtime snapshot hash recorded in each case record
- next stage: stage 4 approval and execution selection

## TEN Prediction Execution

- started_at_utc: `2026-08-18T08:50:53.639+00:00`
- finished_at_utc: `2026-08-18T10:03:37.916+00:00`
- attempted runs: 300 / 300
- successful runs: 300
- failed runs: 0
- TEN results are frozen before any UB simulation; no `./ns3 run` command was executed
- output records: `ten_predictions_1ns.csv`, `ten_predictions_10ns.csv`, `ten_predictions_100ns.csv`, `ten_wallclock.csv`, `ten_prediction_status.csv`
