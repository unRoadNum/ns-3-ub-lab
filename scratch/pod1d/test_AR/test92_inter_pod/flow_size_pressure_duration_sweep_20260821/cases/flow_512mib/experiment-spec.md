# Experiment Spec: flow_512mib

## Planning Mode

- `experiment-group`

## Goal

- Test whether a 512 MiB transfer sustains core-layer CBFC pressure long enough to reach Access `1440:1`.

## Topology And Workload

- Exact case08 topology/routes; degraded `1368:1 <-> 2736:0` link is `112Gbps`.
- One `72 -> 0`, `536870912 Byte`, `URMA_WRITE`, priority-7 task.

## Routing And Transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`; on-demand RTP; dedicated Transaction ACK channel.
- `DefaultMaxInflightPacketSize=16000`, `DefaultMaxWqeSegNum=1000`, `TpOooThreshold=16384`.

## Network Overrides

- CBFC `CbfcInitCreditCell=384`, `CbfcCtrlCrdRtrThldCell=160`; all attributes exactly match the control.

## Observability

- Task, CBFC, Queue, and focused source-node TP debug traces enabled.
- Packet, port, lifecycle, and congestion-control traces disabled.

## Execution Record

- Status: success; return code 0.
- FCT: `1628.049372 us`; task throughput: `2638.1063 Gbps`.
- Pressure reached node-2760 uplinks (12 BLOCK events on 6 ports, peak concurrency 2) but not Access `1440:1`.
