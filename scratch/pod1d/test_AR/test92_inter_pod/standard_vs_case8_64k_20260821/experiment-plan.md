# test92: 64K standard versus case8 comparison

## Planning Mode

- `experiment-group`, single-variable topology-fault comparison.

## Claim

- With the validated 64K RTP window, quantify how the case8 half-rate plane changes the `72 -> 0` 512 MiB flow relative to the standard topology, including FCT and Access-plane packet assignment.

## Simulator Boundary

- This experiment compares OpenUSim task completion, CBFC state, and trace-derived packet assignment. It does not claim physical-device timing.

## Control And Treatment

- Control: `case01_standard_64k`, whose `1368:1 <-> 2736:0` link is `224Gbps`.
- Treatment: `case08_fault_64k`, where only that link is reduced to `112Gbps`.
- Changed variable: the bandwidth of one plane-1 NPU-L1 link.
- Fixed controls: identical node and route tables; one `72 -> 0`, 512 MiB, priority-7 URMA_WRITE; `DefaultMaxInflightPacketSize=65536`; `DefaultMaxWqeSegNum=4096`; `TpOooThreshold=131072`; dedicated Transaction ACK channel; on-demand RTP; `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`; CBFC `384/160`; disabled congestion control and retransmission; MTP16; identical Task+CBFC-only observability.

## Prediction And Falsification

- Prediction: case8 has higher FCT than standard, while `ADAPTIVE` assigns a smaller fraction of data packets to Access port1 in case8 than in standard.
- Reason: the half-rate link sustains plane-1 queue/CBFC pressure; the 64K window is already proven sufficient for that pressure to reach `1440:1` and provide a persistent path-load signal.
- Matched: both FCT penalty and reduced plane-1 packet share are observed without drops, OOO overflow, or incomplete tasks.
- Partially matched: only one of those two directions is observed.
- Falsification: case8 is no slower and does not reduce plane-1 assignment.

## Evidence Plan

- Measured: `output/task_statistics.csv` for `72 -> 0` FCT and task throughput.
- Trace-derived: Access `1440` ports 1..24 data-packet counts, minimum credits, BLOCK counts, and blocked duration.
- Trace-derived: CBFC propagation at core-to-plane1, source lower `2760`, and Access `1440:1`.
- Log-derived: drop, buffer-full, OOO-window, deadlock, abort, assertion, parser failure, and incomplete task signatures.

## Checkpoint Policy

- `checkpoint_policy: continue_full_matrix`.
- Both isolated cases may run concurrently.
- Safety stop: do not extend the matrix if either case drops packets, overflows OOO state, or fails to complete.

## Artifact Contract

- Inputs: canonical standard/case8 node, topology, and route tables; identical 512 MiB traffic and full network-attribute snapshots.
- Outputs: console log, task statistics, Task trace, and CBFC trace.
- Queue, lifecycle, packet, port, congestion-control, and TP-debug traces are disabled.

## Script Contract

- `prepare_cases.py` copies the two canonical topologies, applies the same validated 64K configuration and Task+CBFC-only trace posture, validates the one-line topology delta, and records hashes.
- It refuses to overwrite existing inputs, `output/`, or `runlog/`; it does not start ns-3 or write outside this package.

## Analysis Notes

- Prediction matched. Standard FCT is `822.488591 us`; case8 FCT is `1038.556567 us`, a `216.067976 us` or `26.270027%` penalty. Task throughput falls from `5221.9172` to `4135.5160 Gbps` (`-20.804642%`).
- Standard Access assignment is essentially uniform: port1 receives 5466 packets (`4.170227%`), its ratio to the other-port mean is `1.000892`, packet CV is `0.064014%`, and no CBFC BLOCK occurs anywhere in the network.
- Case8 sends 3478 packets (`2.653503%`) through port1, 1988 fewer than standard and `37.305829%` below the mean of the other 23 planes. Only `1440:1` BLOCKs at Access: 195 events and `328.682463 us` total; no healthy Access plane BLOCKs.
- Case8 pressure propagates through all 36 source-lower uplinks with peak BLOCK concurrency 10 and reaches endpoint 72, which records 4057 BLOCK events. Thus 64K enables selective AR avoidance but does not restore standard-case completion time.
- The case8 result exactly reproduces the prior 64K fault result (`1038.556567 us`, 3478 port1 packets), even though Queue and TP-debug traces were disabled here.
- Both cases complete 1/1 tasks with no drop, buffer-full, OOO-window, deadlock, abort, assertion, parser, or incomplete-task signature.
- Limitation: with Queue and packet traces intentionally disabled, the comparison proves the FCT/CBFC/path-share outcome but does not decompose the residual 216 us penalty into queue residence and packet-order components.
- Detailed evidence is in `analysis/summary.md`, `analysis/result_summary.csv`, `analysis/access_l1_per_port.csv`, and `analysis/pressure_chain.csv`.
