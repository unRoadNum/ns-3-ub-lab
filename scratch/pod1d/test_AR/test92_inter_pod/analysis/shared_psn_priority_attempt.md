# test92 intermediate result: shared-PSN priority queue

This run used 16 MTP threads and a logical Transaction ACK priority queue inside
the existing RTP transport.  It completed successfully, but the queue retained
the parent transport's PSN ordering, so Transaction ACKs could not jump data
segments whose PSNs had already been reserved.

| task | direction | completion (us) | throughput (Gbps) |
| ---: | --- | ---: | ---: |
| 0 | 0 -> 72 | 413.203629 | 2598.6408 |
| 1 | 72 -> 0 | 413.541481 | 2596.5177 |
| 2 | 1 -> 73 | 219.150962 | 4899.7769 |
| 3 | 73 -> 1 | 219.272704 | 4897.0564 |

Packet evidence:

- Task 0 data still arrived by 209.615 us, but its last one-byte Transaction
  ACK did not send until 410.575 us and arrived at 412.592 us.
- Task 1 data sent through 410.542 us and arrived by 413.203 us; it still had
  63 sender gaps over 1 us.
- The task-1 slow lane at switch 1368 carried 1376 packets, with 5.547 us mean
  and 17.099 us maximum end-to-end packet delay.

Conclusion: priority within a shared reliable PSN stream is not an independent
channel.  This result motivated the dedicated Transaction ACK TP used by the
next run.
