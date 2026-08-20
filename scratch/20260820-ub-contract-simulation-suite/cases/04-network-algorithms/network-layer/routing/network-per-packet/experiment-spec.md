# Experiment Spec: network-per-packet

## Goal

Validate the contract point: Network-layer per-packet routing behavior.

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

- one 16MiB flow from NPU 0 to NPU 4
- Ordinary functional transfers use `1MiB`; congestion and arbitration transfers use `16MiB`.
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
  - packets from the same flow can use different next hops
  - every selected next hop belongs to the route candidate set

Must not observe:
  - next hop outside the candidate set

Evidence sources:
  - routing decision trace
  - branch-port packet trace

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `completed`
- generation: complete
- simulation: completed; return code 0 with `detailed` per-hop packet trace
