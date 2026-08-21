# Experiment Spec: window_32k

## Planning Mode

- `experiment-group`, interaction treatment.

## Goal

- Test whether RTP profile `(32768, 2048, 65536)` pushes selective case08 CBFC pressure to Access `1440:1`.

## Topology And Workload

- Exact case08 topology/routes and one `72 -> 0`, 512 MiB, priority-7 URMA_WRITE task.

## Routing And Transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand RTP, dedicated Transaction ACK channel.
- `DefaultMaxInflightPacketSize=32768`.
- `DefaultMaxWqeSegNum=2048`.
- `TpOooThreshold=65536`; `SelectiveAckBitmapBits=0` remains automatic.

## Network Overrides

- CBFC `384/160`; all non-window settings exactly match the 16K control.

## Observability

- Task, CBFC, Queue, and focused source TP debug enabled.
- Packet, port, lifecycle, and congestion-control traces disabled.

## Execution Record

- Status: success, hypothesis matched; return code 0; 1/1 task completed.
- FCT `1344.412370 us`; observed inflight `32768`.
- Node-2760 peak BLOCK concurrency rose to `10/36`; `1440:1` BLOCKed 99 times for `170.105689 us` total.
- Port1/healthy packet ratio `0.818281`; zero healthy Access ports BLOCKed; no safety errors.
