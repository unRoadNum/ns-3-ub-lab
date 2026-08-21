# test92: 72 -> 0 CBFC pressure-propagation sweep

## Claim

Test whether a tighter CBFC window and a larger forced control-credit return threshold make the half-rate destination lane visible as differentiated pressure at source Access node `1440`, allowing `ADAPTIVE` routing to reduce traffic assigned to path/port 1 and shorten the `72 -> 0` tail.

## Simulator boundary

This experiment measures OpenUSim task completion, per-port CBFC consumption, credit level, and BLOCK/RESUME transitions. It does not claim physical-device timing.

## Controlled comparisons

- Block A compares `current_384_160` with `credit_288_160`; only `ns3::UbPort::CbfcInitCreditCell` changes.
- Block B compares `credit_288_160` with `credit_288_threshold_256`; only `ns3::UbPort::CbfcCtrlCrdRtrThldCell` changes.
- The three cases use the same case08 topology, route table, one `72 -> 0` 128 MiB task, ACK-priority-channel build, CBFC mode, per-packet shortest-path ADAPTIVE routing, on-demand TP mode, 16 MTP threads, and trace posture.

## Predictions and falsification

- Block A prediction: 288 cells reaches actual CBFC BLOCK transitions, but may still throttle the whole RTP flow rather than differentiate source Access port 1.
- Block A falsification: no BLOCK occurs and port 1 remains within 2% of the healthy-port mean.
- Block B prediction: delaying forced credit return to 256 cells makes the slow branch block longer than healthy branches, reduces port-1 data assignment to at most 95% of the healthy-port mean, and lowers FCT.
- Block B falsification: all source Access ports block similarly, port 1 remains above 98% of the healthy mean, or FCT does not improve.

## Evidence plan

- `output/task_statistics.csv`: measured FCT and task throughput.
- `runlog/CbfcTrace_node_1440_port_1..24.tr`: trace-derived data packet distribution (`priority 7`, `deltaCredits=-27`), credit minima, and BLOCK/RESUME duration.
- `runlog/CbfcTrace_node_72_port_0.tr` and `CbfcTrace_node_2736_port_0.tr`: endpoint and degraded-hop pressure.
- Console logs: explicit drop, deadlock, abort, and parsing failures.

## Artifact and checkpoint policy

- Each case has an isolated directory and console log; no output path is shared.
- Queue, port, packet-path, congestion-control, and lifecycle traces are disabled. Task trace and CBFC trace remain enabled.
- `checkpoint_policy: continue_full_matrix`; all three canary cases may run concurrently.
