# Experiment Spec

## Identity And Goal
- planning mode: `experiment-group`; case ID: `clos10l10s-cd020`; role: `sweep`
- test the physical-topology by communication-domain-size interaction for Ring AllReduce

## Topology
- family: `clos-spine-leaf`; realization: `supported-family`; `host_num: 100`; `leaf_sw_num: 10`; `spine_sw_num: 10`
- 10 hosts per leaf; every leaf connects to every spine; all links are `400Gbps`, `10ns`; forward delay: `1ns`

## Workload
- `ar_ring`; `comm_domain_size: 20`; `domain_count: 5`; `data_size: 32MB/rank`
- linear consecutive domains cover all hosts once; `phase_delay: 0ns`

## Routing And Runtime
- `HASH`; shortest paths only; automatic all-shortest-path generation; `on-demand` transport
- observability: `balanced`; `rng-run: 10`; timing offsets: `0ps`; remaining attributes use one shared default snapshot

## Prediction And Evidence
- prediction: each domain spans two leaves and introduces spine-crossing Ring edges relative to size 10
- reason: linear blocks of 20 contain two complete leaf attachment groups
- falsification: valid evidence showing no relative leaf-alignment effect weakens this prediction; 5 percent is the practical interaction threshold
- evidence: topology-aware bound, case makespan, attainment, effective bandwidth, and proxy bottleneck-port Tx

## Artifact And Execution State
- future inputs: `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`; no `transport_channel.csv`
- preparation: `ready`; theory: `success`; simulation: `pending-selection`; simulation remains unauthorized
