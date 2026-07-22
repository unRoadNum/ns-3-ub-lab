# Experiment Spec

## Identity And Goal
- planning mode: `experiment-group`; case ID: `clos10l10s-cd100`; role: `sweep`
- test the physical-topology by communication-domain-size interaction for Ring AllReduce

## Topology
- family: `clos-spine-leaf`; realization: `supported-family`; `host_num: 100`; `leaf_sw_num: 10`; `spine_sw_num: 10`
- 10 hosts per leaf; every leaf connects to every spine; all links are `400Gbps`, `10ns`; forward delay: `1ns`

## Workload
- `ar_ring`; `comm_domain_size: 100`; `domain_count: 1`; `data_size: 32MB/rank`
- the linear domain covers all hosts once; `phase_delay: 0ns`

## Routing And Runtime
- `HASH`; shortest paths only; automatic all-shortest-path generation; `on-demand` transport
- observability: `balanced`; `rng-run: 10`; timing offsets: `0ps`; remaining attributes use one shared default snapshot

## Prediction And Evidence
- prediction: the single domain spans all leaves and maximizes exposure to shared-spine path structure
- reason: every leaf participates and inter-leaf Ring edges share the spine candidate set
- falsification: valid evidence showing no relative leaf-alignment effect weakens this prediction; 5 percent is the practical interaction threshold
- evidence: topology-aware bound, case makespan, attainment, effective bandwidth, and proxy bottleneck-port Tx

## Artifact And Execution State
- future inputs: `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`; no `transport_channel.csv`
- preparation: `ready`; theory: `success`; simulation: `pending-selection`; simulation remains unauthorized
