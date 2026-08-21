# Experiment Spec: case08_fault_full_plus2_64k

## Planning Mode

- `experiment-group`, topology-fault treatment.

## Goal

- Measure all 146 flow FCTs on case8 with the current CBFC profile.

## Topology And Workload

- Case8 topology; only `1368:1 <-> 2736:0` is reduced from `224Gbps` to `112Gbps`.
- 72 bidirectional `i <-> i+72` pairs plus `144 -> 0` and `72 -> 144`; every flow is 128 MiB URMA_WRITE, priority 7, delay 10 ns, phase 0.

## Routing, Transport, And Network

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand RTP, dedicated Transaction ACK channel.
- `(DefaultMaxInflightPacketSize, DefaultMaxWqeSegNum, TpOooThreshold) = (65536,4096,131072)`.
- CBFC `(InitCredit, ReturnThreshold, DataGrain, ControlGrain) = (384,160,4,32)`; congestion control and retransmission disabled.

## Observability

- Task and CBFC traces enabled; Queue, lifecycle, packet, port, congestion-control, and TP-debug traces disabled.

## Prediction And Falsification

- Prediction: p99 or maximum FCT rises relative to standard, with partial mitigation from pressure-aware AR.
- Falsification: neither p99 nor maximum FCT rises.

## Execution Record

- Status: success/matched; return code 0; 146/146 tasks completed.
- Wall-clock run `195.533747 s`; total `200.849839 s`; Task+CBFC runlog `8.1 GiB`.
- All-flow FCT: mean `340.064079 us`, median `361.133500 us`, p95 `365.392905 us`, p99 `527.496948 us`, maximum `645.375887 us`.
- Mean is `16.761251%` above standard; 130/146 flows are slower than standard.
- Key FCTs: `0 -> 72` `429.790783 us`; `72 -> 0` `645.375887 us`; `144 -> 0` `528.362710 us`; `72 -> 144` `526.438795 us`.
- No safety-error or incomplete-task signature.
