# test92 full traffic plus two flows: Run Ledger

## Environment

- Repo root: `/home/a81257/gitcode0519/ns-3-ub-next`
- Branch: `codex/rtp-transaction-ack-channel`
- Code baseline before experiment: `c16dccd8c353f3c641653e536f43fb9bec7a147c`.
- Existing unrelated dirty/untracked worktree content must remain untouched.
- Runner: `scratch/ub-quick-example`, `--mtp-threads=16`.
- Checkpoint policy: `continue_full_matrix`; sequential execution with safety stops.

## Checkpoint Decisions

- User explicitly requested the three-group rerun with the original 144-flow bidirectional test92 workload plus `144 -> 0` and `72 -> 144`.
- The two added flows inherit the original workload's 128 MiB, URMA_WRITE, priority-7, 10 ns, phase-0 settings.
- Task and CBFC are the only enabled trace families.

## Case Status

| case_id | status | command | return code | timing | artifacts | failure category | retryability | interim observations |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- |
| case01_standard_full_plus2_64k | success/control | see `command-manifest.yaml` | 0 | 2026-08-21 16:04:53--16:08:02+08:00; run 185.135832 s; total 190.619344 s | task statistics; 7.9 GiB Task+CBFC runlog; console log | none | n/a | mean/p99/max FCT 291.247375/439.053439/535.414196 us |
| case08_fault_full_plus2_64k | success/matched | see `command-manifest.yaml` | 0 | 2026-08-21 16:08:19--16:11:39+08:00; run 195.533747 s; total 200.849839 s | task statistics; 8.1 GiB Task+CBFC runlog; console log | none | n/a | mean/p99/max FCT 340.064079/527.496948/645.375887 us; 130/146 slower than standard |
| case08_fault_full_plus2_64k_original_cbfc | success/matched-tail | see `command-manifest.yaml` | 0 | 2026-08-21 16:11:55--16:15:02+08:00; run 182.917409 s; total 188.357414 s | task statistics; 8.1 GiB Task+CBFC runlog; console log | none | n/a | mean/p99/max FCT 230.167121/714.936896/799.291843 us; only three hotspot flows slower than current case8 |

## Execution Notes

- Incremental build succeeded with `ninja: no work to do`.
- The repository case checker rejected all three files because its legacy schema expects `sourceNodeId/destNodeId`; the current runner consumed the established `sourceNode/destNode` schema and completed all tasks. The package generator independently validated all 146 rows and node IDs.
- All cases produced exactly 146 task-statistics rows plus the header. Packet and port timestamps are intentionally absent because those trace families are disabled.
- Safety scan found zero drop, buffer-full, OOO-window, deadlock, abort, assertion, parser-failure, fatal-error, or incomplete-task matches in every console log.
- Original-CBFC tail prediction matched, but its bulk behavior differs: 143/146 flows are faster than current case8 while `0 -> 72`, `72 -> 0`, and `144 -> 0` create the worst tail.
