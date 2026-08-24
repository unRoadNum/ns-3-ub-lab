# UB 2.0.1 constrained backpressure experiment

## Goal

Test whether the previously validated `72 -> 0` backpressure chain still reaches source Access `1440:1` after applying UB Base Specification 2.0.1 values wherever the specification fixes a value or allowed range.

## Matrix

- `case01_standard_spec`: standard `1368:1 <-> 2736:0` link at `224Gbps`.
- `case08_fault_spec`: only `1368:1 <-> 2736:0` is reduced to `112Gbps`.
- Both cases use one `72 -> 0` 512 MiB URMA_WRITE flow, priority 7, delay 10 ns.

## Profile

- Specification-constrained CBFC: `FlitLen=20`, `FlitsPerCell=8`, `InitCredit=6553`, `DataGrain=4`, `ControlGrain=1`.
- Application-selected CBFC threshold retained from the validated pressure case: `CbfcCtrlCrdRtrThldCell=160`.
- Simulator/RTP values not fixed by the specification retained from the validated pressure case: `DefaultMaxInflightPacketSize=65536`, `DefaultMaxWqeSegNum=4096`.
- RTP OOO window uses the largest value listed by UB 2.0.1: `TpOooThreshold=2048`.
- Per-packet shortest paths with adaptive selection, dedicated Transaction ACK channel, retransmission and congestion control disabled.
- Task and CBFC traces only; MTP 16 threads per case.

## Mechanism criterion

Backpressure reaches `72` selectively when the fault case records all of the following:

1. CBFC BLOCK events propagate through plane 1 to `1440:1`.
2. `1440:1` reaches insufficient/zero credit and blocks.
3. Healthy Access ports remain unblocked so adaptive routing can divert packets.
4. Endpoint 72 observes upstream blocking.

Any OOO-window, drop, incomplete-task, assertion, or fatal signature makes the comparison inconclusive.
