# InitCredit=384 selective-retransmission comparison

## Purpose

Verify whether selective RTP retransmission closes the permanent OOO holes seen in the
half-rate plane-1 fault while retaining the proven CBFC pressure chain to source node 72.

## Workload

- One `72 -> 0` URMA_WRITE flow, 512 MiB, priority 7.
- Standard: plane-1 link `1368:1 <-> 2736:0` at 224 Gbps.
- Fault: the same link at 112 Gbps.
- Adaptive per-packet shortest-path routing; 16 MTP threads.

## Common profile

- CBFC: `InitCredit=384`, `ReturnThreshold=160`, `DataGrain=4`,
  `ControlGrain=1`, `8 flits/cell`, `20 bytes/flit`.
- RTP: `Inflight=65536`, `MaxWqeSegNum=4096`, `TpOooThreshold=2048`.
- Retransmission: `EnableRetrans=true`, `Mode=SELECTIVE`,
  `EnableFastRetrans=true`, `SelectiveAckBitmapBits=0` (auto-resolves to 1024),
  `EnableSelectiveMarkPsn=false`, dynamic RTO starting at 25.6 us.
- Traces: task and CBFC only; queue and lifecycle traces off.

## Controlled delta

Relative to `spec_constrained_init384_backpressure_20260824`, only these RTP controls change:

- `EnableRetrans`: `false -> true`
- `RetransmissionMode`: `GBN -> SELECTIVE`
- `EnableFastRetrans`: `false -> true`
