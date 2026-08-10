# Case ring32__ar_nhr_oneshot__256KB

- schema_version: 1
- planning_mode: `experiment-group`
- comparison_mode: `absolute-sweep`
- role: `sweep` (no baseline/treatment)
- case_id: `ring32__ar_nhr_oneshot__256KB`
- topology: `ring32` (Ring-32)
- algorithm case label: `ar_nhr_oneshot`
- payload label: `256KB`
- payload bytes per rank: `262144` bytes
- rank count: `32`; host count: `32`
- communication domains: `1`; `comm_domain_size`: `32`
- rank mapping: `rank i -> host i`, explicit linear mapping

## Claim and metric

This case belongs to the `ring32 x 256KB` block.  The primary claim is
pairwise algorithm-ordering agreement: TEN and Unified Bus are compared only within this
topology and payload block.  One block contains 10 unordered algorithm pairs; absolute
completion times are diagnostic and are not the accuracy target.

## Topology

32 hosts; link i--((i+1) mod 32); no switches.

- expected nodes: `32`
- expected physical links: `32`
- expected host degree: `2`
- switch/router forward delay: `none`
- `canonical_dragonfly`: `not_applicable`
- route policy: one deterministic shortest-hop path per source-destination; equal-hop tie is physical link-ID lexicographic order

## Unified Bus controls

- bandwidth: `400Gbps`; link propagation: `10ns`; host forward/allocation: `0ns`
- switch/router forward: `200ns`; `edge_count=1`; phase delay: `0ns`; priority: `7`
- `opType=URMA_WRITE`; transport channel mode: `on-demand` (no `transport_channel.csv`)
- `FlowControl=CBFC`; `VlScheduler=SP`; `RoutingAlgorithm=HASH`
- `UseShortestPaths=true`; `UsePacketSpray=false`; `EnableRetrans=false`
- no ECMP, multipath, packet spray, or algorithm-specific route optimization
- CBFC is a simulator-only lossless backpressure choice; TEN does not model CBFC, ACK, CNP, PFC, retransmission, or congestion control.
- all other runtime attributes come from the generated current runtime catalog snapshot.

## TEN controls

- main `time_quantum=1ns`; convergence check `0.5ns`; fallback `0.25ns` only if ordering changes
- `capacity_slots=1`; forwarding `action-store-and-forward`; intermediate buffers `unbounded`
- deterministic matching and phase-DAG critical-path calculation
- algorithm-level chunk model; explicit rank mapping; deterministic single-path routing
- predictions are frozen before any simulation; no fitting against simulator results

## Artifact contract

- inputs: `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`
- TEN outputs: `output/ten/1ns/` and `output/ten/0.5ns/`
- simulation output: `output/` (`runlog/`, `task_statistics.csv`, `throughput.csv` after an approved run)
- analysis output: `output/analysis/`

## Preparation status

- status: **prepared and TEN predictions frozen**
- simulation executed: **no**
- generated_at_utc: `2026-08-07T07:33:39+00:00`

## Input hashes

- `generate_topology.py`: `0cb9dbbe2b1732fdd962dd4814fe3aa26b75b7d7f284ed96b62d221773487e50`
- `node.csv`: `501807e7ea4c65f27667708c0992af77421f1669f0638bc771867fc571ac0cd2`
- `topology.csv`: `1887075f2a60d92658c67d65985c2fc135af90f03d10bf0606a238b6a25426fb`
- `routing_table.csv`: `5fffdb491f34f5dc86056f11afb38985d79d46b673f625a93d5896f7c19b4c61`
- `traffic.csv`: `78c3204f241ac598b75f3d2c60f8a4341b5575c1572ccf0d5803129b958fef39`
- `network_attribute.txt`: `8faa67c4fa3b3c4370b22222570f5dafed43f856a81af1e20ccdf5cc0af8bf0f`
