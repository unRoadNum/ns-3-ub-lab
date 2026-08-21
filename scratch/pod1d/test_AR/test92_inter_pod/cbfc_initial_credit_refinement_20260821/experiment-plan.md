# test92: 72 -> 0 initial-credit refinement

## Claim

Test whether lowering only the per-hop CBFC initial credit makes the half-rate destination lane exhaust credit early enough for pressure to propagate to source Access node `1440`, allowing `ADAPTIVE` routing to reduce traffic assigned to port 1 and shorten the `72 -> 0` tail.

## Controlled comparison

- Exact case08 topology and route table; degraded link `1368:1 <-> 2736:0` remains `112Gbps`.
- One `72 -> 0`, 128 MiB, `URMA_WRITE`, priority-7 task.
- Dedicated RTP Transaction ACK transport, `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand TP, MTP 16, and all non-CBFC settings stay fixed.
- `CbfcCtrlCrdRtrThldCell` stays at `160`; only `CbfcInitCreditCell` changes.
- Exact-build historical controls are `384/160` and `288/160` from `../cbfc_pressure_sweep_20260821`.
- New treatments are `256/160`, `240/160`, `224/160`, `208/160`, and `192/160`. The `240` and `208` cases refine the transition observed between no source-Access blocking at 256 and over-throttling at 192.

## Predictions and falsification

- Prediction: lower initial credit causes the degraded path to block earlier/more often than healthy paths, reduces port-1 data assignment to at most 95% of the healthy-port mean, and lowers FCT below the `384/160` control.
- Falsification: blocking remains absent, occurs only at endpoint 72, or affects all source-Access ports similarly; port 1 remains above 98% of the healthy mean; or FCT stays unchanged/worsens.
- `192` is the lower bound for this sweep. A 4174-byte data packet consumes 27 cells, while the fixed return threshold is 160 cells; six packets consume 162 cells. Going materially below 192 risks testing credit-startup starvation rather than earlier steady-state backpressure.

## Evidence plan

- `output/task_statistics.csv`: measured FCT and throughput.
- `runlog/CbfcTrace_node_1440_port_1..24.tr`: data-packet assignment, credit minima, BLOCK/RESUME count, duration, and first-block time.
- `runlog/CbfcTrace_node_72_port_0.tr` and `CbfcTrace_node_2736_port_0.tr`: endpoint and degraded-hop pressure.
- All CBFC files: network-wide BLOCK count.
- Console logs: drop, deadlock, abort, assertion, and parser failures.

## Artifact and checkpoint policy

- Each treatment has an isolated directory and log; no output path is shared.
- Only Task and CBFC trace families are enabled.
- `checkpoint_policy: continue_full_matrix`; independent treatment cases may run concurrently.
