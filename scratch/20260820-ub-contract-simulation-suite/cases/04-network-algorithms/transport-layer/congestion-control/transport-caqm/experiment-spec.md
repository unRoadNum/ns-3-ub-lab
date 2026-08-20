# Experiment Spec: transport-caqm

## Goal

Validate the contract point: CAQM feedback loop.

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

  - congestion-control=CAQM
  - priorities=7,7,7,7
  - UbCaqmQt=40960 bytes
  - UbMarkProbability=1.0
- Resolve every runtime attribute name and enum value against the generated parameter catalog before case generation.

## Transport Channel Mode

- `on-demand`

## Observability

- Enable only the traces named in Expected Evidence.
- Preserve the exact simulator command, return code, console log, and artifact inventory.

## Expected Evidence

Must observe:
  - at least one CAQM ACK feedback event occurs
  - at least one CAQM SENDER response occurs after ACK feedback
  - all four flows complete

Must not observe:
  - sender response without feedback
  - flow remains incomplete

Evidence sources:
  - CAQM trace
  - queue trace
  - task_statistics.csv

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `planned`
- generation: not run
- simulation: not run
