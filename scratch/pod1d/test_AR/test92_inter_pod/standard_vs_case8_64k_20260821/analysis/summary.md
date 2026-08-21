# test92 64K standard versus case8

| case | link 1368:1-2736:0 | FCT (us) | throughput (Gbps) | port1 packets | port1 share | port1/other mean | port1 BLOCKs | healthy Access blocked | 2760 BLOCK affected/peak | status |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| case01_standard_64k | 224 Gbps | 822.488591 | 5221.9172 | 5466 | 4.170227% | 1.000892 | 0 | 0 | 0/0 | control |
| case08_fault_64k | 112 Gbps | 1038.556567 | 4135.5160 | 3478 | 2.653503% | 0.626942 | 195 | 0 | 36/10 | matched |

## Comparison

- Classification: `matched`.
- Case8 minus standard FCT: `216.067976 us` (`26.270027%`).
- Case8 versus standard throughput: `-20.804642%`.
- Case8 minus standard port1 packets: `-1988`; port1 share changes by `-1.516724` percentage points.
- FCT is measured from task statistics; packet assignment and CBFC state are trace-derived.
- Queue, lifecycle, packet, port, congestion-control, and TP-debug traces were disabled.
- Console scans found no drop, buffer-full, OOO-window, deadlock, abort, assertion, parser failure, or incomplete-task signature.
