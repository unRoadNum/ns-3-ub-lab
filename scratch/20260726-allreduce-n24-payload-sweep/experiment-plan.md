# Experiment Plan

## Planning Mode

- package root: `scratch/20260726-allreduce-n24-payload-sweep/`
- planning mode: `experiment-group`
- study type: `payload-sensitivity-study`
- comparison mode: `absolute-sweep`
- baseline: none
- role: every matrix row is `sweep`
- experiment blocks: 15 topology-algorithm blocks
- cases per block: 3 payload sizes
- total cases: 45
- matrix order: topology, then algorithm, then `64 KiB`, `4 MiB`, `32 MiB`

## Claim

For N=24 AllReduce with network and runtime controls fixed, determine whether changing the
per-rank payload changes formula-bound tightness for three algorithms across five topologies,
and whether the prior 32 MiB conclusions generalize to smaller communication volumes.

## Controlled-Variable Design

- Each block fixes one physical topology and one concrete AllReduce algorithm.
- The only changed variable inside a block is `data_size_bytes_per_rank`.
- Payload levels are `65,536`, `4,194,304`, and `33,554,432` Byte/rank.
- Cross-block topology and algorithm comparisons are absolute metrics, not control-relative deltas.
- No case is promoted to an implicit baseline.

## Topology Validation

| topology | hosts | links | planning validation | path source |
|---|---:|---:|---|---|
| FullMesh | 24 | 276 | `C(24,2)=276` | automatic all shortest paths |
| Physical Ring | 24 | 24 | one 24-node cycle including `23 -> 0` | automatic all shortest paths |
| nDFM 4x6 | 24 | 96 | `4*C(6,2)+6*C(4,2)=96` | automatic all shortest paths |
| Clos 4L x 6S x 6H/L | 24 | 48 | `24+4*6=48` | automatic all shortest paths |
| Dragonfly p2/a3/h1/g4 | 24 | 42 | `g=a*h+1=4`; `24+12+6=42` | deterministic MIN |

Every prepared case must receive a newly generated case-local `generate_topology.py` based on
the `net_sim_builder.py` library pattern for its topology family. Copying or modifying an old
case topology script is forbidden.

## Fixed Controls

- workload family: AllReduce; algorithm fixed within each block
- `comm_domain_size=24`; `domain_count=1`; `rank_mapping=linear`; `phase_delay=0ns`
- all links, including Dragonfly global links: `400Gbps`, `10ns`
- switch forwarding delay: `1ns`
- runtime routing: `HASH`; `use_shortest_paths=true`
- FullMesh, Ring, nDFM, Clos: automatic all-shortest-path generation
- Dragonfly: deterministic MIN over the validated canonical topology
- `transport_channel_mode=on-demand`; `observability=minimal`
- `rng_run=10`; `mtp_threads=8`; `dependency_visibility_delay=10ns`
- `initial_task_start_offset_window=0ps`; `link_delay_offset_window=0ps`
- execution order: serial
- formal-run wall-clock timeout: 300 seconds per case

## Pre-Registered Predictions

1. Within every complete block, both theory time and simulation time increase with payload.
2. FullMesh for all algorithms and Physical Ring with `ar_ring` have attainment that increases
   or remains stable as payload grows.
3. The four corresponding 32 MiB rows are replication predictions based on the prior experiment
   and are expected to reproduce `0.90 <= attainment <= 1.00`; they are not blind predictions.
4. Other multi-hop or shared-fabric combinations are expected below the same-size FullMesh row
   for the same algorithm. This is comparative only and asserts no link or protocol cause.
5. The 64 KiB rows may have lower attainment because fixed protocol and scheduling overhead is
   outside the formula; this is a model-boundary hypothesis, not a proven root cause.
6. Every Physical Ring `ar_nhr` row remains in the matrix and may be marked failed-incomplete
   only after an actual preparation or execution failure.
7. Any complete row with `attainment > 1.00` is a theory-bound anomaly.
8. Every N=24 `ar_rhd` row uses the non-power-of-two recursive-halving/doubling formula branch
   and remains visible regardless of outcome.

## Falsification Signals

- A complete block with non-increasing theory or simulation time as payload grows contradicts
  the monotonic-time prediction and requires input, timing, and artifact checks.
- A complete FullMesh or Ring-ar_ring block with materially decreasing attainment as payload
  grows contradicts its payload-trend prediction.
- Failure of one of the four named 32 MiB replication rows to pass contradicts that replication
  prediction, unless the case is incomplete and therefore inconclusive.
- A complete non-FullMesh row that is not below its same-size, same-algorithm FullMesh row weakens
  the broad comparative prediction but does not by itself identify a cause.
- Missing or incomplete timing is `failed-incomplete`, never silently removed or counted as pass.
- `attainment > 1.00` triggers theory-input, unit, and makespan checks before interpretation.

## Metrics And Classification

- `T_simulation = max(taskCompletesTime(us)) - min(taskStartTime(us))` over complete task timing
- `completion_time_attainment = T_theory / T_simulation`
- `pass`: tasks complete and `0.90 <= attainment <= 1.00`
- `below-target`: tasks complete and `attainment < 0.90`
- `theory-bound-anomaly`: tasks complete and `attainment > 1.00`
- `failed-incomplete`: task set or timing incomplete
- `completion_rate = complete_cases / 45`
- `conditional_attainment_rate = pass_cases / complete_cases`
- `strict_overall_pass_rate = pass_cases / 45`
- Final reporting must preserve matrix order and show all 45 rows; averages cannot replace rows.

## Evidence Plan

- theory-derived: case-local `output/theory_summary.json`
- trace-derived: case-local `output/task_statistics.csv`
- validation-derived: case-local `output/validation_summary.json`, `.csv`, and report
- log-derived: exact command, timeout outcome, return code, and `console.log`
- required row fields: topology, algorithm, payload, expected/completed tasks, theory time,
  simulation time, attainment, completion status, classification, anomaly flags, and error
- prediction-vs-actual analysis uses `matched`, `partially_matched`, `mismatched`, or
  `inconclusive` without converting formula gaps into causal proof

## Artifact Contract

- package artifacts now: `experiment-plan.md`, `matrix.yaml`, `command-manifest.yaml`,
  `run-ledger.md`, and `cases/<case-id>/experiment-spec.md`
- future prepared inputs per case: new `generate_topology.py`, `node.csv`, `topology.csv`,
  `routing_table.csv`, `traffic.csv`, and full resolved `network_attribute.txt`
- `transport_channel.csv` is omitted in on-demand mode
- future theory, simulation, and validation outputs remain case-local
- no package-local orchestration Python script is part of this plan

## Checkpoint And Authorization State

- `checkpoint_policy=continue_full_matrix`
- `manual_approval_gate=false`
- current authorization: pre-run formula theory calculation for all preparation-ready cases
- `pre_run_theory: enabled`
- pre-run theory decision recorded: `2026-07-26`
- prepare-only approved: `2026-07-26`
- preparation status: complete; `ready=45`, `failed=0`
- pre-run theory calculation approved: `2026-07-26`
- theory status: complete; `success=45`, `failed=0`
- authorization boundary: execution selection and simulation execution remain unauthorized
- execution selection: absent by design
- simulation status: not authorized
- previous package `scratch/20260726-allreduce-n24-topology-algorithm-calibration/` is read-only
  reference context and must not be overwritten or modified
