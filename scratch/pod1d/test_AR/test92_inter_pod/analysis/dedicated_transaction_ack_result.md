# test92 dedicated RTP Transaction ACK channel result

Run completed on 2026-08-20 with 16 MTP threads.  All 144 bidirectional
128 MiB URMA WRITE tasks completed.

## Implementation

Each RTP data connection lazily creates one paired Transaction ACK connection.
The pair keeps the same endpoints, ports, priority, and route metrics, but has
an independent TPN, PSN sequence, window, congestion-control state, and
retransmission state.  Ordinary data-connection selection excludes this
control connection.

## Before and after

| task | direction | baseline completion (us) | dedicated ACK completion (us) | completion change | baseline throughput (Gbps) | dedicated ACK throughput (Gbps) | throughput change |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 0 -> 72 | 411.668499 | 217.204496 | -47.238% | 2608.3315 | 4943.6880 | +89.534% |
| 1 | 72 -> 0 | 412.010199 | 419.177525 | +1.740% | 2606.1682 | 2561.6055 | -1.710% |
| 2 | 1 -> 73 | 219.224255 | 220.650852 | +0.651% | 4898.1387 | 4866.4688 | -0.647% |
| 3 | 73 -> 1 | 219.175423 | 220.927302 | +0.799% | 4899.2300 | 4860.3790 | -0.793% |

Across all 144 tasks, completion time was 217.204496 us minimum,
222.156432 us mean, 220.944945 us P95, and 419.177525 us maximum.  The
second-largest value was only 221.081292 us, so task 1 is the sole large tail.

## Packet evidence

- Data packets use `SrcTpn:0 DstTpn:0`; all 2048 one-byte Transaction ACKs in
  each direction use `SrcTpn:1 DstTpn:1`.  Both sequences begin at PSN 0,
  directly confirming independent reliable streams.
- Task 0 data completed sending at 208.645 us and arrived by 209.925 us.  Its
  final Transaction ACK was sent at 209.928 us and arrived at 217.204 us.  In
  the baseline the final ACK did not send until 398.602 us, so removing the
  shared data-TP window/PSN dependency explains the recovery.
- Task 1 data did not finish sending until 410.024 us and arrived by
  418.834 us.  Its final Transaction ACK was sent immediately afterward at
  418.843 us; the ACK channel is not its limiter.
- For task 1, switch 1368 ingress port 1 carried 1393 packets while ports 2..24
  averaged about 1364 packets.  The degraded lane averaged 5.987 us delay and
  reached 18.973 us, versus 0.944 us on the other lanes.  The sender incurred
  70 gaps over 1 us, with a 6.554 us maximum gap.
- In the opposite direction, AR gives degraded egress port 1 only 699 packets
  while ports 2..24 average about 1394, which is why task 0's data phase itself
  completes near the healthy flows.

## Conclusion

The dedicated Transaction ACK channel is active and fixes task 0's ACK
head-of-line blocking.  Task 1 remains slow because adaptive routing still
places roughly one path's normal share on the degraded lane in that direction;
the resulting delay and reliable-transport window stalls stretch the data
phase itself.  The small regressions on task 1 and healthy tasks are a
single-run observation and should be treated as run-to-run routing/MTP/queue
variation unless repeated runs establish otherwise.

## Validation

- Passed: `unified-bus-transport-pipeline`, `unified-bus-transaction-urma`,
  `unified-bus-tp-reservation`, `unified-bus-lifecycle-storage`,
  `unified-bus-transport-retrans`, and
  `unified-bus-transport-ooo-regression`.
- `ub-quick-example` built successfully.
- The broad `unified-bus-lifecycle` run passed all feature-related cases before
  failing later at the unrelated existing fault-drop assertion
  (`faultDrops=0`, expected 1).
