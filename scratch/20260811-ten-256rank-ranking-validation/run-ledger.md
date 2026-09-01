# Run Ledger

- package: `scratch/20260811-ten-256rank-ranking-validation`
- repo root: `D:/Project/ns-3-ub` / WSL path `/mnt/d/Project/ns-3-ub`
- planning mode: `experiment-group`
- matrix authority: `matrix.yaml` (100 rows; unchanged by Run/Theory)
- command authority: `command-manifest.yaml` (100 case commands; 300 nested TEN prediction commands)
- shared runtime snapshot hash: `43f74021f585756f7e6dac79b310a84b02e6cddfe1a2f19b9f3143be9ee9f882`
- observability: `balanced`; final retained traces are TaskTrace only
- pre_run_theory: `completed; 300/300 TEN prediction commands successful`
- simulation status: `completed_with_timeouts; 93 success, 7 timeout`
- checkpoint: first 25 cases at 64KB completed; full 100-case execution is recorded below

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
| 1 | `fullmesh256__ar_fullmesh__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | success |
| 2 | `fullmesh256__ar_ring__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_ring` | 65536 | generated_and_validated | success | success | success | success |
| 3 | `fullmesh256__ar_nhr__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | success |
| 4 | `fullmesh256__ar_nhr_oneshot__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | success |
| 5 | `fullmesh256__ar_rhd__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | success |
| 6 | `ring256__ar_fullmesh__64KB` | `ring256__64KB` | `ring256` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | success |
| 7 | `ring256__ar_ring__64KB` | `ring256__64KB` | `ring256` | `ar_ring` | 65536 | generated_and_validated | success | success | success | success |
| 8 | `ring256__ar_nhr__64KB` | `ring256__64KB` | `ring256` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | success |
| 9 | `ring256__ar_nhr_oneshot__64KB` | `ring256__64KB` | `ring256` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | success |
| 10 | `ring256__ar_rhd__64KB` | `ring256__64KB` | `ring256` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | success |
| 11 | `ndfm16x16__ar_fullmesh__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | success |
| 12 | `ndfm16x16__ar_ring__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_ring` | 65536 | generated_and_validated | success | success | success | success |
| 13 | `ndfm16x16__ar_nhr__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | success |
| 14 | `ndfm16x16__ar_nhr_oneshot__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | success |
| 15 | `ndfm16x16__ar_rhd__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | success |
| 16 | `clos32l8s__ar_fullmesh__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | success |
| 17 | `clos32l8s__ar_ring__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_ring` | 65536 | generated_and_validated | success | success | success | success |
| 18 | `clos32l8s__ar_nhr__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | success |
| 19 | `clos32l8s__ar_nhr_oneshot__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | success |
| 20 | `clos32l8s__ar_rhd__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | success |
| 21 | `dragonfly256-custom__ar_fullmesh__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | success |
| 22 | `dragonfly256-custom__ar_ring__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_ring` | 65536 | generated_and_validated | success | success | success | success |
| 23 | `dragonfly256-custom__ar_nhr__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | success |
| 24 | `dragonfly256-custom__ar_nhr_oneshot__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | success |
| 25 | `dragonfly256-custom__ar_rhd__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | success |
| 26 | `fullmesh256__ar_fullmesh__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | success |
| 27 | `fullmesh256__ar_ring__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_ring` | 262144 | generated_and_validated | success | success | success | success |
| 28 | `fullmesh256__ar_nhr__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | success |
| 29 | `fullmesh256__ar_nhr_oneshot__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | success |
| 30 | `fullmesh256__ar_rhd__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | success |
| 31 | `ring256__ar_fullmesh__256KB` | `ring256__256KB` | `ring256` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | success |
| 32 | `ring256__ar_ring__256KB` | `ring256__256KB` | `ring256` | `ar_ring` | 262144 | generated_and_validated | success | success | success | success |
| 33 | `ring256__ar_nhr__256KB` | `ring256__256KB` | `ring256` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | success |
| 34 | `ring256__ar_nhr_oneshot__256KB` | `ring256__256KB` | `ring256` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | success |
| 35 | `ring256__ar_rhd__256KB` | `ring256__256KB` | `ring256` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | success |
| 36 | `ndfm16x16__ar_fullmesh__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | success |
| 37 | `ndfm16x16__ar_ring__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_ring` | 262144 | generated_and_validated | success | success | success | success |
| 38 | `ndfm16x16__ar_nhr__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | success |
| 39 | `ndfm16x16__ar_nhr_oneshot__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | success |
| 40 | `ndfm16x16__ar_rhd__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | success |
| 41 | `clos32l8s__ar_fullmesh__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | success |
| 42 | `clos32l8s__ar_ring__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_ring` | 262144 | generated_and_validated | success | success | success | success |
| 43 | `clos32l8s__ar_nhr__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | success |
| 44 | `clos32l8s__ar_nhr_oneshot__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | success |
| 45 | `clos32l8s__ar_rhd__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | success |
| 46 | `dragonfly256-custom__ar_fullmesh__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | success |
| 47 | `dragonfly256-custom__ar_ring__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_ring` | 262144 | generated_and_validated | success | success | success | success |
| 48 | `dragonfly256-custom__ar_nhr__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | success |
| 49 | `dragonfly256-custom__ar_nhr_oneshot__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | success |
| 50 | `dragonfly256-custom__ar_rhd__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | success |
| 51 | `fullmesh256__ar_fullmesh__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | success |
| 52 | `fullmesh256__ar_ring__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | success |
| 53 | `fullmesh256__ar_nhr__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | success |
| 54 | `fullmesh256__ar_nhr_oneshot__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | success |
| 55 | `fullmesh256__ar_rhd__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | success |
| 56 | `ring256__ar_fullmesh__4MB` | `ring256__4MB` | `ring256` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | timeout |
| 57 | `ring256__ar_ring__4MB` | `ring256__4MB` | `ring256` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | success |
| 58 | `ring256__ar_nhr__4MB` | `ring256__4MB` | `ring256` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | success |
| 59 | `ring256__ar_nhr_oneshot__4MB` | `ring256__4MB` | `ring256` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | success |
| 60 | `ring256__ar_rhd__4MB` | `ring256__4MB` | `ring256` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | timeout |
| 61 | `ndfm16x16__ar_fullmesh__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | success |
| 62 | `ndfm16x16__ar_ring__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | success |
| 63 | `ndfm16x16__ar_nhr__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | success |
| 64 | `ndfm16x16__ar_nhr_oneshot__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | success |
| 65 | `ndfm16x16__ar_rhd__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | success |
| 66 | `clos32l8s__ar_fullmesh__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | success |
| 67 | `clos32l8s__ar_ring__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | success |
| 68 | `clos32l8s__ar_nhr__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | success |
| 69 | `clos32l8s__ar_nhr_oneshot__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | success |
| 70 | `clos32l8s__ar_rhd__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | success |
| 71 | `dragonfly256-custom__ar_fullmesh__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | success |
| 72 | `dragonfly256-custom__ar_ring__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | success |
| 73 | `dragonfly256-custom__ar_nhr__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | success |
| 74 | `dragonfly256-custom__ar_nhr_oneshot__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | success |
| 75 | `dragonfly256-custom__ar_rhd__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | success |
| 76 | `fullmesh256__ar_fullmesh__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | success |
| 77 | `fullmesh256__ar_ring__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | success |
| 78 | `fullmesh256__ar_nhr__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | success |
| 79 | `fullmesh256__ar_nhr_oneshot__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | success |
| 80 | `fullmesh256__ar_rhd__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | success |
| 81 | `ring256__ar_fullmesh__16MB` | `ring256__16MB` | `ring256` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | timeout |
| 82 | `ring256__ar_ring__16MB` | `ring256__16MB` | `ring256` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | success |
| 83 | `ring256__ar_nhr__16MB` | `ring256__16MB` | `ring256` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | timeout |
| 84 | `ring256__ar_nhr_oneshot__16MB` | `ring256__16MB` | `ring256` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | success |
| 85 | `ring256__ar_rhd__16MB` | `ring256__16MB` | `ring256` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | timeout |
| 86 | `ndfm16x16__ar_fullmesh__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | success |
| 87 | `ndfm16x16__ar_ring__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | success |
| 88 | `ndfm16x16__ar_nhr__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | success |
| 89 | `ndfm16x16__ar_nhr_oneshot__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | success |
| 90 | `ndfm16x16__ar_rhd__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | success |
| 91 | `clos32l8s__ar_fullmesh__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | success |
| 92 | `clos32l8s__ar_ring__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | success |
| 93 | `clos32l8s__ar_nhr__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | success |
| 94 | `clos32l8s__ar_nhr_oneshot__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | success |
| 95 | `clos32l8s__ar_rhd__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | success |
| 96 | `dragonfly256-custom__ar_fullmesh__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | timeout |
| 97 | `dragonfly256-custom__ar_ring__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | success |
| 98 | `dragonfly256-custom__ar_nhr__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | success |
| 99 | `dragonfly256-custom__ar_nhr_oneshot__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | success |
| 100 | `dragonfly256-custom__ar_rhd__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | timeout |

## Durable Rules
- matrix rows and manifest commands are never deleted, merged, hidden, or pruned by theory results
- the recorded Unified Bus simulation executed all 100 manifest cases under `execution-selection-mtp1.yaml`; 93 cases succeeded and 7 timed out
- TEN prediction stage completed before simulation; TEN outputs remain frozen for comparison
- a failed or incomplete case is retained and cannot silently contribute a ranking relation
- no output directory may be shared by two case IDs or by two TEN quantums

## Input Generation Completion
- generated and validated: `100/100` cases
- during input generation, no `./ns3 run` command was executed
- TEN prediction was executed in the subsequent TEN stage; this section records input generation only
- all case inputs use the shared runtime snapshot hash recorded in each case record
- next stage: post-run analysis and TEN-vs-UB comparison

## TEN Prediction Execution

- started_at_utc: `2026-08-18T08:50:53.639+00:00`
- finished_at_utc: `2026-08-18T10:03:37.916+00:00`
- attempted runs: 300 / 300
- successful runs: 300
- failed runs: 0
- TEN results were frozen before the Unified Bus simulation; outcomes are recorded in the section below
- output records: `ten_predictions_1ns.csv`, `ten_predictions_10ns.csv`, `ten_predictions_100ns.csv`, `ten_wallclock.csv`, `ten_prediction_status.csv`

## Unified Bus Simulation Execution

- execution selection: `execution-selection-mtp1.yaml` (`ub_simulation_authorized: true`)
- status: `completed_with_timeouts`
- attempted cases: `100 / 100`
- successful cases: `93`
- timeout cases: `7`
- timeout case_ids: `dragonfly256-custom__ar_fullmesh__16MB`, `dragonfly256-custom__ar_rhd__16MB`, `ring256__ar_fullmesh__16MB`, `ring256__ar_fullmesh__4MB`, `ring256__ar_nhr__16MB`, `ring256__ar_rhd__16MB`, `ring256__ar_rhd__4MB`
- result root: `simulation/ub-run-results-mtp1/`
- status source: `simulation/ub-run-results-mtp1/<case-id>/status.json`
- successful-case artifacts: `.simulation_finished`, `task_statistics.csv`, and `throughput.csv` are present for `93/100` case outputs
- timeout evidence: all seven timeout records remain visible and have no complete `task_statistics.csv` or `throughput.csv`
- analysis handoff: retain all `100` matrix rows for post-run TEN-vs-UB comparison
