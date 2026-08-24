# InitCredit=384 with timeout-driven GBN

## Outcome

Both the standard and the half-rate plane-1 fault complete. GBN therefore repairs the
permanent OOO hole that caused the retransmission-disabled fault to stop at 65536
outstanding packets.

| mode/case | FCT | throughput | data transmissions | retransmissions | retrans overhead |
| --- | ---: | ---: | ---: | ---: | ---: |
| no retrans / standard | 822.696061 us | 5220.6003 Gbps | 131072 | 0 | 0% |
| no retrans / fault | incomplete | n/a | 68352 | 0 | n/a |
| fast selective / standard | 1482.788571 us | 2896.5473 Gbps | 237309 | 106237 | 81.0524% |
| fast selective / fault | 3228.514111 us | 1330.3232 Gbps | 469843 | 338771 | 258.4618% |
| timeout GBN / standard | 822.696061 us | 5220.6003 Gbps | 131072 | 0 | 0% |
| timeout GBN / fault | 3089.581566 us | 1390.1453 Gbps | 458276 | 327204 | 249.6368% |

## Comparison with fast selective retransmission

- GBN standard FCT is `44.5170%` lower because its RTO never fires in the healthy case;
  the result exactly matches the retransmission-disabled standard.
- GBN fault FCT is `4.3033%` lower than fast selective retransmission.
- GBN fault sends 11567 fewer total packets (`2.4619%`) and 11567 fewer retransmissions
  (`3.4144%`).
- GBN fault is still `3.755435x` its own standard because its timeout recovery replays
  the complete unacknowledged suffix rather than only a confirmed permanent hole.

This is a workload-specific reversal of the usual efficiency expectation. With 24-way
per-packet adaptive routing, temporary PSN holes are frequent. Fast selective mode reacts
to the first TPSACK hole report and creates many false-positive retransmissions. Timeout
GBN waits 25.6 us before recovery, so transient holes can close naturally. Once a real
permanent hole exists, however, GBN retransmits a much broader range.

## CBFC and AR

The GBN fault still propagates selective pressure upstream:

1. Core-to-slow-lower links first block at `36.925138 us`; all 36 ports block with peak
   concurrency 36.
2. Source lower node 2760 first blocks at `172.261756 us`; all 36 uplinks block with peak
   concurrency 13.
3. Source Access `1440:1` first blocks at `192.976997 us`, reaches zero credit, records
   1213 BLOCK events, and spends `1458.733942 us` blocked in total.
4. Healthy Access ports 2-24 never block and retain at least 118 credits.

AR sends 10576 packets through port 1 versus a healthy-port mean of 19465.217, so the bad
plane receives only `54.3328%` of healthy-plane traffic.

## Conclusion

For the current implementation and workload, timeout-driven GBN is better than immediate
fast selective retransmission: it preserves the healthy baseline and improves fault FCT
by 4.3%. It still generates 327204 retransmissions in the fault, so the real optimization
target remains reliable loss confirmation combined with sparse retransmission.
