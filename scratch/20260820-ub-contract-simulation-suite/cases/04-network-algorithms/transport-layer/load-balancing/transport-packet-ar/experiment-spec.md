# Experiment Spec: transport-packet-ar

## Goal

Validate the contract point: Per-packet adaptive load balancing.

## Topology

- profile: `clos-16npu-4leaf-4spine`
- link bandwidth: `400Gbps`, except Leaf 16 port 4 to Spine 20 port 0 at `100Gbps`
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
  - MultipathSelector=ADAPTIVE
- Resolve every runtime attribute name and enum value against the generated parameter catalog before case generation.

## Transport Channel Mode

- `on-demand`

## Observability

- Enable only the traces named in Expected Evidence.
- Preserve the exact simulator command, return code, console log, and artifact inventory.

## Expected Evidence

Must observe:
  - queue and port traces expose the 100Gbps Leaf 16 port 4 to Spine 20 bottleneck
  - Leaf 16 port 4 to Spine 20 carries fewer data packets or bytes than ports 5..7 after load forms
  - all flows complete

Must not observe:
  - non-candidate output port selected

Evidence sources:
  - routing decision trace with each candidate's pre-selection load and selected port
  - queue trace
  - branch-port packet trace
  - task_statistics.csv

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `supported`
- generation: complete
- simulation: completed with return code 0
