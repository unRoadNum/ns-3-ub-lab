# Experiment Spec: transport-packet-rr

## Goal

Validate the contract point: Per-packet round-robin load balancing.

## Topology

- profile: `clos-16npu-4leaf-4spine`
- link bandwidth: `400Gbps`
- link delay: `1ns`
- host forward delay: `1ns`
- switch forward delay: `150ns`

## Routing Intent

- Use only the routes declared by the selected topology profile.
- Use shortest-path candidates unless this case explicitly tests another candidate scope.

## Workload

- four concurrent 50,000,000-byte flows from NPUs 0..3 to NPU 4
- Operation type is `URMA_WRITE` unless the case explicitly states `URMA_READ`.

## Network Configuration

  - RoutingType=PER_PACKET_SHORTEST_PATHS
  - MultipathSelector=ROUND_ROBIN
- Resolve every runtime attribute name and enum value against the generated parameter catalog before case generation.

## Transport Channel Mode

- `on-demand`

## Observability

- Enable only the traces named in Expected Evidence.
- Preserve the exact simulator command, return code, console log, and artifact inventory.

## Expected Evidence

Must observe:
  - all four equal-cost spine paths carry packets
  - candidate selection cycles in round-robin order
  - flow completes

Must not observe:
  - non-shortest path selected

Evidence sources:
  - routing decision trace with candidate ports and selected port
  - branch-port packet trace
  - task_statistics.csv

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `supported`
- generation: complete
- simulation: completed with return code 0; PKT+ACK routing sequence observed in strict RR order
