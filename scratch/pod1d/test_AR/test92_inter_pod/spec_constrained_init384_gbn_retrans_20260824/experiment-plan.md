# InitCredit=384 GBN-retransmission comparison

## Purpose

Compare timeout-driven GBN with the completed fast-selective-retransmission experiment
under the same 512 MiB `72 -> 0` workload and the same half-rate plane-1 fault.

## Cases

- Standard: plane-1 link `1368:1 <-> 2736:0` at 224 Gbps.
- Fault: the same link at 112 Gbps.
- Adaptive per-packet shortest-path routing; 16 MTP threads.

## Common profile

- CBFC: `InitCredit=384`, `ReturnThreshold=160`, `DataGrain=4`,
  `ControlGrain=1`, `8 flits/cell`, `20 bytes/flit`.
- RTP: `Inflight=65536`, `MaxWqeSegNum=4096`, `TpOooThreshold=2048`.
- Retransmission: `EnableRetrans=true`, `Mode=GBN`,
  `EnableFastRetrans=false`, dynamic RTO starting at 25.6 us.
- Traces: task and CBFC; queue and lifecycle traces off.

## Controlled delta

Relative to `spec_constrained_init384_backpressure_20260824`, the only changed
configuration value is `EnableRetrans: false -> true`. The pre-existing GBN mode and
disabled fast retransmission are retained.
