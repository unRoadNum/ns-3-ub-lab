# Experiment Spec: case01_standard_64k

## Planning Mode

- `experiment-group`, control.

## Goal

- Measure the standard-topology `72 -> 0` 512 MiB flow with the validated 64K RTP window.

## Topology And Workload

- Canonical standard topology from test90; `1368:1 <-> 2736:0` is `224Gbps`.
- One `72 -> 0`, 536870912-byte, priority-7 URMA_WRITE task.

## Routing And Transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand RTP, dedicated Transaction ACK channel.
- `(DefaultMaxInflightPacketSize, DefaultMaxWqeSegNum, TpOooThreshold) = (65536, 4096, 131072)`.

## Network Overrides And Observability

- CBFC `384/160`; congestion control and retransmission disabled.
- Task and CBFC traces enabled; Queue, lifecycle, packet, port, congestion-control, and TP-debug traces disabled.

## Execution Record

- Status: success/control; return code 0; 1/1 task completed.
- FCT `822.488591 us`; task throughput `5221.9172 Gbps`.
- Access port1 receives 5466 packets (`4.170227%`); all 24 planes are essentially uniform and no CBFC BLOCK occurs.
- No drop, OOO-window, parser, or incomplete-task error.
