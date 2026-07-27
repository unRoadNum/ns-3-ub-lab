# Experiment Spec

## Identity And Goal

- planning mode: `experiment-group`
- case ID: `df-p2a6h1g7-ar-rhd-n084`
- block ID: `dragonfly-ar-rhd-scale`
- study type: `topology-scale-study`
- role: `treatment`; comparison mode: `baseline`
- changed variable: `communication_scale_n=84`
- compare formula-bound tightness and scale behavior within this topology-family and algorithm block

## Topology

- family: `dragonfly`; display: Dragonfly p=2/a=6/h=1/g=7
- parameters: `host_num: 84, p: 2, a: 6, h: 1, g: 7, link_count: 210`
- expected link count and validation: `7=6*1+1; 2*6*7=84; total links=210`
- every physical link, including Dragonfly global links when applicable: `400Gbps`, `10ns`
- `switch_forward_delay=1ns`
- runtime routing: `routing_algorithm=HASH`; `use_shortest_paths=true`
- path source: `canonical-pairwise-deterministic-min`
- planned route call: `deterministic MIN route construction`
- topology script policy: preparation must create a new case-local `generate_topology.py`
  that calls the `net_sim_builder.py` library
- copying, modifying, or importing an old case topology script is forbidden

## Workload

- family: AllReduce; concrete algorithm: `ar_rhd`
- expected effective variant: `recursive_halving_doubling_non_power_of_two`
- `host_num=84`; `comm_domain_size=84`; `domain_count=1`
- `data_size=4194304 Byte` per rank (`4 MiB`)
- `rank_mapping=linear`; `phase_delay=0ns`
- all participating ranks are in one communication domain
- N=84 is not a power of two, so the expected formula and workload branch is
  `recursive_halving_doubling_non_power_of_two`

## Runtime Controls

- `transport_channel_mode=on-demand`; `transport_channel.csv` is not required
- `observability=minimal`
- `rng_run=10`; `mtp_threads=8`; `dependency_visibility_delay=10ns`
- `initial_task_start_offset_window=0ps`; `link_delay_offset_window=0ps`
- case execution is serial

## Control And Treatment

- the N=12 row in block `dragonfly-ar-rhd-scale` is the user-selected control
- this row is `treatment`
- N=40 and N=84 are compared only with the N=12 control in this same block
- topology family and algorithm stay fixed; the scale-specific topology structure follows the
  deterministic parameters recorded above

## Pre-Registered Prediction

- Dragonfly topology-algorithm interaction is expected to strengthen as the group count grows from three to seven.
- reason: The canonical family realization adds groups and associated global connectivity; completion time alone cannot identify a specific global link as the cause.
- an opposite complete within-block trend weakens this prediction
- incomplete tasks or timing produce `failed-incomplete`, not a pass
- any complete `attainment>1.00` result triggers input, unit, and makespan checks first
- completion-time gaps alone cannot identify a link, port, queue, scheduler, flow-control
  mechanism, or protocol root cause

## Metrics And Evidence

- `T_simulation=max(taskCompletesTime(us))-min(taskStartTime(us))` over complete timing
- `completion_time_attainment=T_theory/T_simulation`
- `F_sim(N)=T_simulation(N)/T_simulation(12)`
- `F_theory(N)=T_theory(N)/T_theory(12)`
- `scaling_relative_error=abs(F_theory-F_sim)/F_sim`
- absolute-pass: complete and `0.90<=attainment<=1.00`
- below-target: complete and `attainment<0.90`
- theory-bound-anomaly: complete and `attainment>1.00`
- scaling-pass: treatment and `scaling_relative_error<=10%`
- failed-incomplete: incomplete tasks or timing

## Generation Contract

- purpose: prepare this planned case without running simulation
- entrypoint: `scratch/20260727-allreduce-topology-scale-n12-n40-n84/cases/df-p2a6h1g7-ar-rhd-n084/generate_topology.py`
- inputs: this spec, matrix row, current runtime parameter catalog, and repo-native generators
- outputs: `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`,
  `network_attribute.txt`, and the new case-local topology script
- idempotency: identical approved inputs must reproduce the same case files
- overwrite policy: only this case directory may be updated during an approved prepare-only stage
- failure behavior: record the exact case error and continue according to `continue_full_matrix`
- forbidden actions: copy old topology scripts, write outside the package, compute theory without
  approval, run `./ns3 run`, or change matrix membership

## Artifact And Authorization State

- planning artifact present: `experiment-spec.md`
- prepared and validated: `generate_topology.py`, `node.csv`, `topology.csv`,
  `routing_table.csv`, `traffic.csv`, and full resolved `network_attribute.txt`
- on-demand transport intentionally omits `transport_channel.csv`
- `pre_run_theory=enabled`
- preparation: `ready`; theory: `success`; selection: `unassigned`;
  execution: `pending`
- theory artifacts: `output/theory_summary.json`, `output/theory_report.md`
- prepare-only and pre-run theory calculation completed: `2026-07-27`
- execution selection and simulation remain unauthorized
- the exact future simulation command is owned by the package `command-manifest.yaml`
