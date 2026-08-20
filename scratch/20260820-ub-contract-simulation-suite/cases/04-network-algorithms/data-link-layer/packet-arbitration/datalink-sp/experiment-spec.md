# Experiment Spec: datalink-sp

## Goal

Validate the contract point: Strict-priority VL arbitration.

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

- four concurrent 16MiB flows: 0->4 priority 7, 1->4 priority 8, 2->4 priority 9, 3->4 priority 9
- Ordinary functional transfers use `1MiB`; congestion and arbitration transfers use `16MiB`.
- Operation type is `URMA_WRITE` unless the case explicitly states `URMA_READ`.

## Network Configuration

  - VlScheduler=SP
  - priorities=7,8,9,9
- Resolve every runtime attribute name and enum value against the generated parameter catalog before case generation.

## Transport Channel Mode

- `on-demand`

## Observability

- Enable only the traces named in Expected Evidence.
- Preserve the exact simulator command, return code, console log, and artifact inventory.

## Expected Evidence

Must observe:
  - priority 7 is served before priority 8 under common backlog
  - priority 8 is served before priority 9
  - all four flows eventually complete

Must not observe:
  - lower-priority service while a higher-priority eligible queue is continuously backlogged

Evidence sources:
  - per-VL dequeue trace
  - queue trace
  - task_statistics.csv

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `planned`
- generation: not run
- simulation: not run
