# Experiment Spec: clos24-l4-s6-ar-rhd

## Planning Mode And Identity

- planning_mode=experiment-group
- comparison_mode=absolute-sweep
- study_type=interaction-study
- role=sweep
- canonical_order=20
- case_dir=scratch/20260804-ten-n24-2m-vd10ns-5x5-accuracy/cases/clos24-l4-s6-ar-rhd
- canary=false; eligible only after the five-canary manual gate is released

## Goal

Measure TEN V1 symmetric completion-time accuracy for ar_rhd on Clos 24 (4 leaf, 6 spine)
with N=24, exactly 2097152 bytes per rank, and exactly 10ns dependency visibility delay. This row
belongs to a joint data-size/visibility-delay interaction study; it cannot support a separate
causal attribution to either parameter.

## Topology And Realization

- family=clos-spine-leaf; topology_id=clos24-l4-s6; realization=supported-family
- host_num=24; leaf_sw_num=4; spine_sw_num=6; six hosts per leaf; 24 % 4 = 0
- DEVICE hosts 0 through 23, leaves 24 through 27, spines 28 through 33
- 24 host-leaf plus 24 leaf-spine links: 48 total; 1:1 non-oversubscribed per leaf
- all links 400Gbps, 10ns, edge_count=1; all nodes forwardDelay=0ns, allocationDelay=0ns, systemId=0
- path_source=auto-path-finder; full explicit all-shortest-path route table for precomputed TP

## Workload

- workload_family=AllReduce
- algorithm=ar_rhd
- algorithm_variant=recursive_halving_doubling_non_power_of_two for N=24
- domain_count=1; comm_domain_size=24; rank_mapping=linear
- data_size=2097152B/rank; traffic generator input=2MB with binary MiB semantics
- opType=URMA_WRITE; priority=7; phase_delay=0ns
- dependency_visibility_delay=10ns is a runtime visibility control, not traffic phase_delay

## Routing Intent And Transport

- ns3::UbApp::TransportMode=RTP
- ns3::UbRoutingProcess::RoutingAlgorithm=HASH; no adaptive routing
- ns3::UbApp::UseShortestPaths=true
- ns3::UbTransportChannel::UseShortestPaths=true
- ns3::UbApp::EnableMultiPath=false
- ns3::UbTransportChannel::UsePacketSpray=false
- transport_channel_mode=precomputed
- require exactly one explicit TP for every used (source,destination,priority=7)
- if multiple candidates exist during preparation, use lowest metric then lexicographically
  smallest endpoint-port order

## Fixed Runtime And Network Controls

- all physical links 400Gbps with 10ns propagation delay
- single thread, single system, non-MPI, no MTP, RngRun=10
- simulator dependency_visibility_delay=10ns
- ns3::UbTransportChannel::EnableRetrans=false
- ns3::UbSwitch::FlowControl=NONE
- ns3::UbSwitch::VlScheduler=SP
- ns3::UbQueueManager::ReservePerQueueBytes=1073741824
- ns3::UbJetty::TaSegmentBytes=65536
- UB_CC_ENABLED=false; UB_FAULT_ENABLE=false
- no congestion control, fault injection, loss injection, or retransmission
- observability=balanced; preparation must write a full refreshed runtime-catalog snapshot

## Pre-Run TEN And Metric

- pre_run_ten=enabled-for-later-stage; current status=pending
- TEN segment_size=4096 bytes
- TEN dependency_visibility_delay=10ns
- TEN runtime_mode=single
- TEN arbitration_policy=ub-sp-rr; ns-3 VlScheduler=SP
- TEN strict routing is required
- TEN segment_size=4096 is intentionally distinct from TaSegmentBytes=65536
- per-case prediction: complete and conclusive with symmetric accuracy >= 0.90
- accuracy=min(T_TEN,T_sim)/max(T_TEN,T_sim)
- T_sim_ns=1000*(max(taskCompletesTime(us))-min(taskStartTime(us)))
- incomplete or incompatible evidence is inconclusive and fails the fixed-denominator strict pass
- formula-only alpha-beta theory is excluded from primary metrics

## Group Targets

- all 25 fixed matrix rows complete and conclusive
- median accuracy >= 0.95
- nearest-rank P10 (third-smallest of 25) >= 0.90
- at least 23/25 rows with complete, conclusive accuracy >= 0.90
- strict_25_case_pass_rate uses denominator 25 and is reported separately
- also report whether all 25 rows have accuracy >= 0.90

## Artifact Contract And Execution State

Planning-only artifacts now:

- experiment-spec.md only in this case directory
- no generate_topology.py, CSV, output/, runlog/, or console log

Required prepared inputs later:

- generate_topology.py, node.csv, topology.csv, routing_table.csv
- transport_channel.csv, traffic.csv, network_attribute.txt
- static validation result and SHA-256 input hashes

Required outputs later:

- output/ten_theory_summary.json
- output/ten_task_stats.csv
- output/ten_link_stats.csv
- output/task_statistics.csv
- output/throughput.csv
- runlog/ and exact console/execution record

Current state:

- preparation=pending and not authorized
- TEN=pending and not authorized
- simulation=pending and not authorized

## Startup Readiness And Isolation

- README.md and QUICK_START.md were checked on 2026-08-04
- launcher, tools, requirements, critical tool scripts, build/, and smoke case are present
- cmake-cache/ is missing; refresh documented configure/build state before preparation or execution
- scratch/20260803-ten-n24-5x5-accuracy/ is structure-only and read-only
- never consume, copy, overwrite, or compare against output artifacts from the old package

