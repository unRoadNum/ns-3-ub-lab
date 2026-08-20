# Experiment Spec: transport-dcqcn

## Goal

Validate the contract point: DCQCN feedback loop.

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

  - congestion-control=DCQCN
  - priorities=7,7,7,7
  - KminBytes=32768
  - KmaxBytes=204800
  - Pmax=0.10
  - RateAi=10000000000bps
  - HyperAiRate=10000000000bps
  - RateIncreaseTimer=1000ns
- Resolve every runtime attribute name and enum value against the generated parameter catalog before case generation.

## Transport Channel Mode

- `on-demand`

## Observability

- Enable only the traces named in Expected Evidence.
- Preserve the exact simulator command, return code, console log, and artifact inventory.

## Expected Evidence

Must observe:
  - at least one DCQCN MARK event occurs
  - at least one DCQCN CNP feedback event occurs after a MARK
  - at least one DCQCN SENDER rate-decrease event occurs after CNP feedback
  - at least one later DCQCN SENDER recovery or rate-increase event occurs
  - all four flows complete

Must not observe:
  - CNP without marking
  - flow remains incomplete

Evidence sources:
  - DCQCN trace
  - queue trace
  - task_statistics.csv

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `planned`
- generation: not run
- simulation: not run
