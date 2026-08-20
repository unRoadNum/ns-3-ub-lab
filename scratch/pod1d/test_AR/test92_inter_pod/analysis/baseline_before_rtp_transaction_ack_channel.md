# test92 baseline before RTP Transaction ACK control channel

Run completed on 2026-08-20 with 16 MTP threads and the same case inputs used
for the post-change rerun.

## Task metrics

| task | direction | completion (us) | throughput (Gbps) |
| ---: | --- | ---: | ---: |
| 0 | 0 -> 72 | 411.668499 | 2608.3315 |
| 1 | 72 -> 0 | 412.010199 | 2606.1682 |
| 2 | 1 -> 73 | 219.224255 | 4898.1387 |
| 3 | 73 -> 1 | 219.175423 | 4899.2300 |

## Packet-trace metrics

- Task 0 4 KiB data: sent by 208.476 us and fully arrived by 209.846 us.
- Task 0 4 KiB path share at switch 1368: slow port 1 carried 699
  packets; ports 2..24 averaged 1394.3 packets.
- Task 0 generated 2048 one-byte Transaction ACK responses on node 72;
  the last was sent at 398.602 us and arrived at 411.364 us.
- Task 1 4 KiB data: send span 408.831 us and last arrival 411.668 us.
- Task 1 4 KiB path share into switch 1368: slow port 1 carried 1366
  packets; ports 2..24 averaged 1365.3 packets.
- Task 1 slow-lane packet delay averaged 5.530 us and reached 19.410 us;
  normal-lane delay was about 0.944 us.
- Task 1 had 62 sender gaps over 1 us while the RTP in-flight window was
  approximately 1000 packets full.
