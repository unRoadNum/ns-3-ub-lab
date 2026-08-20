# Experiment Spec: datalink-pfc

## Goal

Validate the contract point: PFC pause and resume behavior.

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

- four concurrent 16MiB flows from NPUs 0..3 to NPU 4
- Ordinary functional transfers use `1MiB`; congestion and arbitration transfers use `16MiB`.
- Operation type is `URMA_WRITE` unless the case explicitly states `URMA_READ`.

## Network Configuration

  - FlowControl=PFC_FIXED
  - PfcUpThld=819200 bytes
  - PfcLowThld=655360 bytes
  - priorities=7,7,7,7
- Resolve every runtime attribute name and enum value against the generated parameter catalog before case generation.

## Transport Channel Mode

- `on-demand`

## Observability

- Enable only the traces named in Expected Evidence.
- Preserve the exact simulator command, return code, console log, and artifact inventory.

## Expected Evidence

Must observe:
  - PAUSE is emitted after the configured threshold
  - affected transmission pauses
  - RESUME is emitted after recovery
  - all flows complete

Must not observe:
  - RESUME before PAUSE
  - unrelated priority paused

Evidence sources:
  - flow-control trace
  - queue trace
  - task_statistics.csv

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `planned`
- generation: not run
- simulation: not run
