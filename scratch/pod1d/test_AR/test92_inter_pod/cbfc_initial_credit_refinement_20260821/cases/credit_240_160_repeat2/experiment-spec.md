# Experiment Spec: credit_240_160_repeat2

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
- Result: exactly reproduces `credit_240_160`: FCT `401.432752 us`, port1 packets `1340`, network BLOCK `77`.
