# Experiment Spec: topology-hybrid

## Goal

Validate the contract point: FullMesh plus Clos hybrid connectivity.

## Topology

- profile: `ubx-4x4-fullmesh-clos`
- link bandwidth: `400Gbps`
- link delay: `1ns`
- host forward delay: `1ns`
- switch forward delay: `150ns`

## Routing Intent

- Use only the routes declared by the selected topology profile.
- Use shortest-path candidates unless this case explicitly tests another candidate scope.

## Workload

- tiny directed AllToAll across all 16 NPUs
- Ordinary functional transfers use `1MiB`; congestion and arbitration transfers use `16MiB`.
- Operation type is `URMA_WRITE` unless the case explicitly states `URMA_READ`.

## Network Configuration

  - 4 groups with 4 hosts per group
  - group-local 4-host FullMesh
  - 4 L1 planes connecting every host
  - no L2 or 5808 layer
- Resolve every runtime attribute name and enum value against the generated parameter catalog before case generation.

## Transport Channel Mode

- `on-demand`

## Observability

- Enable only the traces named in Expected Evidence.
- Preserve the exact simulator command, return code, console log, and artifact inventory.

## Expected Evidence

Must observe:
  - all 240 directed host pairs complete
  - same-group traffic uses a direct host link
  - cross-group traffic uses one of four two-hop L1 paths

Must not observe:
  - host FullMesh used as cross-group transit
  - L2 or 5808 node present

Evidence sources:
  - task_statistics.csv
  - port trace
  - case topology inventory

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `planned`
- generation: not run
- simulation: not run
