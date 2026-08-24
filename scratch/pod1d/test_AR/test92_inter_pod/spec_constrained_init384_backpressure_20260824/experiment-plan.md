# UB 2.0.1 explicit-value profile with retained InitCredit=384

## Goal

Correct the previous over-interpretation of the specification by retaining the validated pressure-case `CbfcInitCreditCell=384`, while applying only explicit UB 2.0.1 values/ranges.

## Matrix and controls

- `case01_standard_init384`: plane-1 link `224Gbps`.
- `case08_fault_init384`: plane-1 link `112Gbps`.
- One `72 -> 0` 512 MiB URMA_WRITE flow, priority 7, MTP16.
- CBFC: `InitCredit=384`, `ReturnThreshold=160`, `DataGrain=4`, `ControlGrain=1`, `8 Flits/Cell`, `20 Bytes/Flit`.
- RTP: `Inflight=65536`, `MaxWqeSegNum=4096`, `TpOooThreshold=2048`, retransmission disabled.
- Per-packet shortest paths with adaptive routing and dedicated Transaction ACK channel.
- Task and CBFC traces only.

## Criteria

- Selective backpressure requires plane-1 CBFC BLOCK propagation through `1440:1`, zero healthy Access BLOCK, and endpoint-72 BLOCK.
- A no-progress or incomplete fault run remains mechanism evidence but has no valid FCT.
