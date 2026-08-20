# Experiment Spec: transport-flow-ecmp

## Goal

Validate the contract point: Per-flow ECMP over equal-cost shortest paths.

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

  - RoutingType=PER_FLOW_SHORTEST_PATHS
  - MultipathSelector=HASH64
- Resolve every runtime attribute name and enum value against the generated parameter catalog before case generation.

## Transport Channel Mode

- `on-demand`

## Observability

- Enable only the traces named in Expected Evidence.
- Preserve the exact simulator command, return code, console log, and artifact inventory.

## Expected Evidence

Must observe:
  - each flow keeps one spine path
  - the four flows collectively use at least two spine paths
  - all flows complete

Must not observe:
  - one flow changes spine path
  - non-shortest path selected

Evidence sources:
  - routing decision trace keyed by source/destination addresses and ports with hash
  - branch-port packet trace keyed by flow
  - task_statistics.csv

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `planned`
- generation: not run
- simulation: not run
