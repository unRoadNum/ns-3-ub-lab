# Experiment Spec: window_64k

## Planning Mode

- `experiment-group`, interaction treatment.

## Goal

- Test whether RTP profile `(65536, 4096, 131072)` pushes selective case08 CBFC pressure to Access `1440:1`.

## Topology And Workload

- Exact case08 topology/routes and one `72 -> 0`, 512 MiB, priority-7 URMA_WRITE task.

## Routing And Transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand RTP, dedicated Transaction ACK channel.
- `DefaultMaxInflightPacketSize=65536`.
- `DefaultMaxWqeSegNum=4096`.
- `TpOooThreshold=131072`; `SelectiveAckBitmapBits=0` remains automatic.

## Network Overrides

- CBFC `384/160`; all non-window settings exactly match the 16K control.

## Observability

- Task, CBFC, Queue, and focused source TP debug enabled.
- Packet, port, lifecycle, and congestion-control traces disabled.

## Execution Record

- Status: success, hypothesis matched; return code 0; 1/1 task completed.
- FCT `1038.556567 us`; observed inflight `63830`.
- Node-2760 peak BLOCK concurrency was `10/36`; `1440:1` BLOCKed 195 times for `328.682463 us` total.
- Port1/healthy packet ratio `0.626942`; zero healthy Access ports BLOCKed; no safety errors.
