# Case clos8l4s__ar_nhr_oneshot__256KB

- schema_version: 1
- planning_mode: `experiment-group`
- comparison_mode: `absolute-sweep`
- role: `sweep` (no baseline/treatment)
- case_id: `clos8l4s__ar_nhr_oneshot__256KB`
- topology: `clos8l4s` (Clos-8Leaf-4Spine)
- algorithm case label: `ar_nhr_oneshot`
- payload label: `256KB`
- payload bytes per rank: `262144` bytes
- rank count: `32`; host count: `32`
- communication domains: `1`; `comm_domain_size`: `32`
- rank mapping: `rank i -> host i`, explicit linear mapping

## Claim and metric

This case belongs to the `clos8l4s x 256KB` block.  The primary claim is
pairwise algorithm-ordering agreement: TEN and Unified Bus are compared only within this
topology and payload block.  One block contains 10 unordered algorithm pairs; absolute
completion times are diagnostic and are not the accuracy target.

## Topology

32 hosts, leaves 32..39, spines 40..43; 32 host-leaf + 32 leaf-spine links.

- expected nodes: `44`
- expected physical links: `64`
- expected host degree: `1`
- switch/router forward delay: `200ns`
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
- generated_at_utc: `2026-08-07T07:35:28+00:00`

## Input hashes

- `generate_topology.py`: `f2b9b16e29af429313026243e70a75a5fc2582de55f96f064491b6f91c7a4b74`
- `node.csv`: `22f972feb0f93f2ca4c88ed7ec5d2bdd6e407650ae9d6352183b1247d88ed4ec`
- `topology.csv`: `fda97e311d438c36f0f484408b302995cc8d7d04e9cf2b1c9a32e6238dfa34ee`
- `routing_table.csv`: `496e2a2f3682b2882bff1a6b599a351c24885710a83a72536ee42e79b766eb9c`
- `traffic.csv`: `78c3204f241ac598b75f3d2c60f8a4341b5575c1572ccf0d5803129b958fef39`
- `network_attribute.txt`: `8faa67c4fa3b3c4370b22222570f5dafed43f856a81af1e20ccdf5cc0af8bf0f`
