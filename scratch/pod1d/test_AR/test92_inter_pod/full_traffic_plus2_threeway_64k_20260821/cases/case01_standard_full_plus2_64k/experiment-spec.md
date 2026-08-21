# Experiment Spec: case01_standard_full_plus2_64k

## Planning Mode

- `experiment-group`, control.

## Goal

- Measure all 146 flow FCTs on the standard topology with the current CBFC profile.

## Topology And Workload

- Standard topology; `1368:1 <-> 2736:0` remains `224Gbps`.
- 72 bidirectional `i <-> i+72` pairs plus `144 -> 0` and `72 -> 144`; every flow is 128 MiB URMA_WRITE, priority 7, delay 10 ns, phase 0.

## Routing, Transport, And Network

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand RTP, dedicated Transaction ACK channel.
- `(DefaultMaxInflightPacketSize, DefaultMaxWqeSegNum, TpOooThreshold) = (65536,4096,131072)`.
- CBFC `(InitCredit, ReturnThreshold, DataGrain, ControlGrain) = (384,160,4,32)`; congestion control and retransmission disabled.

## Observability

- Task and CBFC traces enabled; Queue, lifecycle, packet, port, congestion-control, and TP-debug traces disabled.

## Prediction And Falsification

- Prediction: lowest tail FCT of the three groups.
- Falsification: p99 or maximum FCT is worse than both case8 groups.

## Execution Record

- Status: success/control; return code 0; 146/146 tasks completed.
- Wall-clock run `185.135832 s`; total `190.619344 s`; Task+CBFC runlog `7.9 GiB`.
- All-flow FCT: mean `291.247375 us`, median `310.046406 us`, p95 `335.371152 us`, p99 `439.053439 us`, maximum `535.414196 us`.
- Key FCTs: `0 -> 72` `284.184167 us`; `72 -> 0` `535.414196 us`; `144 -> 0` `287.421191 us`; `72 -> 144` `522.616777 us`.
- No safety-error or incomplete-task signature.
