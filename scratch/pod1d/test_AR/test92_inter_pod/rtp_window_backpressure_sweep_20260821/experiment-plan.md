# test92: RTP window backpressure propagation sweep

## Planning Mode

- `experiment-group`
- `interaction-study`: inflight, WQE-segment capacity, and receiver OOO window change as one safety-coupled RTP pressure-window profile.

## Claim

With the 512 MiB case08 flow sustained, enlarging the RTP pressure window beyond 16000 packets will fill enough of plane 1's 36-way source-lower fanout to make CBFC pressure reach Access `1440:1`, where `ADAPTIVE` can reduce plane-1 assignment without blocking the other 23 Access plane ports.

## Simulator Boundary

- This experiment measures OpenUSim queue occupancy, CBFC state, packet assignment, and task completion. It does not claim physical-device timing.

## Control And Treatments

- External control: the successful 512 MiB result with `(inflight, WQE segments, OOO) = (16000, 1000, 16384)`.
- Treatments: `(32768, 2048, 65536)`, `(49152, 3072, 65536)`, and `(65536, 4096, 131072)`.
- The three fields form one interaction profile: WQE capacity supplies approximately 16 packets per 64 KiB segment, while the OOO window remains at or above the packet window.
- Fixed controls: exact case08 node/topology/routes, half-rate `1368:1 <-> 2736:0` link, one 512 MiB `72 -> 0` URMA_WRITE task, priority 7, dedicated RTP Transaction ACK transport, `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand TP, CBFC `384/160`, return grains `4/32`, disabled congestion control/retransmission, MTP16, and identical Task+CBFC+Queue+focused-TP-debug observability.

## Prediction And Falsification

- Prediction: higher profiles raise node-2760 BLOCK concurrency above the current 2/36 ports; a sufficiently large profile exhausts `1440:1` credit while healthy Access ports remain unblocked.
- Mechanism success: `1440:1` BLOCKs, no healthy Access port BLOCKs, and port1 packet count falls to at most 95% of the healthy-port mean.
- Partial success: pressure reaches `1440:1` but does not reduce packet share enough, or multiple healthy Access ports also BLOCK.
- Falsification: the 64K profile still stops at node 2760, or all Access ports throttle together.

## Evidence Plan

- Measured: `output/task_statistics.csv` for FCT and task throughput.
- Trace-derived: actual TP inflight maximum and inflight-limit rows.
- Trace-derived: CBFC BLOCK count, affected ports, peak simultaneous BLOCKs, blocked duration, and VOQ maxima at core-to-2736, node-2760 uplinks, and `1440:1`.
- Trace-derived: Access ports 1..24 data-packet counts, per-port minimum credit, and BLOCK state.
- Log-derived: drop, buffer-full, OOO-window, deadlock, abort, assertion, and parser failures.

## Checkpoint Policy

- `checkpoint_policy: continue_full_matrix`.
- Safety stop: do not escalate beyond this matrix if a case drops packets, reports OOO-window overflow, or fails to complete.

## Artifact Contract

- Inputs: exact copied `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, plus full treatment-specific `network_attribute.txt` snapshots.
- Outputs: console log, task statistics, Task trace, CBFC trace, Queue trace, and focused TP debug trace.
- Packet, port, lifecycle, and congestion-control traces remain disabled.

## Script Contract

- `prepare_cases.py` copies the fixed 512 MiB case, writes only the three declared RTP attributes, validates the interaction profile, and records hashes.
- It refuses to overwrite `output/` or `runlog/`, does not start ns-3, and writes only inside this package.

## Analysis Notes

- All three treatments completed 1/1 tasks without drop, buffer-full, OOO-window, deadlock, abort, assertion, or parser errors.
- The hypothesis matched at the first treatment: `32768/2048/65536` raised node-2760 peak simultaneous BLOCKs from `2/36` to `10/36`, exhausted `1440:1` credit, and produced 99 selective BLOCK intervals there while no healthy Access port BLOCKed.
- Access port1 data-packet share relative to the other 23 plane ports changed from `0.998599` at 16K to `0.818281`, `0.669794`, and `0.626942` at 32K/48K/64K. Thus the ADAPTIVE selector had a persistent local load signal and reduced plane-1 assignment by 18.2%, 33.0%, and 37.3% relative to the healthy-port mean.
- Measured FCT improved from `1628.049372 us` to `1344.412370 us`, `1107.728819 us`, and `1038.556567 us`, respectively. The 64K profile is fastest in this matrix; the 32K profile is the smallest profile that proves selective propagation.
- Interpretation boundary: this interaction sweep proves the bundled RTP-window mechanism. It does not isolate the independent causal contribution of inflight, WQE capacity, or OOO capacity.
- Detailed evidence is recorded in `analysis/summary.md`, `analysis/result_summary.csv`, `analysis/pressure_chain.csv`, and `analysis/access_l1_per_port.csv`.
