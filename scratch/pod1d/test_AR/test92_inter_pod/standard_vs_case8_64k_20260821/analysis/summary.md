# test92 64K standard/current-CBFC/original-CBFC comparison

| case | link 1368:1-2736:0 | CBFC init/threshold | FCT (us) | throughput (Gbps) | port1 packets | port1 share | port1/other mean | port1 BLOCKs | pressure reached 1440:1 | 2760 BLOCK affected/peak |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| case01_standard_64k | 224 Gbps | 384/160 | 822.488591 | 5221.9172 | 5466 | 4.170227% | 1.000892 | 0 | False | 0/0 |
| case08_fault_64k | 112 Gbps | 384/160 | 1038.556567 | 4135.5160 | 3478 | 2.653503% | 0.626942 | 195 | True | 36/10 |
| case08_fault_64k_original_cbfc | 112 Gbps | 6553/1024 | 1628.043946 | 2638.1151 | 5454 | 4.161072% | 0.998599 | 0 | False | 0/0 |

## Current CBFC case8 versus standard

- Classification: `matched`.
- FCT delta: `216.067976 us` (`26.270027%`).
- Throughput delta: `-20.804642%`.
- Port1 packet delta: `-1988`; share delta `-1.516724` percentage points.

## Original CBFC comparisons

- Prediction classification versus current case8: `matched`.
- Versus current case8, FCT delta: `589.487379 us` (`56.760257%`).
- Versus current case8, throughput delta: `-36.208321%`.
- Versus current case8, port1 packet delta: `1976`; share delta `1.507568` percentage points.
- Versus standard, FCT delta: `805.555355 us` (`97.941219%`).

## Evidence scope

- FCT is measured from task statistics; packet assignment and CBFC state are trace-derived.
- Queue, lifecycle, packet, port, congestion-control, and TP-debug traces were disabled.
- Console scans found no drop, buffer-full, OOO-window, deadlock, abort, assertion, parser failure, or incomplete-task signature.
