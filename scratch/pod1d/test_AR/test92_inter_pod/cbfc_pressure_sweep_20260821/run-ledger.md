# test92 CBFC pressure sweep Run Ledger

## Environment

- Repo root: `/home/a81257/gitcode0519/ns-3-ub-next`
- Branch: `codex/rtp-transaction-ack-channel`
- Code baseline: `12da1fe`, including dedicated RTP Transaction ACK transport from `2ac9bc3`.
- Worktree was already dirty; unrelated changes are preserved.
- Runner: `scratch/ub-quick-example`, `--mtp-threads=16`.
- Checkpoint policy: `continue_full_matrix`, three isolated case directories may run concurrently.

## Case Status

| case_id | status | command | return code | timing | artifacts | failure category | retryability | interim observations |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- |
| current_384_160 | success | see `command-manifest.yaml` | 0 | 2026-08-21 10:40:14+08:00 to 10:41:04+08:00; total 50.720331 s | task statistics, 3,558 task/CBFC trace files, console log | none | n/a | FCT 408.627015 us; port1 ratio 0.997453; network BLOCK 0 |
| credit_288_160 | success | see `command-manifest.yaml` | 0 | 2026-08-21 10:40:14+08:00 to 10:41:05+08:00; total 51.525386 s | task statistics, 3,558 task/CBFC trace files, console log | none | n/a | FCT 412.063615 us; port1 ratio 1.005096; endpoint72 BLOCK 20; source Access BLOCK 0 |
| credit_288_threshold_256 | success | see `command-manifest.yaml` | 0 | 2026-08-21 10:40:14+08:00 to 10:41:04+08:00; total 50.721764 s | task statistics, 3,558 task/CBFC trace files, console log | none | n/a | FCT 411.558693 us; port1 ratio 0.994397; Access BLOCK 1,675; network BLOCK 8,796 |

## Execution Notes

- The repo-local case checker rejected the existing runner-compatible traffic header (`sourceNode,destNode`) because its current schema expects `sourceNodeId,destNodeId`. This is the same known checker/runner mismatch recorded by the earlier test90 sweep; all three authoritative runner executions completed successfully.
- The build step reported `ninja: no work to do`, confirming the current ACK-priority-channel binary was up to date.
- Console error scan found no drop, buffer-full, deadlock, fatal, abort, assertion, segmentation, or trace-parser failure in any case.
- Only Task and CBFC trace families were emitted. Queue, port, packet, per-hop, congestion-control, and lifecycle traces were disabled.

## Result Summary

- Block A (`384/160` -> `288/160`): `mismatched`. The treatment worsened FCT by 0.841%; pressure stopped at endpoint 72 and did not differentiate source Access port 1.
- Block B (`288/160` -> `288/256`): `mismatched`. Pressure reached source Access, but all 24 ports blocked; port 1 remained at 99.44% of the healthy-port mean. The 0.123% FCT change is not a useful recovery and the treatment remains 0.717% slower than the original control.
- The full 144-flow test92 case was intentionally not overwritten or rerun with `288/256`, because the isolated canary falsified the required path-de-selection mechanism.
- Machine-readable evidence: `analysis/result_summary.csv`, `analysis/access_l1_per_port.csv`, and `analysis/result_summary.json`.
