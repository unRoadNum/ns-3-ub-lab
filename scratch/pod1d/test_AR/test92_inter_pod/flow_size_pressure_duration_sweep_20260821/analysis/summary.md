# test92 flow-size pressure-duration sweep

| flow size | FCT (us) | normalized FCT / 128MiB (us) | slow VOQ (B) | core BLOCKs | core avg blocked ports | core max VOQ (B) | 2760 BLOCKs | 2760 affected/peak-concurrent ports | 2760 blocked total (us) | 2760 max VOQ (B) | 1440:1 BLOCKs | 1440:1 min credit | port1/healthy | pressure progress | status |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 128 MiB | 408.310130 | 408.310130 | 1728098 | 134 | 12.870 | 25044 | 0 | 0/0 | 0.000000 | 4174 | 0 | 144 | 0.999745 | core->2736 | control |
| 256 MiB | 813.967196 | 406.983598 | 1770830 | 380 | 19.546 | 29218 | 5 | 4/2 | 48.511654 | 4174 | 0 | 99 | 0.997835 | 2760-uplink | partially_matched |
| 512 MiB | 1628.049372 | 407.012343 | 1770830 | 853 | 22.445 | 33392 | 12 | 6/2 | 168.339843 | 4174 | 0 | 99 | 0.998599 | 2760-uplink | partially_matched |

## Outcome

- Longer traffic advances pressure beyond the prior core-only boundary to node 2760, but at most 2/36 uplinks are BLOCKed simultaneously; it still does not complete the chain to `1440:1`.
- Access `1440:1` keeps at least 99 credit cells and at most one packet of VOQ, so its downstream ingress never becomes credit-limited.
- Across treatments, core-layer BLOCK duration and queue maxima distinguish sustained pressure from a transient, while node 2760 and `1440:1` provide the decisive propagation evidence.
- Console scans found no drop, buffer-full, out-of-order-window, deadlock, abort, assertion, or parser failure.
- Queue evidence is event-driven (`UB_QUEUE_SAMPLE_INTERVAL_NS=0`); reported values are trace-derived maxima.
- Packet, port, lifecycle, and congestion-control traces were disabled.

## Control comparison

- 256 MiB: FCT is 1.994x the 128 MiB control; core blocked time is 3.028x; 2760 has 5 BLOCK events across 4 ports with peak concurrency 2; pressure stage is `2760-uplink`; port1/healthy is 0.997835.
- 512 MiB: FCT is 3.987x the 128 MiB control; core blocked time is 6.954x; 2760 has 12 BLOCK events across 6 ports with peak concurrency 2; pressure stage is `2760-uplink`; port1/healthy is 0.998599.
