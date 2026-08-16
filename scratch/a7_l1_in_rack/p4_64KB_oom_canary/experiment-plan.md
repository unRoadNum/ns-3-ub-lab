# Experiment Plan

## Planning Mode
- `experiment-group`

## Claim
- Determine whether each repository-supported AllReduce schedule can run on the four-Pod A7 topology at 64KB per rank without exhausting WSL memory.

## Simulator Boundary
- OpenUSim can expose process completion, simulator time, wall-clock time, and trace artifacts.
- A confirmed OOM requires process-memory and kernel evidence; timeout or lack of completed tasks alone is not OOM evidence.
- This preparation step creates and validates inputs only. It does not execute `./ns3 run`.

## Control And Treatments
- comparison_mode: `absolute-sweep`
- sweep cases: `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, `ar_rhd`
- changed_variable: AllReduce schedule
- fixed_controls: four-Pod A7 topology, 288 ranks in one communication domain, 64KB per rank, round-robin rank mapping, HASH shortest-path routing, CBFC, on-demand TP creation, no multipath, no packet spray, no retransmission, TaskTrace-only observability, single-thread runtime (`mtp-threads=1`), `dependency-visibility-delay=0ns`, and `RngRun=10`

## Prediction And Falsification
- prediction: FullMesh has the highest schedule-object pressure and is the most likely memory stressor; NHR Oneshot has the fewest traffic rows.
- reason: at 288 ranks, FullMesh emits every ordered rank pair in two phases, while NHR Oneshot uses tree edges.
- falsification_signal: measured peak RSS or confirmed OOM evidence does not follow schedule size, or a smaller schedule consumes more memory because packet/event expansion dominates.
- evidence_plan: exact exit code, `/usr/bin/time -v` maximum resident set size, periodic process RSS, TaskTrace progress, and WSL kernel OOM messages.

## Checkpoint Policy
- checkpoint_policy: `continue_full_matrix`
- run one case at a time; after a failed case, continue only after WSL memory has recovered.
- safety stop: terminate the active process group when kernel OOM is observed or the low-memory guard is sustained; stop the matrix if WSL memory does not recover.
- manual_approval_gate: satisfied by the user's explicit simulation approval on 2026-08-16.

## Pre-Run Theory
- pre_run_theory: `declined`
- reason: TEN completion-time bounds cannot establish simulator peak-memory feasibility for this OOM canary.

## Artifact Contract
- required case inputs: `experiment-spec.md`, `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`
- intentionally omitted input: `transport_channel.csv` because transport channels are created on demand
- preparation evidence: `preparation-summary.json` plus row-for-row traffic validation
- future run evidence: command log, exit code, wall-clock time, peak RSS, TaskTrace files, and kernel OOM evidence when applicable
- metric labels: peak RSS is measured by the process wrapper; OOM classification is log-derived from process and kernel evidence

## Script Contract
- purpose: atomically generate and validate the five fixed canary cases
- entrypoint: `generate_cases.py`
- inputs: A7 topology source, repository traffic generator, runtime parameter catalog, and package-local matrix constants
- outputs: exactly five directories under `cases/` and `preparation-summary.json`
- idempotency: rerunning replaces only this package's generated `cases/` directory after staged validation succeeds
- overwrite_policy: never touches `scratch/a7_l1_in_rack/cases/` or its two-Pod results
- failure_behavior: discard the temporary stage and leave the last installed canary matrix intact
- forbidden_actions: no simulation execution and no writes outside this package except parameter-catalog refresh by the repository writer

## Analysis Notes
- Attempt 1 was inconclusive for all five matrix rows: every process failed before `Simulator::Run()` because the manifest omitted the dependency visibility override required by phase-dependent traffic.
- The retry uses the repository's established single-thread controls: `--mtp-threads=1 --dependency-visibility-delay=0ns --RngRun=10`; case CSVs are unchanged.
- Attempt 2 completed the matrix: Ring, NHR, NHR Oneshot, and RHD succeeded; FullMesh was terminated by the 768MiB WSL headroom guard after its process-group RSS reached 7055900KiB.
- No kernel OOM event occurred. The FullMesh result supports "unsafe to continue under this WSL memory envelope", but it is not evidence of a confirmed kernel OOM.
- prediction status: FullMesh `partially_matched` because it had the highest memory pressure but was stopped before a kernel OOM; the other four sweep predictions `matched` their successful completion and relative memory-pressure direction.
- Post-run TEN=1ns completed for all five algorithms. TEN predicts `NHR Oneshot < NHR < Ring < RHD < FullMesh`; completed UB results rank `RHD < NHR < NHR Oneshot < Ring`.
- TEN-vs-UB ordering agreement is 2/6 comparable pairs (33.33%); four FullMesh pairs are inconclusive because UB produced no completion metric, so strict five-algorithm accuracy is unavailable.
