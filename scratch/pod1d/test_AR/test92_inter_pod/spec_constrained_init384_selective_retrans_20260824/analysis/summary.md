# InitCredit=384 with fast selective retransmission

## Outcome

Selective RTP retransmission restores liveness: both the 224 Gbps standard case and the
112 Gbps plane-1 fault case complete. The fault no longer stops at exactly 65536
outstanding packets.

| case | FCT | throughput | data transmissions | retransmissions | retrans overhead | port1/healthy | `1440:1` BLOCK |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| standard | 1482.788571 us | 2896.5473 Gbps | 237309 | 106237 | 81.0524% | 1.000224 | 0 |
| case8 fault | 3228.514111 us | 1330.3232 Gbps | 469843 | 338771 | 258.4618% | 0.547076 | 1445 |

The fault FCT is `2.177326x` the selective-retransmission standard. Relative to the
same standard topology with retransmission disabled (`822.696061 us`), merely enabling
fast selective retransmission increases standard FCT by `80.2353%`.

## CBFC and AR

The selective pressure chain remains intact in the fault case:

1. Core-to-slow-lower links first block at `42.538941 us`; all 36 ports block and peak
   concurrency reaches 36.
2. Source lower node 2760 uplinks first block at `140.347761 us`; all 36 ports block and
   peak concurrency reaches 12.
3. Source Access `1440:1` first blocks at `199.181642 us`; it records 1445 BLOCK events,
   reaches zero credit, and spends `1514.090137 us` blocked in total.
4. Healthy Access ports 2-24 never block and retain at least 118 credits.

AR therefore further suppresses the bad plane: port 1 carries 10916 transmissions,
only `54.7076%` of the healthy-port mean of 19953.348.

## Why completion is expensive

There are 131072 original 4 KiB data packets. Because this workload uses per-packet
adaptive routing across 24 paths, temporary PSN holes are normal even in the standard
topology. A TPSACK reports every currently empty bit below its maximum received PSN as
missing. With `EnableFastRetrans=true`, the sender immediately queues those reported
holes for retransmission before the slower original packets have necessarily arrived.

That behavior repairs permanent OOO-window losses, but it also converts ordinary path
skew into many spurious retransmissions. The standard case sends 106237 extras and the
fault sends 338771 extras. The fault's additional retransmission load strengthens CBFC
pressure but dominates its FCT.

## Conclusion

The experiment proves that selective retransmission solves the incomplete-flow problem,
and that CBFC still reaches node 72. This exact fast-retransmission profile should not be
treated as performance-optimal. A practical follow-up should add loss confirmation
(for example delayed/duplicate TPSACK thresholding) before fast retransmission, instead
of retransmitting on the first transient hole report.
