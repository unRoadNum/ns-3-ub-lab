# Experiment Spec: flow_128mib_control

## Planning Mode

- `experiment-group`

## Goal

- Provide the exact successful 128 MiB, inflight-16000 baseline for the flow-duration experiment.

## Topology And Workload

- Exact case08 topology/routes; degraded `1368:1 <-> 2736:0` link is `112Gbps`.
- One `72 -> 0`, `134217728 Byte`, `URMA_WRITE`, priority-7 task.

## Routing And Transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`; on-demand RTP; dedicated Transaction ACK channel.
- `DefaultMaxInflightPacketSize=16000`, `DefaultMaxWqeSegNum=1000`, `TpOooThreshold=16384`.

## Network Overrides

- CBFC `CbfcInitCreditCell=384`, `CbfcCtrlCrdRtrThldCell=160`.

## Observability

- Task, CBFC, Queue, and focused source-node TP debug traces enabled.
- Packet, port, lifecycle, and congestion-control traces disabled.

## Execution Record

- Status: historical success; not rerun in this package.
- Artifact source: `scratch/pod1d/test_AR/test92_inter_pod/rtp_inflight_backpressure_sweep_20260821/cases/inflight_16000`.
- Console source: `scratch/pod1d/test_AR/test92_inter_pod/rtp_inflight_backpressure_sweep_20260821/logs/inflight_16000.log`.
