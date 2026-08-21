# test92 initial-credit refinement Run Ledger

## Environment

- Repo root: `/home/a81257/gitcode0519/ns-3-ub-next`
- Branch: `codex/rtp-transaction-ack-channel`
- Current build includes the dedicated RTP Transaction ACK transport.
- Worktree was already dirty; unrelated changes are preserved.
- Runner: `scratch/ub-quick-example`, `--mtp-threads=16`.
- Checkpoint policy: `continue_full_matrix`; three isolated treatment cases may run concurrently.

## Exact-build historical controls

| case_id | init/threshold | FCT (us) | port1/healthy mean | source Access BLOCK | observation |
| --- | ---: | ---: | ---: | ---: | --- |
| current_384_160 | 384/160 | 408.627015 | 0.997453 | 0 | no network BLOCK |
| credit_288_160 | 288/160 | 412.063615 | 1.005096 | 0 | 20 endpoint-72 BLOCK events; pressure did not reach source Access |

Source: `../cbfc_pressure_sweep_20260821/analysis/result_summary.json`.

## Case Status

| case_id | status | command | return code | timing | artifacts | failure category | retryability | interim observations |
| --- | --- | --- | ---: | --- | --- | --- | --- | --- |
| credit_256_160 | success | see `command-manifest.yaml` | 0 | ended 2026-08-21 11:34:30+08:00; total 51.795136 s | task statistics, 3,558 Task/CBFC files, console log | none | n/a | FCT 409.044641 us; Access BLOCK 0; port1 ratio 1.000510 |
| credit_240_160 | success | see `command-manifest.yaml` | 0 | ended 2026-08-21 11:37:52+08:00; total 9.842089 s | task statistics, 3,558 Task/CBFC files, console log | none | n/a | FCT 401.432752 us; port1 ratio 0.980654; port1 BLOCK 0; 2760 uplink BLOCK 0 |
| credit_240_160_repeat2 | success | see `command-manifest.yaml` | 0 | ended 2026-08-21 11:39:01+08:00; total 8.671290 s | task statistics, 3,558 Task/CBFC files, console log | none | n/a | exactly reproduced first 240 run across FCT, packet counts, and CBFC counts |
| credit_224_160 | success | see `command-manifest.yaml` | 0 | 2026-08-21 11:33:38+08:00 to 11:34:30+08:00; total 51.846786 s | task statistics, 3,558 Task/CBFC files, console log | none | n/a | FCT 405.723284 us; all 24 Access ports block; port1 ratio 0.992869 |
| credit_208_160 | success | see `command-manifest.yaml` | 0 | ended 2026-08-21 11:37:52+08:00; total 10.077950 s | task statistics, 3,558 Task/CBFC files, console log | none | n/a | FCT 406.876951 us; all 24 Access ports BLOCK; port1 ratio 0.992869 |
| credit_192_160 | success | see `command-manifest.yaml` | 0 | ended 2026-08-21 11:34:30+08:00; total 51.568273 s | task statistics, 3,558 Task/CBFC files, console log | none | n/a | FCT 423.238261 us; all 24 Access ports BLOCK; port1 ratio 1.024992 |

## Execution Notes

- All executions completed successfully; console scans found no drop, buffer-full, deadlock, fatal, abort, assertion, segmentation, or trace-parser failure.
- Only Task and CBFC trace families were emitted: 3,556 CBFC plus 2 Task files per case. Queue, port, packet, per-hop, congestion-control, and lifecycle traces were disabled.
- `240/160` is the best measured timing point: 401.432752 us, 1.761% faster than the exact-build 384/160 control. The standalone repeat is bit-for-bit identical in the reported metrics.
- This does not validate slow-plane-selective backpressure. At 240, Access 1440 port 1 has zero BLOCK and node 2760's 36 core-facing uplinks also have zero BLOCK. The problem-port share falls only to 98.065% of the healthy mean.
- At 224 and 208, all 24 source-Access ports block. Pressure is global rather than specific to the degraded plane. At 192, over-throttling worsens FCT by 3.576% and port 1 receives 2.499% more traffic than the healthy mean.
- The full 144-flow test92 case was not overwritten or rerun because none of the settings met the mechanism criterion (`port1/healthy <= 0.95` with lower FCT). The canary shows parameter-only tuning cannot remove the roughly 2x half-rate-link penalty.
- Machine-readable evidence: `analysis/result_summary.csv`, `analysis/access_l1_per_port.csv`, and `analysis/result_summary.json`.
