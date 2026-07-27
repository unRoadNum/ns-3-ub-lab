# Experiment Spec

## Identity And Goal

- planning mode: `experiment-group`; case ID: `clos4l6s6hpl-ar-rhd-s32m`; role: `sweep`
- block ID: `clos4l6s6hpl-ar-rhd-payload-sensitivity`; study type: `payload-sensitivity-study`
- changed variable: `data_size=33554432 Byte/rank` (`32 MiB/rank`)
- test payload sensitivity of formula-bound tightness with topology and algorithm fixed in block

## Topology

- family: `clos-spine-leaf`; host_num: 24; leaf_sw_num: 4; spine_sw_num: 6; hosts_per_leaf: 6; expected link_count: 48
- planning validation: 24 host-leaf + 4*6 leaf-spine = 48
- every physical link is `400Gbps`, `10ns`; switch forwarding delay is `1ns`
- path source: `automatic-all-shortest-paths`; runtime routing algorithm: `HASH`; shortest paths enabled
- topology script plan: create a new case-local `generate_topology.py` from the applicable
  `net_sim_builder.py` generation pattern during preparation
- copying, modifying, or importing an old case topology script is forbidden

## Workload

- family: AllReduce; concrete algorithm: `ar_rhd`
- expected effective variant: `recursive_halving_doubling_non_power_of_two`
- `comm_domain_size=24`; `domain_count=1`; all 24 ranks participate
- per-rank data size: `33554432 Byte` (`32 MiB`)
- `rank_mapping=linear`; `phase_delay=0ns`
- traffic source: built-in AllReduce schedule generation for the named algorithm

## Runtime Controls

- `transport_channel_mode=on-demand`; `observability=minimal`
- `rng_run=10`; `mtp_threads=8`; `dependency_visibility_delay=10ns`
- `initial_task_start_offset_window=0ps`; `link_delay_offset_window=0ps`
- case execution is serial; formal wall-clock timeout is 300 seconds

## Pre-Registered Prediction

- prediction class: `below-same-algorithm-fullmesh`
- prediction source: `prior-run-replication-context`
- payload trend: Theory and simulation time should be the largest in the block; this row provides the prior-condition replication point.
- comparison: If complete, expected below the same-size FullMesh ar_rhd attainment; no causal mechanism is claimed.
- any complete `attainment > 1.00` result is a theory-bound anomaly
- formula gaps are not evidence of a specific path, link, port, queue, or protocol root cause
- N=24 is non-power-of-two; preserve this row and use the recursive-halving/doubling branch

## Metrics And Evidence

- `T_simulation=max(taskCompletesTime(us))-min(taskStartTime(us))` over complete timing
- `completion_time_attainment=T_theory/T_simulation`
- pass: complete and `0.90<=attainment<=1.00`; below-target: complete and `<0.90`
- theory-bound-anomaly: complete and `>1.00`; failed-incomplete: incomplete tasks or timing
- future case-local evidence: theory summary, task statistics, validation summaries, console log

## Artifact And Authorization State

- prepared and validated `2026-07-26`: new `generate_topology.py`, `node.csv`, `topology.csv`,
  `routing_table.csv`, `traffic.csv`, and full resolved `network_attribute.txt`
- on-demand transport intentionally omits `transport_channel.csv`
- preparation: `ready`; theory: `success`; selection: `unassigned`; simulation: `pending`
- theory artifacts: `output/theory_summary.json`, `output/theory_report.md`
- pre-run theory calculation completed; execution selection and simulation remain unauthorized
- exact future run command is owned by `scratch/20260726-allreduce-n24-payload-sweep/command-manifest.yaml`
