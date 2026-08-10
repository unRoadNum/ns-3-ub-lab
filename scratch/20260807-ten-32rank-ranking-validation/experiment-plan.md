# TEN 32-Rank AllReduce Ranking Validation

- package: `scratch/20260807-ten-32rank-ranking-validation`
- planning mode: `experiment-group`
- comparison mode: `absolute-sweep`; no baseline/treatment
- case count: **100** = 5 topologies x 5 algorithms x 4 payloads
- block count: **20** topology x payload blocks
- primary metric: **pairwise ordering agreement within the same topology and payload block**
- absolute completion time is diagnostic only; the claim is relative algorithm ordering.

## Bound experiment

- ranks/hosts: 32/32; one communication domain of size 32; rank i maps to host i.
- payloads are per-rank bytes: 64KB=65536, 256KB=262144, 1MB=1048576, 4MB=4194304.
- algorithms: `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, `ar_rhd`.
- all algorithm pairs are compared only inside the same topology and payload block.

## Topology contract

| topology | exact realization | nodes | links | host degree |
|---|---|---:|---:|---:|
| `fullmesh32` | 32 hosts; every host pair has one direct link; no switches. | 32 | 496 | 31 |
| `ring32` | 32 hosts; link i--((i+1) mod 32); no switches. | 32 | 32 | 2 |
| `ndfm4x8` | host_id=8*row+col; row K8 plus column K4; 112+48=160 links. | 32 | 160 | 10 |
| `clos8l4s` | 32 hosts, leaves 32..39, spines 40..43; 32 host-leaf + 32 leaf-spine links. | 44 | 64 | 1 |
| `dragonfly32` | Custom Dragonfly-like 32-rank realization; 8 groups x 4 routers; not canonical Dragonfly. | 64 | 112 | 1 |

`dragonfly32` is explicitly a custom Dragonfly-like realization with `canonical_dragonfly=false`; it is not claimed to be canonical Dragonfly.

## Unified Bus controls

- 400Gbps links, 10ns propagation, 0ns host forward/allocation, 200ns switch/router forward, edge_count=1.
- phase_delay=0ns, priority=7, URMA_WRITE, transport channel mode=on-demand.
- FlowControl=CBFC, VlScheduler=SP, RoutingAlgorithm=HASH, UseShortestPaths=true, UsePacketSpray=false, EnableRetrans=false.
- topology files expose one deterministic shortest path per source-destination; no ECMP, multipath, spray, or algorithm-specific route optimization.
- CBFC prevents avoidable synchronized-burst loss in UB; TEN excludes ACK/CNP/PFC/CBFC/retransmission/congestion behavior and this is a declared model boundary.
- all remaining attributes are resolved from the current runtime catalog snapshot, shared by every case.

## TEN model and validation

- 1ns is the primary quantum; every case also runs 0.5ns convergence. If pairwise ordering changes, 0.25ns is permitted; persistent changes mark the block TEN-unstable/inconclusive.
- capacity_slots=1, action-store-and-forward, unbounded intermediate buffers, deterministic matching, phase-DAG critical path, explicit rank mapping and algorithm-level chunks.
- TEN is fully frozen before any simulation and is never fitted against simulation results.
- each block has 10 unordered pairs; block pass requires 10/10 agreement. Aggregate evidence is 20 blocks / 200 pair comparisons.

## Checkpoint

The first 25 cases are the complete 64KB canary (five algorithms on each topology). After TEN and preparation checks, execution pauses for output/completion/log safety review. A TEN-vs-simulation ordering mismatch alone does not stop the matrix; repeated buffer-full, Potential Deadlock, incomplete tasks, output collision, or another safety issue stops execution and is reported.

## Artifact contract

- package files: `experiment-plan.md`, `matrix.yaml`, `command-manifest.yaml`, `run-ledger.md`, `execution-selection.yaml`.
- per case: `experiment-spec.md`, `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`, TEN directories, simulation directory, analysis directory.
- prepare-only validation: `input-validation-report.md`, `input-validation/input-validation-report.json`, and `input-validation/cases/<case-id>.json`.
- prediction-vs-actual analysis: `analysis/ranking_report.md`, `analysis/ranking_comparison.csv`, `analysis/ranking_comparison.json`, and per-case `output/analysis/ranking_metrics.json`.
- `transport_channel.csv` is intentionally absent because the fixed transport channel mode is on-demand.
- simulation execution used the approved `execution-selection.yaml`; 99 cases completed and `ring32__ar_fullmesh__4MB` remains explicitly skipped after its safety stop.

## Scientific boundary

This experiment tests relative algorithm ordering under a fixed topology/data-volume pair. It does not assert absolute TEN completion-time accuracy. A mismatch can reflect the declared TEN-vs-UB protocol boundary and must be analyzed with trace evidence rather than hidden or fitted away.
