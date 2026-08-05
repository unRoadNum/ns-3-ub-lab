# TEN V1 N=24 2 MiB Visibility-10ns 5x5 Accuracy Experiment Plan

## Planning Mode

- planning_mode: experiment-group
- package_root: scratch/20260804-ten-n24-2m-vd10ns-5x5-accuracy/
- study_type: interaction-study
- comparison_mode: absolute-sweep
- baseline: none
- case_count: 25
- matrix_order: topology-major, then algorithm-major
- reference_experiment: scratch/20260803-ten-n24-5x5-accuracy/
- reference_usage: structure-only; do not modify it or consume, copy, overwrite, or compare against its outputs

## Claim

Measure TEN V1 symmetric completion-time accuracy across the fixed factorial product of five
24-rank topologies and five built-in AllReduce algorithms when each rank contributes exactly
2 MiB (2097152 bytes) and task-dependency completion becomes visible after exactly 10 ns.

Relative to the structural reference experiment, both per-rank data size and dependency visibility
delay change together. This package is therefore preregistered as an interaction study. Any
difference from the reference context may be attributed only to the joint intervention
(data_size=2097152 bytes/rank, dependency_visibility_delay=10ns), never separately to either
parameter. The reference outputs are outside this experiment's evidence set.

All 25 rows are absolute sweep cases. No row is a control, and no baseline-relative delta is part
of the claim.

## Simulator Boundary

TEN V1 models the traffic.csv phase DAG, deterministic RTP endpoint selection, strict
shortest-path forwarding with HASH selection, directed-link serialization and propagation,
UB SP scheduling with round-robin service among same-priority ingress queues, 4096-byte TEN
segments, one 79-byte aggregate final transaction ACK per task, and 10 ns task-completion
visibility.

TEN V1 does not model data headers or packetization below its configured segment size, reduction
compute, finite buffers, flow-control waiting, congestion-control waiting, loss, retransmission,
fault injection, adaptive routing, RTP packet spray, multiple TP endpoint choices, or MPI/MTP
visibility behavior. The corresponding active mechanisms are disabled where the simulator exposes
a control. Remaining omissions are model limitations to measure, not parameters to tune after
results are observed.

## Factors And Sweep Cases

- factor topology: fullmesh24, ring24, ndfm4x6, clos24-l4-s6, df24-p2-a3-h1-g4
- factor allreduce_algorithm: ar_fullmesh, ar_ring, ar_nhr, ar_nhr_oneshot, ar_rhd
- within_matrix_changed_variable: (topology, allreduce_algorithm)
- cross_experiment_joint_intervention: (data_size, dependency_visibility_delay)
- role: sweep for all 25 cases
- interaction rule: do not make a data-size-only or visibility-delay-only causal claim
- grouping rule: topology- and algorithm-grouped absolute accuracy summaries are descriptive,
  not implicit baselines

Topology realizations:

- FullMesh: 24 DEVICE hosts and all 276 undirected host pairs.
- Ring: 24 DEVICE hosts in one undirected cycle with 24 links.
- NDFM 4x6: 24 DEVICE hosts arranged as four rows of six; every row is a six-host clique and
  every column is a four-host clique, giving 4*C(6,2) + 6*C(4,2) = 96 links.
- Clos: 24 DEVICE hosts, four leaf switches, six spine switches, six hosts per leaf, 24 host-leaf
  plus 24 leaf-spine links. Equal 400 Gbps links give 1:1 non-oversubscription at each leaf.
- Dragonfly: canonical pairwise p=2, a=3, h=1, g=4; 24 host-router, 12 group-local, and six
  global links, giving 42 links. The canonical constraint g = a*h + 1 holds.

## Fixed Controls

- host_num=24
- domain_count=1
- comm_domain_size=24
- rank_mapping=linear
- data_size=2097152B/rank (traffic generator input 2MB, parsed with binary MiB semantics)
- opType=URMA_WRITE
- priority=7
- phase_delay=0ns
- dependency_visibility_delay=10ns in both TEN and the ns-3 runner
- all physical links: 400Gbps, 10ns, one undirected edge per declared pair
- all nodes: forwardDelay=0ns, allocationDelay=0ns, systemId=0
- runtime: single thread, single system, non-MPI, no MTP, RngRun=10
- observability: balanced
- transport_channel_mode=precomputed
- explicit TP invariant: exactly one connection for every used (source, destination, priority);
  select lowest metric and then lexicographically smallest endpoint ports if preparation finds
  multiple eligible candidates
- ns3::UbApp::TransportMode=RTP
- ns3::UbApp::EnableMultiPath=false
- ns3::UbApp::UseShortestPaths=true
- ns3::UbTransportChannel::UseShortestPaths=true
- ns3::UbTransportChannel::UsePacketSpray=false
- ns3::UbRoutingProcess::RoutingAlgorithm=HASH
- ns3::UbTransportChannel::EnableRetrans=false
- ns3::UbSwitch::FlowControl=NONE
- ns3::UbSwitch::VlScheduler=SP
- ns3::UbQueueManager::ReservePerQueueBytes=1073741824
- ns3::UbJetty::TaSegmentBytes=65536
- UB_CC_ENABLED=false
- UB_FAULT_ENABLE=false
- no adaptive routing, congestion control, fault injection, loss injection, or retransmission
- TEN: segment_size=4096 bytes, dependency_visibility_delay=10ns, runtime_mode=single,
  arbitration_policy=ub-sp-rr, strict routing
- TEN segment_size=4096 is distinct from ns3::UbJetty::TaSegmentBytes=65536
- ar_rhd at N=24 uses recursive_halving_doubling_non_power_of_two

## Prediction And Falsification

For every preparation-ready case:

    T_TEN = ten_theory_summary.json:ten_modeled_completion_time_ns
    T_sim = 1000 * (max(taskCompletesTime(us)) - min(taskStartTime(us)))
    attainment = T_TEN / T_sim
    accuracy = min(T_TEN, T_sim) / max(T_TEN, T_sim)
    pass_90pct = complete_and_conclusive AND accuracy >= 0.90

Preregistered group targets:

- all 25 cases are complete and conclusive
- median accuracy across the fixed 25-case matrix is at least 0.95
- P10 accuracy is at least 0.90
- at least 23 of 25 cases have accuracy at least 0.90
- report strict_25_case_pass_rate separately as
  count(complete and conclusive cases with accuracy >= 0.90) / 25
- also report whether the stronger all-25 threshold holds; it is true only when
  strict_25_case_pass_rate = 1.0

P10 uses the preregistered nearest-rank definition: sort all 25 valid accuracy values ascending and
take rank ceil(0.10*25), the third-smallest value. If fewer than 25 valid values exist, the
all-complete target and P10 target fail; no reduced-denominator P10 may replace them.

Reason: the case contract fixes the phase DAG, endpoint binding, routing surface, link parameters,
runtime mode, 10 ns visibility delay, UB SP/RR arbitration surface, and mechanisms outside TEN V1.

Falsification signals:

- any incomplete or inconclusive row rejects the all-25-complete target;
- median accuracy below 0.95 rejects the median target;
- fixed-denominator P10 below 0.90 rejects the P10 target;
- fewer than 23 fixed matrix rows with conclusive accuracy at least 0.90 rejects the 23/25 target;
- T_TEN > T_sim is reported as an anomaly even if symmetric accuracy passes;
- missing tasks, mismatched input hashes, TEN rejection, unexpected loss or retransmission,
  simulation failure, or incompatible timing boundaries remain visible and do not receive an
  invented accuracy.

## Evidence Plan

1. Validate every case before TEN or simulation: exact node/link counts, traffic schema, algorithm,
   dense task IDs, 2097152-byte per-rank payload contract, priority, phase DAG, unique explicit TP
   binding, routes, attributes, runtime metadata, and output-collision safety.
2. Preserve SHA-256 hashes of node.csv, topology.csv, routing_table.csv, transport_channel.csv,
   traffic.csv, network_attribute.txt, generate_topology.py, and experiment-spec.md.
3. Use output/ten_theory_summary.json:ten_modeled_completion_time_ns as the theory-derived primary
   prediction; use ten_task_stats.csv and ten_link_stats.csv only for TEN diagnostics.
4. Derive simulation makespan from output/task_statistics.csv using the registered boundary.
   Preserve expected/completed task counts and all failure, loss, or retransmission evidence.
5. Compare only artifacts whose package root, case ID, and input hashes agree. Do not read or copy
   outputs from scratch/20260803-ten-n24-5x5-accuracy/.
6. Report all 25 rows in matrix order plus completeness, median, nearest-rank P10, count at or above
   0.90, strict_25_case_pass_rate, the stronger all-25 flag, topology-grouped accuracy,
   algorithm-grouped accuracy, anomaly count, and inconclusive count.
7. Keep failed, skipped, paused, negative, anomalous, and inconclusive rows visible. Do not
   introduce an implicit baseline or separately attribute the two-parameter intervention.

Evidence labels:

- case-derived: case CSVs, full network attribute snapshot, experiment spec, and hashes
- theory-derived: TEN V1 summary and diagnostic artifacts
- trace-derived: task_statistics.csv and throughput.csv
- log-derived: exact command, return code, timing, warnings, drops, and explicit failure text
- analysis-derived: attainment, accuracy, pass flags, quantiles, grouped summaries, and status

## Artifact Contract

Package-level planning artifacts created in this step:

- experiment-plan.md
- matrix.yaml
- command-manifest.yaml
- run-ledger.md
- cases/<case-id>/experiment-spec.md for all 25 rows

Explicitly absent in this planning-only step:

- execution-selection.yaml
- generate_topology.py
- node.csv, topology.csv, routing_table.csv, transport_channel.csv
- traffic.csv, network_attribute.txt
- output/, runlog/, console logs, TEN outputs, simulation outputs

Required prepared inputs later in every case:

- generate_topology.py
- node.csv
- topology.csv
- routing_table.csv
- transport_channel.csv
- traffic.csv
- network_attribute.txt as a full runtime-catalog snapshot
- preparation/static-validation record with exact failure text when validation fails

Required TEN outputs later in every preparation-ready case:

- output/ten_theory_summary.json
- output/ten_task_stats.csv
- output/ten_link_stats.csv

Required simulation outputs and execution evidence later:

- exact ./ns3 command, return code, start/end timestamps, runtime switches, and console log
- runlog/ and trace inventory
- output/task_statistics.csv
- output/throughput.csv
- completed and expected task counts plus drop/retransmission evidence

Required group analysis fields:

    case_id,topology,algorithm,T_TEN_ns,T_sim_ns,attainment,accuracy,
    pass_90pct,complete,anomaly,status,evidence_paths

Formula-only alpha-beta output is excluded from the primary metric and is not planned for this
experiment. TEN V1 output from ten_validate.py is the primary theory source.

## Pre-Run TEN

- pre_run_ten=enabled-for-later-stage
- theory source: TEN V1 sparse-event model
- TEN implementation: .codex/skills/openusim-theory-validate/scripts/ten_validate.py
- required TEN configuration: segment_size=4096, dependency_visibility_delay=10ns,
  runtime_mode=single, arbitration_policy=ub-sp-rr, strict routing
- current preparation status: pending for all 25 cases
- current TEN status: pending for all 25 cases
- formula-only theory: excluded from primary metrics and not planned
- preparation and TEN calculation are authorized by the user on 2026-08-04
- this authorization explicitly excludes ns-3 simulation and every ./ns3 run command

## Checkpoint Policy

- checkpoint_policy=pause_for_user
- manual_approval_gate=true
- after a later preparation approval, prepare and validate all 25 cases in canonical matrix order;
  preserve independent failures without deleting or reordering rows
- after a later TEN approval, run TEN per preparation-ready case in canonical matrix order;
  preserve per-case failures
- simulation requires a later complete execution-selection.yaml and explicit approval
- simulation canary order:
  1. fullmesh24-ar-ring
  2. ring24-ar-ring
  3. ndfm4x6-ar-ring
  4. clos24-l4-s6-ar-ring
  5. df24-p2-a3-h1-g4-ar-ring
- pause unconditionally after the five canaries and request user confirmation
- after approval, run the remaining 20 rows in canonical topology-major/algorithm-major order,
  skipping canaries already completed successfully
- execute sequentially; never launch concurrent build, test, TEN, or simulation tasks
- safety or configuration failures override continuation and remain visible in the ledger

## Startup Readiness

Checked against README.md and QUICK_START.md on 2026-08-04:

- ./ns3: present
- scratch/ns-3-ub-tools/: present
- scratch/ns-3-ub-tools/requirements.txt: present
- net_sim_builder.py, build_traffic.py, and parse_trace.py: present
- build/: present
- cmake-cache/: missing
- scratch/2nodes_single-tp/: present

The repository must not be claimed ready for preparation or simulation until the documented
configure/build state is refreshed and cmake-cache/ exists. No configure, build, dependency
installation, parameter-catalog refresh, preparation, TEN, or simulation command is authorized by
this planning-only request.

## Approval State

- planning definition: confirmed by user request
- planning package generation: authorized
- preparation / CSV generation: authorized
- TEN calculation after preparation: authorized
- simulation: not authorized
