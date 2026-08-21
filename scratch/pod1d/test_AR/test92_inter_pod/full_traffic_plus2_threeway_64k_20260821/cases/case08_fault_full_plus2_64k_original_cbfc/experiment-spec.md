# Experiment Spec: case08_fault_full_plus2_64k_original_cbfc

## Planning Mode

- `experiment-group`, CBFC-profile interaction treatment.

## Goal

- Measure all 146 flow FCTs on case8 with the repository-original CBFC profile.

## Topology And Workload

- Topology is identical to `case08_fault_full_plus2_64k`; `1368:1 <-> 2736:0` is `112Gbps`.
- 72 bidirectional `i <-> i+72` pairs plus `144 -> 0` and `72 -> 144`; every flow is 128 MiB URMA_WRITE, priority 7, delay 10 ns, phase 0.

## Routing, Transport, And Network

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand RTP, dedicated Transaction ACK channel.
- `(DefaultMaxInflightPacketSize, DefaultMaxWqeSegNum, TpOooThreshold) = (65536,4096,131072)`.
- Repository-original CBFC `(InitCredit, ReturnThreshold, DataGrain, ControlGrain) = (6553,1024,4,32)`; congestion control and retransmission disabled.

## Observability

- Task and CBFC traces enabled; Queue, lifecycle, packet, port, congestion-control, and TP-debug traces disabled.

## Prediction And Falsification

- Prediction: p99 and maximum FCT do not improve relative to current-CBFC case8.
- Falsification: both p99 and maximum FCT improve without incomplete tasks or safety errors.

## Execution Record

- Status: success/matched-tail; return code 0; 146/146 tasks completed.
- Wall-clock run `182.917409 s`; total `188.357414 s`; Task+CBFC runlog `8.1 GiB`.
- All-flow FCT: mean `230.167121 us`, median `218.149093 us`, p95 `218.308084 us`, p99 `714.936896 us`, maximum `799.291843 us`.
- Mean is `32.316544%` below current-CBFC case8, but p99 is `187.439948 us` higher and maximum is `153.915956 us` higher.
- Only `0 -> 72`, `72 -> 0`, and `144 -> 0` are slower than current-CBFC case8; the other 143 flows are faster.
- Key FCTs: `0 -> 72` `670.427520 us`; `72 -> 0` `799.291843 us`; `144 -> 0` `751.353658 us`; `72 -> 144` `406.803822 us`.
- No safety-error or incomplete-task signature.
