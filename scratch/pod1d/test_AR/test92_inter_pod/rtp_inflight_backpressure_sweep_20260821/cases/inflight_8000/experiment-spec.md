# Experiment Spec: inflight_8000

## Planning Mode

- `experiment-group`

## Goal

- Test whether RTP inflight `8000` permits enough case08 slow-plane VOQ growth for CBFC pressure to reach Access `1440:1`.

## Topology And Workload

- Exact case08 topology/routes; degraded `1368:1 <-> 2736:0` link is `112Gbps`.
- One `72 -> 0`, `134217728 Byte`, `URMA_WRITE`, priority-7 task.

## Routing And Transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`; on-demand RTP; dedicated Transaction ACK channel.
- `DefaultMaxInflightPacketSize=8000`; `TpOooThreshold=16384`.

## Network Overrides

- CBFC `CbfcInitCreditCell=384`, `CbfcCtrlCrdRtrThldCell=160`.
- Congestion control and retransmission remain disabled; all other settings match the control.

## Observability

- Task, CBFC, Queue, and focused source-node TP debug traces enabled.
- Packet, port, lifecycle, and congestion-control traces disabled.

## Execution Record

- Status: success.
- Result: max observed inflight `8000`; FCT `407.989489 us`; slow VOQ max `1056270 B`; 18 BLOCK events on 12/36 core-to-2736 ports; zero BLOCK on node 2760 uplinks and `1440:1`.
