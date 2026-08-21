# Experiment Spec: case08_fault_64k

## Planning Mode

- `experiment-group`, treatment.

## Goal

- Measure the case8 `72 -> 0` 512 MiB flow with the validated 64K RTP window.

## Topology And Workload

- Canonical case8 topology from test90; only `1368:1 <-> 2736:0` is reduced from `224Gbps` to `112Gbps`.
- One `72 -> 0`, 536870912-byte, priority-7 URMA_WRITE task.

## Routing And Transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand RTP, dedicated Transaction ACK channel.
- `(DefaultMaxInflightPacketSize, DefaultMaxWqeSegNum, TpOooThreshold) = (65536, 4096, 131072)`.

## Network Overrides And Observability

- CBFC `384/160`; congestion control and retransmission disabled.
- Task and CBFC traces enabled; Queue, lifecycle, packet, port, congestion-control, and TP-debug traces disabled.

## Execution Record

- Status: success/matched; return code 0; 1/1 task completed.
- FCT `1038.556567 us`; task throughput `4135.5160 Gbps`.
- Access port1 receives 3478 packets (`2.653503%`), BLOCKs 195 times for `328.682463 us`, and is the only blocked Access plane.
- Source-lower `2760` sees 204 BLOCK events across all 36 uplinks with peak concurrency 10; endpoint72 sees 4057 BLOCK events.
- No drop, OOO-window, parser, or incomplete-task error.
