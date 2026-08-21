# test92: flow-size pressure-duration sweep

## Planning Mode

- `experiment-group`

## Claim

With RTP inflight fixed at `16000` and CBFC fixed at `384/160`, extending the one-way `72 -> 0` transfer sustains the case08 slow-plane backlog long enough for CBFC pressure to propagate beyond the core-to-2736 links, through node 2760's uplinks, to Access `1440:1`, where `ADAPTIVE` can reduce plane-1 packet assignment.

## Simulator Boundary

- This experiment measures OpenUSim queue occupancy, CBFC BLOCK/RESUME events, adaptive branch assignment, and task completion. It does not claim physical-device timing.

## Control And Treatments

- Control: the successful `flow_128mib_control`, reusing the exact `inflight_16000` artifacts from `rtp_inflight_backpressure_sweep_20260821`.
- Treatments: `flow_256mib` and `flow_512mib`.
- Changed variable: only `traffic.csv:dataSize(Byte)` changes: `134217728`, `268435456`, and `536870912` bytes.
- Fixed controls: exact case08 node/topology/routes, half-rate `1368:1 <-> 2736:0` link, one `72 -> 0` URMA_WRITE task, priority 7, dedicated RTP Transaction ACK transport, `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand TP, `DefaultMaxInflightPacketSize=16000`, `DefaultMaxWqeSegNum=1000`, `TpOooThreshold=16384`, CBFC `384/160`, return grains `4/32`, disabled congestion control/retransmission, MTP16, and identical trace posture.

## Prediction And Falsification

- Prediction: longer flow duration increases the duration and/or recurrence of core-to-2736 CBFC BLOCK, then creates BLOCK events on node 2760's core-facing uplinks and ultimately `1440:1`.
- Mechanism success: pressure reaches every stage and plane-1 traffic at Access falls to at most 95% of the healthy-port mean.
- Partial success: pressure advances to node 2760 or `1440:1`, but plane-1 assignment remains above 95% or Access blocking becomes global.
- Falsification: slow-plane/core pressure persists or grows with flow size, but node 2760 uplinks and `1440:1` remain unblocked and their queue maxima stay shallow.

## Evidence Plan

- Measured: `output/task_statistics.csv` for FCT and task throughput.
- Trace-derived: maximum VOQ at `2736:0`, core-to-2736 ports, node 2760 uplinks, and `1440:1`.
- Trace-derived: CBFC BLOCK count, affected-port count, first-event time, and total blocked duration at each pressure-chain stage.
- Trace-derived: Access `1440` ports 1..24 data-packet counts from priority-7 `deltaCredits=-27` consume events.
- Trace-derived: focused node-72 TP debug for actual maximum inflight.
- Log-derived: drops, buffer-full, out-of-order-window errors, deadlock, abort, assertion, and parser failures.

## Checkpoint Policy

- `checkpoint_policy: continue_full_matrix`.
- Safety stop: preserve artifacts and stop escalation if either treatment fails to complete, drops packets, or overruns the receiver OOO window.

## Artifact Contract

- Inputs: exact copied `node.csv`, `topology.csv`, `routing_table.csv`, and `network_attribute.txt`; treatment-specific `traffic.csv` and `traffic.original.csv`.
- Outputs: console log, `task_statistics.csv`, Task trace, CBFC trace, Queue trace, and focused TP debug trace.
- Packet, port, lifecycle, and congestion-control traces remain disabled.

## Script Contract

- `prepare_cases.py` copies the fixed case08 inputs, writes only the planned flow sizes, validates the single-variable delta, and records hashes in `input_manifest.json`.
- It is idempotent before simulation artifacts exist and refuses to overwrite `output/` or `runlog/`.
- It does not run ns-3 or write outside this package.

## Analysis Notes

- Both treatments completed without drop, buffer-full, OOO-window, deadlock, assertion, or parser errors.
- Longer duration does advance pressure one stage: 256 MiB produces 5 BLOCK events on 4 node-2760 uplinks, and 512 MiB produces 12 events on 6 uplinks.
- The advance is sparse rather than a full hop-wide squeeze: at most 2 of 36 node-2760 uplinks are BLOCKed simultaneously, and their maximum per-port VOQ stays at one 4174-byte packet.
- Pressure still does not reach Access `1440:1`. It records zero BLOCK events, keeps at least 99 credit cells, and reaches only 4298 bytes of VOQ in the longest run.
- Slow-plane VOQ plateaus at 1770830 bytes for both treatments while core pressure becomes more persistent: average concurrently BLOCKed core ports rise from 12.870 (128 MiB) to 19.546 (256 MiB) and 22.445 (512 MiB).
- `ADAPTIVE` therefore receives no persistent path-specific signal at Access: plane-1 packet share remains 99.7835% and 99.8599% of the healthy-port mean.
- The full claim is rejected for flow sizes through 512 MiB. The evidence rules out “128 MiB ended before any upstream propagation,” but shows that duration alone cannot make the sparse node-2760 pressure exhaust the Access-facing credit.
