# Experiment Spec

## Identity And Goal
- planning mode: `experiment-group`; case ID: `2dfm10x10-cd100`; role: `sweep`
- test the physical-topology by communication-domain-size interaction for Ring AllReduce

## Topology
- family: `nd-full-mesh`; realization: `supported-family`; `row_num: 10`; `col_num: 10`; `host_num: 100`
- every row and every column is internally full-mesh; every link is `400Gbps`, `10ns`; forward delay: `1ns`

## Workload
- `ar_ring`; `comm_domain_size: 100`; `domain_count: 1`; `data_size: 32MB/rank`
- the linear domain covers all hosts once; `phase_delay: 0ns`

## Routing And Runtime
- `HASH`; shortest paths only; automatic all-shortest-path generation; `on-demand` transport
- observability: `balanced`; `rng-run: 10`; timing offsets: `0ps`; remaining attributes use one shared default snapshot

## Prediction And Evidence
- prediction: the single domain spans all rows and maximizes exposure to cross-row path structure
- reason: the full linear Ring traverses every row boundary in the 10 by 10 numbering
- falsification: valid evidence showing no relative row-alignment effect weakens this prediction; 5 percent is the practical interaction threshold
- evidence: topology-aware bound, case makespan, attainment, effective bandwidth, and proxy bottleneck-port Tx

## Artifact And Execution State
- future inputs: `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`; no `transport_channel.csv`
- preparation: `ready`; theory: `success`; simulation: `pending-selection`; simulation remains unauthorized
