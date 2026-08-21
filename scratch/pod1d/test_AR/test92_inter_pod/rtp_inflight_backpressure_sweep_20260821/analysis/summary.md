# test92 RTP inflight backpressure sweep

| case | inflight | observed max | FCT (us) | vs control | slow VOQ (B) | core blocks | 2760 uplink blocks | 1440:1 blocks | blocked Access ports | port1/healthy | pressure progress | status |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| inflight_1000 | 1000 | 1000 | 408.627015 | +0.000% | 129394 | 0 | 0 | 0 | 0 | 0.997453 | none | control |
| inflight_4000 | 4000 | 4000 | 405.323703 | -0.808% | 484308 | 0 | 0 | 0 | 0 | 0.992105 | slow-VOQ-only | partially_matched |
| inflight_8000 | 8000 | 8000 | 407.989489 | -0.156% | 1056270 | 18 | 0 | 0 | 0 | 0.998981 | core->2736 | partially_matched |
| inflight_16000 | 16000 | 15998 | 408.310130 | -0.078% | 1728098 | 134 | 0 | 0 | 0 | 0.999745 | core->2736 | partially_matched |

## Outcome

- Increasing inflight works as intended at the transport and queue layers: observed inflight reaches 1000/4000/8000 and 15998, while slow-plane VOQ rises from 129394 B to 1728098 B.
- At 8000, CBFC reaches 12 of the 36 core-to-2736 ports (18 BLOCK events). At 16000, all 36 ports block (134 events).
- Pressure stops there: node 2760's 36 core-facing uplinks have zero BLOCK, and Access 1440:1 has zero BLOCK in every case.
- At 16000, the maximum VOQ on one core-to-2736 port is 25044 B, while node 2760 uplinks and 1440:1 remain at 4174 B; the fanout never builds the next upstream queue deeply enough to exhaust credit.
- Consequently ADAPTIVE receives no persistent local signal at 1440:1; at inflight 16000, port1 still carries 99.975% of the healthy-port mean.
- The final claim is rejected for inflight-only tuning. The 16000 case has no inflight-limit events and peaks at 15998 because the fixed 1000-WQE queue and 64KiB segments provide about 16000 4KiB data packets of runway.

- `pressure_reached_1440_port1` requires BLOCK evidence at core-to-2736, source-lower uplink, and Access 1440:1 stages; the half-rate output itself may build VOQ without exhausting its downstream ingress credit.
- Queue evidence is event-driven (`UB_QUEUE_SAMPLE_INTERVAL_NS=0`); reported values are trace-derived maxima.
- Packet, port, lifecycle, and congestion-control traces were disabled.
