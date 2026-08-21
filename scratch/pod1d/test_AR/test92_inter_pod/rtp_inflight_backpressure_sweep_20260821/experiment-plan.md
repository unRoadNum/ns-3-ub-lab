# test92: RTP inflight-driven CBFC backpressure sweep

## Planning Mode

- `experiment-group`

## Claim

Increasing the RTP per-channel inflight window lets the case08 half-rate plane build enough VOQ to exhaust per-hop CBFC credit, propagate pressure through the core and source lower switch to Access `1440:1`, and give `ADAPTIVE` routing a path-specific signal that reduces plane-1 packet assignment.

## Simulator Boundary

- This experiment measures OpenUSim queue occupancy, CBFC BLOCK/RESUME events, adaptive branch assignment, and task completion. It does not claim physical-device timing.

## Control And Treatments

- Control: `inflight_1000`, the current `DefaultMaxInflightPacketSize=1000` behavior.
- Treatments: `inflight_4000`, `inflight_8000`, and `inflight_16000`.
- Only `ns3::UbTransportChannel::DefaultMaxInflightPacketSize` changes.
- `16000` is the upper bound because the fixed RTP receiver `TpOooThreshold` is `16384`; the sweep does not cross that receiver-window boundary.
- Fixed controls: exact case08 topology/routes, half-rate `1368:1 <-> 2736:0` link, one `72 -> 0` 128 MiB URMA_WRITE task, priority 7, dedicated RTP Transaction ACK transport, `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand TP, CBFC `384/160`, return grains `4/32`, disabled congestion control/retransmission, MTP16, and identical trace posture.

## Prediction And Falsification

- Prediction: higher inflight increases the maximum VOQ at `2736:0`; at a sufficiently large window, CBFC BLOCK events appear in order along `2736:0 -> cores 3192..3195 toward 2736 -> node 2760 uplinks -> 1440:1`.
- Mechanism success: every stage of that pressure chain BLOCKs, `1440:1` BLOCKs, and its packet count falls to at most 95% of the healthy-port mean.
- Partial success: pressure reaches `1440:1`, but all 24 Access ports block similarly or port1 remains above 95% of the healthy mean.
- Falsification: even at 16000, pressure does not reach `1440:1`; or raising inflight only causes global blocking, drops, out-of-order-window errors, or worse FCT without slow-plane de-selection.

## Evidence Plan

- Measured: `output/task_statistics.csv` for FCT and throughput.
- Trace-derived: `QueueTrace_node_2736_port_0.tr` and selected upstream Queue traces for maximum VOQ/egress occupancy.
- Trace-derived: CBFC BLOCK/RESUME counts and first-event times at the four pressure-chain stages.
- Trace-derived: Access `1440` ports 1..24 data-packet counts from priority-7, `deltaCredits=-27` consume events.
- Trace-derived: focused source-node TP debug evidence for the actual maximum inflight value.
- Log-derived: buffer-full/drop, out-of-order, deadlock, abort, assertion, and parser failures.

## Checkpoint Policy

- `checkpoint_policy: continue_full_matrix`.
- Safety stop: preserve artifacts and stop escalation if a case fails to complete, overruns the receiver OOO window, or drops packets.

## Artifact Contract

- Inputs: `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, and a full `network_attribute.txt` snapshot per case.
- Outputs: console log, `task_statistics.csv`, Task trace, CBFC trace, Queue trace, and focused TP debug trace.
- Packet, port, lifecycle, and congestion-control traces remain disabled.

## Analysis Notes

- Inflight-only tuning increases the slow-plane VOQ and advances CBFC pressure to the core-to-2736 links, but it does not reach node 2760 uplinks or Access `1440:1`.
- The final claim is rejected for this single-variable sweep. A further escalation would require an explicit interaction study that also raises the 1000-WQE send-queue limit and the receiver OOO window.
