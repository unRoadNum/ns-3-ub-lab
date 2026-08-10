# Case ndfm4x8__ar_nhr_oneshot__256KB

- schema_version: 1
- planning_mode: `experiment-group`
- comparison_mode: `absolute-sweep`
- role: `sweep` (no baseline/treatment)
- case_id: `ndfm4x8__ar_nhr_oneshot__256KB`
- topology: `ndfm4x8` (ND-FullMesh-4x8)
- algorithm case label: `ar_nhr_oneshot`
- payload label: `256KB`
- payload bytes per rank: `262144` bytes
- rank count: `32`; host count: `32`
- communication domains: `1`; `comm_domain_size`: `32`
- rank mapping: `rank i -> host i`, explicit linear mapping

## Claim and metric

This case belongs to the `ndfm4x8 x 256KB` block.  The primary claim is
pairwise algorithm-ordering agreement: TEN and Unified Bus are compared only within this
topology and payload block.  One block contains 10 unordered algorithm pairs; absolute
completion times are diagnostic and are not the accuracy target.

## Topology

host_id=8*row+col; row K8 plus column K4; 112+48=160 links.

- expected nodes: `32`
- expected physical links: `160`
- expected host degree: `10`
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
- generated_at_utc: `2026-08-07T07:34:36+00:00`

## Input hashes

- `generate_topology.py`: `5b4536a03fad7b4bf77d53e557ddf6b3bd8a2db38168b7080ccca061a3927622`
- `node.csv`: `3b5f3d9dccea917f084c2711636006cae22adc6e53fa7d3581b83f13088e56f9`
- `topology.csv`: `f0972ba3b361fefdc03aeca9880628c1578ff2750b3b7bdbe6cc7a3874331233`
- `routing_table.csv`: `020cc79f0dfaa89bb99db77f37765170ab17a92b20e7d1ff1dab1788b6527e7d`
- `traffic.csv`: `78c3204f241ac598b75f3d2c60f8a4341b5575c1572ccf0d5803129b958fef39`
- `network_attribute.txt`: `8faa67c4fa3b3c4370b22222570f5dafed43f856a81af1e20ccdf5cc0af8bf0f`
