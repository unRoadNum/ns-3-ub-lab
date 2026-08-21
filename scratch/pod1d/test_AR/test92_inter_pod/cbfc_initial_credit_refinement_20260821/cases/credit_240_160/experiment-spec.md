# Experiment Spec: credit_240_160

## Goal

- Test whether `CbfcInitCreditCell=240` exposes differentiated slow-plane pressure for one case08 `72 -> 0` 128 MiB flow.

## Fixed controls

- Exact case08 topology/routes and degraded `1368:1 <-> 2736:0` 112Gbps link.
- One `72 -> 0`, `134217728 Byte`, `URMA_WRITE`, priority 7 task.
- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand RTP, dedicated Transaction ACK channel, MTP16.
- `CbfcCtrlCrdRtrThldCell=160`; all other network/transport settings copied from the source case.

## Observability

- Task and CBFC traces enabled; queue, port, packet, per-hop, congestion-control, and lifecycle traces disabled.

## Execution Record

- Status: success.
- Result: FCT `401.432752 us`; source Access port1 BLOCK `0`; port1/healthy packet ratio `0.980654`.
- Interpretation: best timing in the sweep, but not evidence of a continuous slow-plane CBFC pressure chain.
