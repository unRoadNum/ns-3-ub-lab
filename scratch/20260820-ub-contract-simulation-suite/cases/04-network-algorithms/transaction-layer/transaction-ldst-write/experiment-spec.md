# Experiment Spec: transaction-ldst-write

## Goal

Validate the contract point: LDST MEM_STORE transaction semantics (URMA write intent).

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

- one 1MiB MEM_STORE from NPU 0 to NPU 4
- Ordinary functional transfers use `1MiB`; congestion and arbitration transfers use `16MiB`.
- The LDST path uses `MEM_STORE`; the active parser maps it to the LDST store transaction.

## Network Configuration

  - opType=MEM_STORE
  - priority=7
- Resolve every runtime attribute name and enum value against the generated parameter catalog before case generation.

## Transport Channel Mode

- `on-demand`

## Observability

- Enable only the traces named in Expected Evidence.
- Preserve the exact simulator command, return code, console log, and artifact inventory.

## Expected Evidence

Must observe:
  - the LDST write transaction completes
  - the planned byte count reaches NPU 4

Must not observe:
  - unexpected response-data transaction
  - incomplete transaction

Evidence sources:
  - task_statistics.csv
  - transaction trace
  - lifecycle summary

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `planned`
- generation: not run
- simulation: not run
