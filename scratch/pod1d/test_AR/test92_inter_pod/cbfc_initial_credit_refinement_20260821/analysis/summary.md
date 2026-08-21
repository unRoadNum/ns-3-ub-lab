# test92 CBFC initial-credit refinement

| case | initial credit | FCT (us) | vs 384/160 | port1 packets | healthy mean | ratio | port1 blocks | blocked access ports | access blocks | core->2736 blocks | 2760 uplink blocks | endpoint72 blocks | slow-hop blocks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| current_384_160 | 384 | 408.627015 | +0.000% | 1362 | 1365.478 | 0.997453 | 0 | n/a | 0 | n/a | n/a | 0 | 0 |
| credit_288_160 | 288 | 412.063615 | +0.841% | 1372 | 1365.043 | 1.005096 | 0 | n/a | 0 | n/a | n/a | 20 | 0 |
| credit_256_160 | 256 | 409.044641 | +0.102% | 1366 | 1365.304 | 1.000510 | 0 | 0 | 0 | 0 | 0 | 60 | 0 |
| credit_240_160 | 240 | 401.432752 | -1.761% | 1340 | 1366.435 | 0.980654 | 0 | 1 | 1 | 3 | 0 | 73 | 0 |
| credit_240_160_repeat2 | 240 | 401.432752 | -1.761% | 1340 | 1366.435 | 0.980654 | 0 | 1 | 1 | 3 | 0 | 73 | 0 |
| credit_224_160 | 224 | 405.723284 | -0.711% | 1356 | 1365.739 | 0.992869 | 37 | 24 | 966 | 5 | 0 | 3353 | 172 |
| credit_208_160 | 208 | 406.876951 | -0.428% | 1356 | 1365.739 | 0.992869 | 64 | 24 | 1459 | 22 | 0 | 5633 | 269 |
| credit_192_160 | 192 | 423.238261 | +3.576% | 1398 | 1363.913 | 1.024992 | 111 | 24 | 2293 | 29 | 4 | 6316 | 283 |

## Classification

- `credit_256_160`: `mismatched`; port1 ratio `1.000510`, FCT `409.044641 us`, port1 first block `- us`.
- `credit_240_160`: `timing_improved_mechanism_mismatched`; port1 ratio `0.980654`, FCT `401.432752 us`, port1 first block `- us`.
- `credit_240_160_repeat2`: `timing_improved_mechanism_mismatched`; port1 ratio `0.980654`, FCT `401.432752 us`, port1 first block `- us`.
- `credit_224_160`: `timing_improved_mechanism_mismatched`; port1 ratio `0.992869`, FCT `405.723284 us`, port1 first block `6.493012 us`.
- `credit_208_160`: `timing_improved_mechanism_mismatched`; port1 ratio `0.992869`, FCT `406.876951 us`, port1 first block `1.955324 us`.
- `credit_192_160`: `mismatched`; port1 ratio `1.024992`, FCT `423.238261 us`, port1 first block `4.964245 us`.

## Outcome

- `240/160` is the timing optimum in this sweep and reproduces exactly in a standalone second run: 401.432752 us, 1.761% below the 384/160 control.
- The requested backpressure mechanism is still falsified: at 240, source Access port 1 never BLOCKs and source lower node 2760 has zero core-facing BLOCKs; the one Access BLOCK occurs on another port.
- At 224 and 208 all 24 source-Access ports BLOCK, so the tighter window produces global throttling rather than slow-plane-selective pressure.
- At 192 the endpoint is blocked for 186.968 us, port1 receives 2.499% more packets than the healthy mean, and FCT becomes 3.576% worse than control.

- Port counts are derived from CBFC `CONSUME priority:7 deltaCredits:-27` events at Access 1440.
- `core->2736` aggregates core nodes 3192..3195 ports 0..8; `2760 uplink` aggregates source lower node 2760 ports 72..107.
- Queue/port/packet/lifecycle traces were intentionally disabled; raw Task and CBFC traces are retained.
