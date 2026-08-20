# Temporary Debug Spec: congestion-50mb-dcqcn

This is an isolated debug case and is not part of the contract matrix.

## Workload

- Clos topology: 16 hosts, 4 leaf switches, 4 spine switches.
- Hosts H0-H3 (nodes 0-3) each send 50 MB (52428800 bytes) to H4 (node 4).
- Operation type: URMA_WRITE.

## Debug Links

- Leaf1 -> H4: node 17 port 0.
- Leaf0 -> H0: node 16 port 0.
- H0 -> Leaf0: node 0 port 0.

## Evidence

- runlog/CongestionDebugTrace_node_*.tr
- runlog/QueueTrace_node_0_port_0.tr
- runlog/PortTrace_node_0_port_0.tr
- runlog/task_statistics.csv and runlog/throughput.csv when emitted by the parser
