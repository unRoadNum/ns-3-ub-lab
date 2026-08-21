# test92 RTP-window backpressure Run Ledger

## Environment

- Repo root: `/home/a81257/gitcode0519/ns-3-ub-next`
- Branch: `codex/rtp-transaction-ack-channel`
- Current build includes the dedicated RTP Transaction ACK transport.
- Worktree was already dirty; unrelated changes are preserved.
- Runner: `scratch/ub-quick-example`, `--mtp-threads=16`.
- Checkpoint policy: `continue_full_matrix`; three isolated treatments may run concurrently.

## Checkpoint Decisions

- User explicitly approved the 32K/48K/64K RTP pressure-window sweep.
- Each WQE/OOO setting is safety-coupled to its inflight value; the bundle is interpreted as an interaction profile, not three independent causal variables.

## Case Status

| case_id | status | command | return code | timing | artifacts | failure category | retryability | interim observations |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- |
| window_16k_control | historical_success | external prior run | 0 | prior run ended 2026-08-21 14:28:36+08:00 | prior task statistics, CBFC/Queue/Task/TP-debug traces, console log | none | n/a | FCT 1628.049372 us; peak node-2760 BLOCK concurrency 2/36; no `1440:1` BLOCK |
| window_32k | success/matched | see `command-manifest.yaml` | 0 | 2026-08-21 14:47:39--14:52:25+08:00; run 283.558511 s; total 286.009171 s | task statistics; 714 MiB CBFC/Queue/Task/TP-debug runlog; console log | none | n/a | FCT 1344.412370 us; 1440:1 BLOCK 99 times; healthy Access BLOCK 0; port1/healthy 0.818281 |
| window_48k | success/matched | see `command-manifest.yaml` | 0 | 2026-08-21 14:47:39--14:52:27+08:00; run 286.339342 s; total 288.363921 s | task statistics; 711 MiB CBFC/Queue/Task/TP-debug runlog; console log | none | n/a | FCT 1107.728819 us; 1440:1 BLOCK 178 times; healthy Access BLOCK 0; port1/healthy 0.669794 |
| window_64k | success/matched | see `command-manifest.yaml` | 0 | 2026-08-21 14:47:39--14:52:28+08:00; run 287.160156 s; total 289.125165 s | task statistics; 711 MiB CBFC/Queue/Task/TP-debug runlog; console log | none | n/a | FCT 1038.556567 us; 1440:1 BLOCK 195 times; healthy Access BLOCK 0; port1/healthy 0.626942 |

## Execution Notes

- `python3.12 ./ns3 build -j 16 ub-quick-example` succeeded with `ninja: no work to do` before launch.
- The repository case checker rejected all three traffic files because its legacy schema expects `sourceNodeId/destNodeId`; the current case runner successfully consumed the canonical `sourceNode/destNode` fields and completed every task.
- Cases ran concurrently with 16 MTP threads each. Each generated exactly one completed 512 MiB task and 131072 Access data packets.
- Safety scan found zero drop, buffer-full, OOO-window, deadlock, abort, assertion, fatal, error, or incomplete-task matches.
- Raw runlogs are retained locally and excluded by the package `.gitignore`; compact inputs, manifests, analysis, and console logs form the Git record.
- Result classification: all treatments `matched`; smallest fully matched profile is `32768/2048/65536`.
