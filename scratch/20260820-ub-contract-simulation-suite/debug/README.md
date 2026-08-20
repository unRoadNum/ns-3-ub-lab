# Temporary 50 MB Congestion Debug Cases

These cases are isolated from the 25-case contract matrix. They reuse the
contract Clos inputs and change only the four traffic rows from 16 MiB to
50 MB (`52428800` bytes).

Prepare both cases with:

```bash
python3.12 scratch/20260820-ub-contract-simulation-suite/debug/generate_congestion_cases.py
```

Run them serially from the repository root:

```bash
python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=scratch/20260820-ub-contract-simulation-suite/debug/congestion-50mb/transport-dcqcn'
python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=scratch/20260820-ub-contract-simulation-suite/debug/congestion-50mb/transport-caqm'
```

The screenshot checks map to these links:

| Check | Node and port |
| --- | --- |
| Leaf1 -> H4 IP ECN/FECN | node 17, port 0 |
| Leaf0 -> H0 DCQCN CNP | node 16, port 0 |
| H0 -> Leaf0 queue/throughput | node 0, port 0 |

`CongestionDebugTrace_node_*_port_*.tr` contains the temporary algorithm
records. Existing `QueueTrace_*` and `PortTrace_*` files remain the evidence
for queue and link throughput changes.
