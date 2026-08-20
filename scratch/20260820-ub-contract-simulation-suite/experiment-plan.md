# UB Contract Simulation Suite Plan

## Claim

Each contracted topology, collective, protocol behavior, and network algorithm can be exercised by
one bounded OpenUSim case whose traffic completes and whose defining behavior is observable.

## Simulator Boundary

Evidence is produced by the ns-3 UnifiedBus model on GitHub `origin/next` at
`e9a67cb7b7ff496fbd3e3944aca39596a6c2c7f0`. Results are simulation evidence, not hardware
measurements.

## Package Scope

- 4 topology cases
- 5 collective traffic cases
- 2 protocol cases
- 2 transaction-layer cases
- 6 transport-layer cases
- 2 network-layer routing cases
- 4 data-link-layer cases

Total: 25 cases.

## Shared Controls

- standard Clos: 16 hosts, 4 leaves, 4 spines, 4 hosts per leaf
- link bandwidth: 400Gbps
- link delay: 1ns
- host forward delay: 1ns
- switch forward delay: 150ns
- transport channel mode: on-demand
- functional transfer size: 1MiB
- congestion and arbitration transfer size: 16MiB
- one execution per case in the first package; no seed or scale sweep

## Predictions And Falsification

Predictions and falsification signals are recorded before execution in each case specification and
in `matrix.yaml`. A case passes only when its required observations are present in the named
artifacts, its forbidden observations are absent, and all planned traffic completes.

## Evidence Plan

Use simulator task statistics for completion, packet/port traces for paths, queue traces for load and
backpressure, algorithm traces for congestion and flow control, and per-VL dequeue evidence for
arbitration. Do not use per-port throughput alone as proof of end-to-end completion.

## Checkpoint Policy

`continue_full_matrix` after case generation and explicit execution approval. Stop on unsafe output
collisions, repeated structural generation failure, or a failure that invalidates later cases.

## Artifact Contract

Planning owns the 25-case matrix, predictions, expected-result files, paths, and run command
templates. Run stage may generate the declared CSV inputs and execute the manifest, but may not add
cases or rewrite expected results after observing outputs.
