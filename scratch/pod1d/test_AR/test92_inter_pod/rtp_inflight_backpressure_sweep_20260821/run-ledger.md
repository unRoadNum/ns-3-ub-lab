# test92 RTP inflight backpressure Run Ledger

## Environment

- Repo root: `/home/a81257/gitcode0519/ns-3-ub-next`
- Branch: `codex/rtp-transaction-ack-channel`
- Current build includes the dedicated RTP Transaction ACK transport.
- Worktree was already dirty; unrelated changes are preserved.
- Runner: `scratch/ub-quick-example`, `--mtp-threads=16`.
- Checkpoint policy: `continue_full_matrix`; four isolated cases may run concurrently.

## Checkpoint Decisions

- User explicitly approved increasing RTP inflight and testing whether CBFC pressure reaches `1440:1`.
- Sweep is bounded at 16000, below the fixed `TpOooThreshold=16384`.

## Case Status

| case_id | status | command | return code | timing | artifacts | failure category | retryability | interim observations |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- |
| inflight_1000 | success | see `command-manifest.yaml` | 0 | ended 2026-08-21 14:10:09+08:00; total 123.322357 s | task statistics; 3,556 CBFC, 3,556 Queue, 2 Task, 1 TP-debug traces; console log | none | n/a | FCT 408.627015 us; max inflight 1000; slow VOQ 129394 B; pressure stage none |
| inflight_4000 | success | see `command-manifest.yaml` | 0 | ended 2026-08-21 14:10:10+08:00; total 123.612847 s | task statistics; 3,556 CBFC, 3,556 Queue, 2 Task, 1 TP-debug traces; console log | none | n/a | FCT 405.323703 us; max inflight 4000; slow VOQ 484308 B; pressure stage slow-VOQ-only |
| inflight_8000 | success | see `command-manifest.yaml` | 0 | ended 2026-08-21 14:10:06+08:00; total 120.177431 s | task statistics; 3,556 CBFC, 3,556 Queue, 2 Task, 1 TP-debug traces; console log | none | n/a | FCT 407.989489 us; max inflight 8000; slow VOQ 1056270 B; 18 core-to-2736 BLOCK events; no 2760-uplink BLOCK |
| inflight_16000 | success | see `command-manifest.yaml` | 0 | ended 2026-08-21 14:10:08+08:00; total 122.335987 s | task statistics; 3,556 CBFC, 3,556 Queue, 2 Task, 1 TP-debug traces; console log | none | n/a | FCT 408.310130 us; max inflight 15998; slow VOQ 1728098 B; all 36 core-to-2736 ports BLOCK; no 2760-uplink BLOCK |

## Execution Notes

- The tools-submodule case checker rejected the existing runner-compatible `sourceNode,destNode` traffic header because its current schema expects `sourceNodeId,destNodeId`. The lightweight required-file gate passed and all authoritative runner executions completed.
- The build reported `ninja: no work to do`, so every case used the current ACK-priority-channel binary.
- Console scans found no buffer-full/drop, deadlock, out-of-order-window, fatal, abort, assertion, segmentation, or trace-parser failure.
- Inflight was actually exercised: observed maxima were 1000, 4000, 8000, and 15998.
- Slow VOQ grew monotonically from 129394 B to 1728098 B. CBFC pressure appeared on 12/36 core-to-2736 ports at 8000 and all 36 at 16000.
- Pressure did not continue to source lower node 2760: its 36 core-facing uplinks had zero BLOCK in all cases. Access `1440:1` also had zero BLOCK, and no Access port blocked.
- At inflight 16000, one core-to-2736 port reaches a maximum `25044 B` VOQ, but node 2760 uplinks and `1440:1` remain at `4174 B`; path fanout prevents the next upstream queues from retaining enough traffic to exhaust their per-link credit.
- `ADAPTIVE` therefore had no persistent local queue/credit signal at source Access. At inflight 16000, port1 still carried 99.975% of the healthy-port mean.
- The final claim is rejected for inflight-only tuning. The 16000 case records zero inflight-limit rows and peaks at 15998 because the unchanged `DefaultMaxWqeSegNum=1000` with 64KiB WQE segments supplies roughly 16000 4KiB packets of send runway.
- Queue trace was necessary for the requested VOQ evidence and produced about 190-193 MiB of raw runlog per case. Packet, port, lifecycle, and congestion-control traces remained disabled.
- Machine-readable evidence: `analysis/result_summary.csv`, `analysis/pressure_chain.csv`, `analysis/access_l1_per_port.csv`, and `analysis/result_summary.json`.
