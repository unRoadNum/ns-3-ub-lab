# Run Ledger

## Environment

- package root: `scratch/20260721-ring-allreduce-topology-domain-interaction`
- repo root: `D:/Project/ns-3-ub` / WSL `/mnt/d/Project/ns-3-ub`
- branch at planning time: `main`
- dirty status at planning time: dirty, with pre-existing user changes and untracked files
- intended runtime: WSL Ubuntu, `python3.12`
- runner entrypoint: `scratch/ub-quick-example`
- execution order: sequential
- current package stage: pre-run theory complete; awaiting simulation run/skip selection

## Startup Readiness

- source, tool submodule, critical scripts, smoke case, and an existing Linux runner artifact exist
- standard `cmake-cache/`: missing
- WSL required Python dependency `tqdm`: missing; preparation used native Windows Python
- WSL optional multipath theory dependency `scipy`: missing; theory used native Windows Python with SciPy
- existing `build-wsl/CMakeCache.txt`: non-standard, with MTP enabled
- runtime parameter catalog: present and fresh; no refresh or ns-3 query was performed
- readiness status: preparation and theory complete; simulation startup readiness remains unresolved

## Checkpoint Decisions

- comparison mode: `absolute-sweep`
- study type: `interaction-study`
- checkpoint policy: `pause_for_user`
- manual approval gate: `false`
- pre-run theory: `enabled`
- planning package generation approved: `2026-07-21`
- case input preparation approved: yes, `prepare-only`, all 30 matrix rows
- theory calculation approved: yes, pre-run case-level validation in matrix order
- simulation execution approved: no
- execution selection: not created

## Preparation Status

All 30 rows were prepared sequentially and passed the file gate plus topology, route-file,
traffic-domain, workload-control, and resolved-attribute checks. No simulation command ran.

| case_id | status | input artifact inventory | failure |
|---|---|---|---|
| ring-cd004 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| ring-cd005 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| ring-cd010 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| ring-cd020 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| ring-cd050 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| ring-cd100 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| fullmesh-cd004 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| fullmesh-cd005 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| fullmesh-cd010 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| fullmesh-cd020 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| fullmesh-cd050 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| fullmesh-cd100 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| 2dfm10x10-cd004 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| 2dfm10x10-cd005 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| 2dfm10x10-cd010 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| 2dfm10x10-cd020 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| 2dfm10x10-cd050 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| 2dfm10x10-cd100 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| clos10l10s-cd004 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| clos10l10s-cd005 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| clos10l10s-cd010 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| clos10l10s-cd020 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| clos10l10s-cd050 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| clos10l10s-cd100 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| df-p5a4h1g5-cd004 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| df-p5a4h1g5-cd005 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| df-p5a4h1g5-cd010 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| df-p5a4h1g5-cd020 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| df-p5a4h1g5-cd050 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |
| df-p5a4h1g5-cd100 | ready | node, topology, routing, traffic, attributes; no transport-channel CSV | - |

## Theory Status

| case_id | status | case-local artifact path | failure |
|---|---|---|---|
| ring-cd004 | success | `cases/ring-cd004/output/theory_summary.json`; `theory_report.md` | - |
| ring-cd005 | success | `cases/ring-cd005/output/theory_summary.json`; `theory_report.md` | - |
| ring-cd010 | success | `cases/ring-cd010/output/theory_summary.json`; `theory_report.md` | - |
| ring-cd020 | success | `cases/ring-cd020/output/theory_summary.json`; `theory_report.md` | - |
| ring-cd050 | success | `cases/ring-cd050/output/theory_summary.json`; `theory_report.md` | - |
| ring-cd100 | success | `cases/ring-cd100/output/theory_summary.json`; `theory_report.md` | - |
| fullmesh-cd004 | success | `cases/fullmesh-cd004/output/theory_summary.json`; `theory_report.md` | - |
| fullmesh-cd005 | success | `cases/fullmesh-cd005/output/theory_summary.json`; `theory_report.md` | - |
| fullmesh-cd010 | success | `cases/fullmesh-cd010/output/theory_summary.json`; `theory_report.md` | - |
| fullmesh-cd020 | success | `cases/fullmesh-cd020/output/theory_summary.json`; `theory_report.md` | - |
| fullmesh-cd050 | success | `cases/fullmesh-cd050/output/theory_summary.json`; `theory_report.md` | - |
| fullmesh-cd100 | success | `cases/fullmesh-cd100/output/theory_summary.json`; `theory_report.md` | - |
| 2dfm10x10-cd004 | success | `cases/2dfm10x10-cd004/output/theory_summary.json`; `theory_report.md` | - |
| 2dfm10x10-cd005 | success | `cases/2dfm10x10-cd005/output/theory_summary.json`; `theory_report.md` | - |
| 2dfm10x10-cd010 | success | `cases/2dfm10x10-cd010/output/theory_summary.json`; `theory_report.md` | - |
| 2dfm10x10-cd020 | success | `cases/2dfm10x10-cd020/output/theory_summary.json`; `theory_report.md` | - |
| 2dfm10x10-cd050 | success | `cases/2dfm10x10-cd050/output/theory_summary.json`; `theory_report.md` | - |
| 2dfm10x10-cd100 | success | `cases/2dfm10x10-cd100/output/theory_summary.json`; `theory_report.md` | - |
| clos10l10s-cd004 | success | `cases/clos10l10s-cd004/output/theory_summary.json`; `theory_report.md` | - |
| clos10l10s-cd005 | success | `cases/clos10l10s-cd005/output/theory_summary.json`; `theory_report.md` | - |
| clos10l10s-cd010 | success | `cases/clos10l10s-cd010/output/theory_summary.json`; `theory_report.md` | - |
| clos10l10s-cd020 | success | `cases/clos10l10s-cd020/output/theory_summary.json`; `theory_report.md` | - |
| clos10l10s-cd050 | success | `cases/clos10l10s-cd050/output/theory_summary.json`; `theory_report.md` | - |
| clos10l10s-cd100 | success | `cases/clos10l10s-cd100/output/theory_summary.json`; `theory_report.md` | - |
| df-p5a4h1g5-cd004 | success | `cases/df-p5a4h1g5-cd004/output/theory_summary.json`; `theory_report.md` | - |
| df-p5a4h1g5-cd005 | success | `cases/df-p5a4h1g5-cd005/output/theory_summary.json`; `theory_report.md` | - |
| df-p5a4h1g5-cd010 | success | `cases/df-p5a4h1g5-cd010/output/theory_summary.json`; `theory_report.md` | - |
| df-p5a4h1g5-cd020 | success | `cases/df-p5a4h1g5-cd020/output/theory_summary.json`; `theory_report.md` | - |
| df-p5a4h1g5-cd050 | success | `cases/df-p5a4h1g5-cd050/output/theory_summary.json`; `theory_report.md` | - |
| df-p5a4h1g5-cd100 | success | `cases/df-p5a4h1g5-cd100/output/theory_summary.json`; `theory_report.md` | - |

## Case Status

All simulation commands remain recorded in `command-manifest.yaml`; none has been executed.

| case_id | status | command | return code | timing | artifact inventory | failure category | retryability | interim observations |
|---|---|---|---|---|---|---|---|---|
| ring-cd004 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| ring-cd005 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| ring-cd010 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| ring-cd020 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| ring-cd050 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| ring-cd100 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| fullmesh-cd004 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| fullmesh-cd005 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| fullmesh-cd010 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| fullmesh-cd020 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| fullmesh-cd050 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| fullmesh-cd100 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| 2dfm10x10-cd004 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| 2dfm10x10-cd005 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| 2dfm10x10-cd010 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| 2dfm10x10-cd020 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| 2dfm10x10-cd050 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| 2dfm10x10-cd100 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| clos10l10s-cd004 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| clos10l10s-cd005 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| clos10l10s-cd010 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| clos10l10s-cd020 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| clos10l10s-cd050 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| clos10l10s-cd100 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| df-p5a4h1g5-cd004 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| df-p5a4h1g5-cd005 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| df-p5a4h1g5-cd010 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| df-p5a4h1g5-cd020 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| df-p5a4h1g5-cd050 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |
| df-p5a4h1g5-cd100 | pending-simulation-selection | manifest | - | - | prepared inputs; theory artifacts | - | - | simulation not run |

## Planning Notes

- all planned case inputs and case-local theory artifacts exist
- no simulation outputs or execution-selection file exists
- preparation writes the current explicit node-delay schema: `forwardDelay=1ns` and blank
  `allocationDelay`, so allocation inherits the shared runtime-catalog default
- the first theory attempt exposed a multi-port-host parser limitation; the validator was updated
  to enumerate routed destination ports consistently with on-demand TP discovery, regression-tested,
  and all rows were recalculated successfully
- theory delay accounting now includes intermediate `DEVICE` rows used by direct host fabrics;
  all inputs were refreshed and all rows were recalculated after this correction
- matrix rows must not be removed or reordered by later preparation or theory stages
- failed, skipped, paused, negative, and inconclusive rows must remain visible
