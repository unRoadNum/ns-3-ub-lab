# UB 2.0.1 constrained backpressure run ledger

## Status

| case | status | return code | observation |
| --- | --- | ---: | --- |
| case01_standard_spec | success | 0 | 1/1 task; FCT 822.229248 us; zero network CBFC BLOCK |
| case08_fault_spec | incomplete | 1 | no-progress timeout; 0/1 task; zero network CBFC BLOCK |

## Notes

- Previous validated-pressure inputs were copied into a new package; historical cases are unchanged.
- The only network-attribute changes from the validated-pressure profile are `CbfcInitCreditCell: 384 -> 6553`, `CbfcRetCellGrainControlPacket: 32 -> 1`, and `TpOooThreshold: 131072 -> 2048`.
- Build completed successfully; CMake regenerated after a glob change and Ninja reported no compilation work.
- Both 16-thread cases launched concurrently at 2026-08-24 14:21:29+08:00.
- Standard completed at 14:21:52; run time 22.781409 s, total 23.471093 s.
- Fault stopped at 14:21:45 after a 10 ms no-progress timeout; run time 15.709498 s, total 16.534782 s.
- Fault accounting closes exactly at the RTP window: `68352 sent - 2816 contiguous received = 65536 inflight`.
- Fault `1440:1` minimum credit is 6314 with zero BLOCK; no CBFC BLOCK appears anywhere in the network.
