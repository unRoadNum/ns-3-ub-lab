# InitCredit=384 with UB 2.0.1 explicit values

## Outcome

Restoring `CbfcInitCreditCell=384` restores selective CBFC backpressure to source `72`, even with specification-default `ControlGrain=1` and specification-bounded `TpOooThreshold=2048`. The fault flow still cannot complete because the OOO/ACK stall eventually fills the 65536-packet RTP send window.

| case | status | FCT | Access packets | port1 share | port1/healthy | port1 min credit | port1 BLOCK | healthy Access BLOCK | endpoint72 BLOCK |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| standard | success | 822.696061 us | 131072 | 4.168701% | 1.000510 | 143 | 0 | 0 | 1 |
| case8 fault | incomplete | n/a | 68352 | 3.133778% | 0.744087 | 6 | 89 | 0 | 2082 |

## Fault pressure timeline

1. Plane-1 core-to-lower links first block at `36.925138 us`: all 36 observed ports block, 256 events.
2. Source lower node 2760 first blocks at `157.975464 us`: 33/36 uplinks block, 84 events.
3. Source Access `1440:1` first blocks at `213.722510 us`: 89 events, `118.835877 us` cumulative blocked time, minimum credit 6 cells (less than the 27 cells required by the next data packet).
4. Endpoint 72 first blocks at `216.436717 us`: 2082 events.
5. Healthy source Access ports 2-24 have zero BLOCK and retain at least 141 cells.

The monotonic downstream-to-upstream first-BLOCK times prove that pressure reaches `72`. Adaptive routing reacts: port1 carries only `2142` packets versus a healthy-port mean of `2878.696`, which is `25.5913%` lower.

## Remaining completion failure

- Source sends `68352` packets (`4272` 64 KiB WQE segments).
- Receiver completes only `2816` contiguous packets (`176` WQE segments).
- `68352 - 2816 = 65536`, exactly the RTP inflight limit.
- With `TpOooThreshold=2048` and retransmission disabled, cumulative ACK cannot recover after the path-skew hole; the run reaches the 10 ms no-progress timeout.

## Conclusion

`InitCredit=384` is sufficient to restore the desired CBFC/AR mechanism. `ControlGrain=1` does not prevent backpressure. The remaining incompatibility is independent: a 2048-packet OOO window cannot complete this 24-path, half-rate-plane workload with retransmission disabled and a 65536-packet sender window.
