# Experiment Spec

## Identity And Goal
- planning mode: `experiment-group`; case ID: `fullmesh-cd010`; role: `sweep`
- test the physical-topology by communication-domain-size interaction for Ring AllReduce

## Topology
- family: `full-mesh`; realization: `supported-family`; `host_num: 100`
- connect every host pair directly; every link is `400Gbps`, `10ns`; forward delay: `1ns`

## Workload
- `ar_ring`; `comm_domain_size: 10`; `domain_count: 10`; `data_size: 32MB/rank`
- `rank_mapping: linear`; consecutive non-overlapping domains cover all hosts; `phase_delay: 0ns`

## Routing And Runtime
- `HASH`; shortest paths only; automatic all-shortest-path generation; direct paths are unique
- `transport_channel_mode: on-demand`; observability: `balanced`; `rng-run: 10`; timing offsets: `0ps`
- all other UB attributes use one shared runtime-catalog default snapshot

## Prediction And Evidence
- prediction: results remain close to the algorithm-only Ring size trend with little extra topology penalty
- falsification: Full Mesh not being the least domain-size-sensitive topology with valid evidence rejects this topology prediction
- evidence: case-driven lower bound, whole-case makespan, attainment, effective bandwidth, and proxy bottleneck-port Tx

## Artifact And Execution State
- future inputs: `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`; no `transport_channel.csv`
- preparation: `ready`; theory: `success`; simulation: `pending-selection`; simulation remains unauthorized
