# Experiment Spec

## Identity And Goal
- planning mode: `experiment-group`; case ID: `df-p5a4h1g5-cd005`; role: `sweep`
- test the physical-topology by communication-domain-size interaction for Ring AllReduce

## Topology
- family: `dragonfly`; realization: `supported canonical classic Dragonfly`
- `p: 5`; `a: 4`; `h: 1`; `g: 5`; `host_num: 100`; constraint `g = a*h + 1` is satisfied
- routers are full-mesh inside each group; global links are canonical-pairwise
- host, local, and global links are all `400Gbps`, `10ns`; forward delay: `1ns`

## Workload
- `ar_ring`; `comm_domain_size: 5`; `domain_count: 20`; `data_size: 32MB/rank`
- linear consecutive domains cover all hosts once; `phase_delay: 0ns`

## Routing And Runtime
- runtime `HASH`; shortest paths only; deterministic canonical MIN route generation; `on-demand` transport
- observability: `balanced`; `rng-run: 10`; timing offsets: `0ps`; remaining attributes use one shared default snapshot

## Prediction And Evidence
- prediction: each domain aligns exactly with one router and shows the strongest router-local alignment
- reason: linear blocks of five map one-to-one to router host attachments
- falsification: valid evidence showing no relative router/group alignment effect weakens this prediction; 5 percent is the practical threshold
- evidence: topology-aware bound, case makespan, attainment, effective bandwidth, and proxy bottleneck-port Tx

## Artifact And Execution State
- future inputs: `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`; no `transport_channel.csv`
- preparation: `ready`; theory: `success`; simulation: `pending-selection`; simulation remains unauthorized
