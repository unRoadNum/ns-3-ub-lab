# Experiment Spec: window_16k_control

## Planning Mode

- `experiment-group`, external control.

## Goal

- Anchor the 512 MiB RTP-window interaction sweep on the exact successful 16K result.

## Topology And Workload

- Exact case08 topology/routes and one `72 -> 0`, 512 MiB, priority-7 URMA_WRITE task.

## Routing And Transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand RTP, dedicated Transaction ACK channel.
- `(DefaultMaxInflightPacketSize, DefaultMaxWqeSegNum, TpOooThreshold) = (16000, 1000, 16384)`.

## Network Overrides And Observability

- CBFC `384/160`; Task, CBFC, Queue, and focused source TP debug enabled.
- Packet, port, lifecycle, and congestion-control traces disabled.

## Execution Record

- Historical success; artifacts reused from `flow_size_pressure_duration_sweep_20260821/cases/flow_512mib`.
- FCT `1628.049372 us`; observed inflight `16000`; node-2760 peak BLOCK concurrency `2/36`.
- `1440:1` never BLOCKed; port1/healthy packet ratio `0.998599`; no safety errors.
