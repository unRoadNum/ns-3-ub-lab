# Experiment Plan

## Planning Mode

- package root: `scratch/20260727-allreduce-topology-scale-n12-n40-n84/`
- planning mode: `experiment-group`
- study type: `topology-scale-study`
- comparison mode: `baseline`
- baseline size: `N=12`
- experiment blocks: 15 topology-family and AllReduce-algorithm blocks
- cases per block: one `control` at N=12 and two `treatment` rows at N=40 and N=84
- total cases: 45
- matrix order: N ascending, then FullMesh, Ring, nDFM, Clos, Dragonfly, then `ar_ring`, `ar_nhr`, `ar_rhd`

## Claim

With per-rank payload, link parameters, routing, and runtime controls fixed, determine how the
formula-bound tightness and scale trend of three AllReduce algorithms change across N={12,40,84}
for each of five topology families.

## Simulator Boundary

- The simulator can compare completion-time scaling and theory-bound attainment for the planned
  topology realizations.
- Each block supports a scale comparison only within one topology family and one algorithm.
- Because topology families change different structural properties as N grows, cross-topology
  differences must not be described as a pure causal effect of N.
- Completion-time differences alone cannot identify a path, port, queue, link, scheduler,
  flow-control mechanism, or protocol as the root cause.

## Control And Treatments

- comparison mode: `baseline`; the user selected `N=12` as the control size.
- In every block, N=12 is `control`; N=40 and N=84 are `treatment`.
- changed variable: `communication_scale_n`, represented jointly by `host_num=N` and
  `comm_domain_size=N`, plus the deterministic scale realization of the fixed topology family.
- fixed within each block: topology family, concrete AllReduce algorithm, payload per rank,
  domain count, mapping, phase delay, link and switch parameters, routing posture, transport
  mode, observability, RNG run, MTP threads, dependency visibility, timing offsets, and metric
  definitions.

## Topology Validation

| N | topology | hosts | links | planning validation | path plan |
|---:|---|---:|---:|---|---|
| 12 | FullMesh | 12 | 66 | `C(12,2)=66` | generic compressed all shortest paths |
| 12 | Physical Ring | 12 | 12 | one 12-host cycle | generic compressed all shortest paths |
| 12 | nDFM 3x4 | 12 | 30 | `3*4=12`; `3*C(4,2)+4*C(3,2)=30` | generic compressed all shortest paths |
| 12 | Clos 3L x 4S x 4H/L | 12 | 24 | `12%3=0`; `12/3=4`; `12+3*4=24` | specialized two-layer Clos compressed routes |
| 12 | Dragonfly p2/a2/h1/g3 | 12 | 18 | `g=a*h+1`; `p*a*g=12` | canonical pairwise deterministic MIN |
| 40 | FullMesh | 40 | 780 | `C(40,2)=780` | generic compressed all shortest paths |
| 40 | Physical Ring | 40 | 40 | one 40-host cycle | generic compressed all shortest paths |
| 40 | nDFM 5x8 | 40 | 220 | `5*8=40`; `5*C(8,2)+8*C(5,2)=220` | generic compressed all shortest paths |
| 40 | Clos 10L x 4S x 4H/L | 40 | 80 | `40%10=0`; `40/10=4`; `40+10*4=80` | specialized two-layer Clos compressed routes |
| 40 | Dragonfly p2/a4/h1/g5 | 40 | 80 | `g=a*h+1`; `p*a*g=40` | canonical pairwise deterministic MIN |
| 84 | FullMesh | 84 | 3486 | `C(84,2)=3486` | generic compressed all shortest paths |
| 84 | Physical Ring | 84 | 84 | one 84-host cycle | generic compressed all shortest paths |
| 84 | nDFM 7x12 | 84 | 714 | `7*12=84`; `7*C(12,2)+12*C(7,2)=714` | generic compressed all shortest paths |
| 84 | Clos 21L x 4S x 4H/L | 84 | 168 | `84%21=0`; `84/21=4`; `84+21*4=168` | specialized two-layer Clos compressed routes |
| 84 | Dragonfly p2/a6/h1/g7 | 84 | 210 | `g=a*h+1`; `p*a*g=84` | canonical pairwise deterministic MIN |

Every future prepared case must receive a new case-local `generate_topology.py` that calls the
`net_sim_builder.py` library. Copying or modifying an old case topology script is forbidden.
FullMesh, Ring, and nDFM use the generic compressed all-shortest-path generator. Clos uses
`gen_2layer_clos_compressed_route_table(host_num, leaf_sw_num)`. Dragonfly uses canonical
pairwise topology construction and deterministic MIN routing.

## Fixed Controls

- `data_size=4194304 Byte/rank` (4 MiB/rank)
- `host_num=N`; `comm_domain_size=N`; `domain_count=1`
- `rank_mapping=linear`; `phase_delay=0ns`
- every physical link, including Dragonfly global links: `400Gbps`, `10ns`
- `switch_forward_delay=1ns`
- `routing_algorithm=HASH`; `use_shortest_paths=true`
- `transport_channel_mode=on-demand`; `observability=minimal`
- `rng_run=10`; `mtp_threads=8`; `dependency_visibility_delay=10ns`
- `initial_task_start_offset_window=0ps`; `link_delay_offset_window=0ps`
- case execution order: sequential
- all N values are non-powers of two; every `ar_rhd` row expects the
  `recursive_halving_doubling_non_power_of_two` branch.

## Prediction And Falsification

1. FullMesh is expected to have the highest or near-highest theory-bound tightness for all three
   algorithms at each scale.
2. Physical Ring with `ar_ring` is expected to retain relatively high tightness.
3. Physical Ring with `ar_nhr` or `ar_rhd` may have simulated growth that exceeds formula growth.
4. nDFM tightness is not necessarily monotonic because its direct node degree increases with scale.
5. Clos keeps four spines; scale growth is realized primarily through more leaves.
6. Dragonfly grows from three to seven groups, so topology-algorithm interaction is expected to
   strengthen, without attributing the result to a particular global link.
7. All Physical Ring `ar_nhr` rows remain in the matrix and may fail only after an actual
   preparation or execution error.
8. Any complete `attainment>1.00` row first triggers formula-input, unit, and makespan checks.

A prediction is weakened when the corresponding complete within-block trend has the opposite
direction, or when the named comparative tightness does not appear. An incomplete case is
`failed-incomplete` and leaves its trend inconclusive. Formula gaps never prove a topology or
protocol root cause.

## Metrics And Classification

- `T_simulation=max(taskCompletesTime(us))-min(taskStartTime(us))` over a complete task set
- `completion_time_attainment=T_theory/T_simulation`
- `F_sim(N)=T_simulation(N)/T_simulation(12)`
- `F_theory(N)=T_theory(N)/T_theory(12)`
- `scaling_relative_error(N)=abs(F_theory(N)-F_sim(N))/F_sim(N)`
- `absolute-pass`: complete and `0.90<=attainment<=1.00`
- `below-target`: complete and `attainment<0.90`
- `theory-bound-anomaly`: complete and `attainment>1.00`
- `scaling-pass`: treatment row has `scaling_relative_error<=10%`
- `failed-incomplete`: task set or timing is incomplete
- N=12 establishes each block denominator; scaling classification is substantive for N=40/84.

## Evidence Plan

- case-derived inputs: `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`,
  and full resolved `network_attribute.txt`
- theory-derived: case-local `output/theory_summary.json` and `output/theory_report.md`
- trace-derived: case-local `output/task_statistics.csv`
- validation-derived: case-local validation summaries and report
- log-derived: exact command, return code, timing, failure text, and artifact inventory
- analysis retains every failed, skipped, paused, negative, anomalous, and inconclusive row and
  compares N=40/84 only with the N=12 control in the same block.

## Artifact Contract

- planning artifacts now: `experiment-plan.md`, `matrix.yaml`, `command-manifest.yaml`,
  `run-ledger.md`, and `cases/<case-id>/experiment-spec.md`
- prepared inputs per case: new `generate_topology.py`, `node.csv`, `topology.csv`,
  `routing_table.csv`, `traffic.csv`, and full resolved `network_attribute.txt`
- `transport_channel.csv` is omitted because transport is on-demand
- future theory, simulation, and validation outputs remain case-local
- no package-local orchestration Python script is part of this plan

## Checkpoint And Authorization State

- `checkpoint_policy=continue_full_matrix`
- `manual_approval_gate=false`
- planning package generation approved: `2026-07-27`
- `pre_run_theory=enabled`
- pre-run theory decision recorded: `2026-07-27`
- prepare-only approved and completed: `2026-07-27`
- preparation result: `ready=45`, `failed=0`
- pre-run theory calculation approved and completed: `2026-07-27`
- theory result: `success=45`, `failed=0`; all results are case-local
- execution selection recorded: `run_case_ids=45`, `skip_case_ids=0`; `2026-07-27`
- simulation execution formally authorized and completed: `2026-07-27`
- execution order: all N=12, then all N=40, then all N=84; strictly serial
- wall-clock timeout: `300s` for N=12/N=40; `600s` for N=84; no automatic retry
- initial matrix-pass result: `success=44`, `failed=1`, `timeout=0`, `skipped=0`
- `fullmesh-ar-rhd-n012` initially had a runner interruption before simulator process creation;
  the user later explicitly authorized one targeted retry
- targeted retry attempt 2 completed successfully: return code `0`, wall-clock `1.064s`,
  peak RSS `30912 KiB`
- current matrix case result after the authorized retry: `success=45`, `failed=0`,
  `timeout=0`, `skipped=0`
- per-case command, timestamps, return code, artifacts, wall-clock cost, and peak RSS are recorded
  in `run-ledger.md`
- `execution-selection.yaml` is present and partitions all matrix cases
- post-run theory validation completed in matrix order: `validation-complete=45`,
  `absolute-pass=12`, `below-target=33`, `theory-bound-anomaly=0`,
  `failed-incomplete=0`
- post-run validation artifacts are case-local under each case's `output/`; the 45-row group
  summary is recorded in `post-run-validation-summary.json`,
  `post-run-validation-summary.csv`, and `post-run-validation-report.md`
- no simulation rerun, scaling-trend interpretation, or directed diagnosis was initiated by
  validation
- prediction-vs-actual analysis completed using N=12 as the control in each of the 15 blocks
- analysis result: completion_rate=`45/45`; conditional_attainment_rate=`12/45`;
  strict_overall_pass_rate=`12/45`; scaling-pass=`13/30` treatment rows
- overall preregistration assessment: `partially_matched`; block status matched=`6`,
  partially_matched=`6`, mismatched=`3`, inconclusive=`0`
- analysis artifacts: `prediction-vs-actual-analysis.md` and
  `prediction-vs-actual-matrix.csv`
- analysis did not initiate a rerun, detailed trace experiment, or causal root-cause claim
