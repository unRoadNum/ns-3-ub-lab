# Experiment Spec

## Identity And Goal
- planning mode: `experiment-group`; case ID: `ring-cd050`; role: `sweep`
- test the physical-topology by communication-domain-size interaction for Ring AllReduce

## Topology
- family: `ring`; realization: `supported-family`; `host_num: 100`
- connect hosts `i` and `(i+1) mod 100`; every link is `400Gbps`, `10ns`
- host forward delay: `1ns`

## Workload
- `ar_ring`; `comm_domain_size: 50`; `domain_count: 2`; `data_size: 32MB/rank`
- `rank_mapping: linear`; domains are consecutive blocks of 50 covering hosts 0 through 99 once
- `phase_delay: 0ns`; generated operation type: `URMA_WRITE`

## Routing And Runtime
- `routing_algorithm: HASH`; `use_shortest_paths: true`; `path_source: auto-path-finder`
- generate all shortest-path candidates; `transport_channel_mode: on-demand`
- observability: `balanced`; `rng-run: 10`; timing-offset windows: `0ps`
- all other UB attributes use one shared runtime-catalog default snapshot

## Prediction And Evidence
- prediction: each domain has a 49-hop closure on its shorter contiguous arc, exposing the largest small-domain Ring path-delay penalty
- falsification: after the Ring size term is accounted for, interaction below 5 percent weakens the claim
- primary evidence: case-driven lower bound, whole-case makespan, and theory attainment
- secondary evidence: per-rank and aggregate payload bandwidth; bottleneck-port Tx is proxy evidence only

## Artifact And Execution State
- future required inputs: `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`
- `transport_channel.csv` is intentionally absent; expected outputs are defined in the package plan
- preparation: `ready`; theory: `success`; simulation: `pending-selection`
- prepared inputs and case-local theory artifacts are present; simulation remains unauthorized
