# test92 64K standard-versus-case8 Run Ledger

## Environment

- Repo root: `/home/a81257/gitcode0519/ns-3-ub-next`
- Branch: `codex/rtp-transaction-ack-channel`
- Current build includes the dedicated RTP Transaction ACK channel.
- Worktree was already dirty; unrelated changes must remain untouched.
- Runner: `scratch/ub-quick-example`, `--mtp-threads=16`.
- Checkpoint policy: `continue_full_matrix`; the two isolated cases may run concurrently.

## Checkpoint Decisions

- User explicitly approved the 64K standard-versus-case8 comparison.
- Workload size is fixed at 512 MiB to match the validated 64K pressure experiment.
- Only Task and CBFC trace families are retained; other trace families are disabled.

## Case Status

| case_id | status | command | return code | timing | artifacts | failure category | retryability | interim observations |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- |
| case01_standard_64k | success/control | see `command-manifest.yaml` | 0 | 2026-08-21 15:09:29--15:09:55+08:00; run 24.181689 s; total 25.029037 s | task statistics; 207 MiB Task+CBFC runlog; console log | none | n/a | FCT 822.488591 us; port1 5466 packets; no network CBFC BLOCK |
| case08_fault_64k | success/matched | see `command-manifest.yaml` | 0 | 2026-08-21 15:09:29--15:09:58+08:00; run 27.938147 s; total 28.613836 s | task statistics; 146 MiB Task+CBFC runlog; console log | none | n/a | FCT 1038.556567 us; port1 3478 packets; 1440:1 BLOCK 195; no healthy Access BLOCK |
| case08_fault_64k_original_cbfc | success/matched | see `command-manifest.yaml` | 0 | 2026-08-21 15:24:00--15:24:26+08:00; run 25.927510 s; total 26.638742 s | task statistics; 108 MiB Task+CBFC runlog; console log | none | n/a | FCT 1628.043946 us; port1 5454 packets; no network CBFC BLOCK; pressure did not reach 1440:1 |

## Execution Notes

- `python3.12 ./ns3 build -j 16 ub-quick-example` succeeded with `ninja: no work to do` before launch.
- The repository case checker rejected both canonical traffic files because its legacy schema expects `sourceNodeId/destNodeId`; the current runner consumed `sourceNode/destNode` and completed both tasks.
- The two cases ran concurrently with 16 MTP threads each; both produced exactly 131072 Access data packets and completed 1/1 tasks.
- Safety scan found zero drop, buffer-full, OOO-window, deadlock, abort, assertion, parser-failure, or incomplete-task matches.
- Result classification: treatment `matched`; case8 FCT is `26.270027%` higher and Access port1 share is `1.516724` percentage points lower than standard.
- Raw runlogs are retained locally and excluded by the package `.gitignore`; compact plans, manifests, console logs, and analysis form the Git record.
- The original-CBFC extension was pre-registered after the initial two-case comparison; it reuses those completed runs as external controls with identical trace posture.
- The extension completed 1/1 task and produced exactly 131072 Access data packets. Safety scan found zero drop, buffer-full, OOO-window, deadlock, abort, assertion, parser-failure, or incomplete-task matches.
- Result classification: original-CBFC prediction `matched`; versus current case8, FCT is `56.760257%` higher, port1 receives 1976 more packets, and all CBFC BLOCK evidence disappears.
