# Experiment Spec: traffic-alltoallv

## Goal

Validate the contract point: AllToAllV traffic completion.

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

- 16-rank pairwise AllToAllV with a fixed nonuniform byte matrix
- Ordinary functional transfers use `1MiB`; congestion and arbitration transfers use `16MiB`.
- Operation type is `URMA_WRITE` unless the case explicitly states `URMA_READ`.

## Network Configuration

  - algorithm=pairwise
  - distribution=fixed-matrix
  - matrix seed is not used
- Resolve every runtime attribute name and enum value against the generated parameter catalog before case generation.

## Transport Channel Mode

- `on-demand`

## Observability

- Enable only the traces named in Expected Evidence.
- Preserve the exact simulator command, return code, console log, and artifact inventory.

## Expected Evidence

Must observe:
  - every nonzero matrix entry completes
  - completed bytes match each matrix entry

Must not observe:
  - transfer for a zero matrix entry
  - completed byte mismatch

Evidence sources:
  - alltoallv-matrix.csv
  - traffic.csv
  - task_statistics.csv

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `planned`
- generation: not run
- simulation: not run
