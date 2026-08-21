# test92 flow-size pressure-duration Run Ledger

## Environment

- Repo root: `/home/a81257/gitcode0519/ns-3-ub-next`
- Branch: `codex/rtp-transaction-ack-channel`
- Current build includes the dedicated RTP Transaction ACK transport.
- Worktree was already dirty; unrelated changes are preserved.
- Runner: `scratch/ub-quick-example`, `--mtp-threads=16`.
- Checkpoint policy: `continue_full_matrix`; two treatment cases may run concurrently.

## Checkpoint Decisions

- User explicitly allowed increasing traffic size to test whether pressure duration is the missing condition.
- The exact prior 128 MiB `inflight_16000` success is reused as an external control.

## Case Status

| case_id | status | command | return code | timing | artifacts | failure category | retryability | interim observations |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- |
| flow_128mib_control | historical_success | external prior run | 0 | prior run ended 2026-08-21 14:10:08+08:00 | prior task statistics, CBFC/Queue/Task/TP-debug traces, console log | none | n/a | FCT 408.310130 us; pressure reached all 36 core-to-2736 ports but stopped before node 2760 |
| flow_256mib | success | see `command-manifest.yaml` | 0 | ended 2026-08-21 14:28:22+08:00; total 21.682670 s | task statistics; 3,556 CBFC, 3,556 Queue, 2 Task, 1 TP-debug traces; 361 MiB runlog; console log | none | n/a | FCT 813.967196 us; 5 BLOCKs on 4 node-2760 uplinks; peak 2/36 simultaneous; no `1440:1` BLOCK |
| flow_512mib | success | see `command-manifest.yaml` | 0 | ended 2026-08-21 14:28:36+08:00; total 35.461928 s | task statistics; 3,556 CBFC, 3,556 Queue, 2 Task, 1 TP-debug traces; 714 MiB runlog; console log | none | n/a | FCT 1628.049372 us; 12 BLOCKs on 6 node-2760 uplinks; peak 2/36 simultaneous; no `1440:1` BLOCK |

## Execution Notes

- Preparation hashes show `node.csv`, `topology.csv`, `routing_table.csv`, and `network_attribute.txt` are byte-identical to the 128 MiB control; only `dataSize(Byte)` differs.
- The tools-submodule case checker rejected the existing runner-compatible `sourceNode,destNode` traffic header because its current schema expects `sourceNodeId,destNodeId`; this is the same known mismatch as the successful control run.
- The build reported `ninja: no work to do`, so both treatments use the current ACK-priority-channel binary.
- Both authoritative runner executions returned 0 and completed their single task. Console scans found no drop, buffer-full, OOO-window, deadlock, fatal, abort, assertion, segmentation, or trace-parser failure.
- FCT scales almost linearly: 256 MiB takes 1.994x and 512 MiB takes 3.987x the 128 MiB control; normalized FCT remains about 407 us per 128 MiB.
- Core pressure grows strongly: total blocked-port time is 3.028x and 6.954x the control, and all 36 core-to-2736 ports participate.
- Longer traffic advances pressure to node 2760, but only intermittently. The 256/512 MiB cases affect 4/6 of 36 uplinks, with at most two simultaneous BLOCKs and only one 4174-byte packet of maximum VOQ per uplink.
- The chain still stops before Access `1440:1`: zero BLOCK events, minimum available credit 99 cells, and maximum VOQ 4174/4298 bytes.
- Plane-1 traffic is not reduced materially: port1 carries 99.7835% and 99.8599% of the healthy-port mean.
- Machine-readable evidence: `analysis/result_summary.csv`, `analysis/pressure_chain.csv`, `analysis/access_l1_per_port.csv`, and `analysis/result_summary.json`.
