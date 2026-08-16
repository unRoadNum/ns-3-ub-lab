# Run Ledger

- package: `scratch/20260811-ten-256rank-ranking-validation`
- repo root: `D:/Project/ns-3-ub` / WSL path `/mnt/d/Project/ns-3-ub`
- planning mode: `experiment-group`
- matrix authority: `matrix.yaml` (100 rows; unchanged by Run/Theory)
- command authority: `command-manifest.yaml` (100 case commands; 300 nested TEN prediction commands)
- shared runtime snapshot hash: `43f74021f585756f7e6dac79b310a84b02e6cddfe1a2f19b9f3143be9ee9f882`
- observability: `TaskTrace-only`; PacketTrace, PortTrace, and QueueTrace are disabled
- MTP dependency visibility delay: `10ns` (parallel-runtime look-ahead; distinct from `phase_delay=0ns`)
- pre_run_theory: `pending-user-decision`
- MTP=8 simulation status: `completed; 96 successful; 4 watchdog timeouts; 0 ordinary failed/incomplete`
- MTP=1 simulation status: `completed; residual retry 4/4 timeout; 96 explicitly skipped; watchdog=1800s; result root: simulation/ub-run-results-mtp1/`
- checkpoint: pause after the first 25 cases at 64KB

## Result Directory Separation

- archived MTP=8 result root: `simulation/ub-run-results-mtp8/`
- MTP=8 configuration: `mtp_threads=8`, `dependency-visibility-delay=10ns`
- archived status records: 100 total; 96 successful and 4 watchdog timeouts
- independent MTP=8 evidence: `simulation/mtp8-evidence/`
- MTP=8 simulated-time snapshot: `simulation/mtp8-evidence/case_completion_metrics.csv`
- simulated-time definition: `max(taskCompletesTime(us))` from TaskTrace-derived `task_statistics.csv`; blank for timeout cases
- archived MTP=8 evidence: TaskTrace excluded; 96 `task_statistics.csv` and 96 `throughput.csv`
- reserved single-thread result root: `simulation/ub-run-results-mtp1/`
- future single-thread runs may overwrite `cases/<case-id>/output/` and `cases/<case-id>/runlog/`; their runner logs and status records must be written under the MTP=1 root

## Status Semantics
- `planned`: package row exists but preparation has not started
- `ready`: case inputs pass preparation validation
- `success`: requested stage completed with required artifacts
- `failed`: explicit error; row remains visible
- `skipped`: explicit user selection; row remains visible
- `inconclusive`: missing or incomplete evidence prevents a ranking decision

## Case Status

| order | case_id | block | topology | algorithm | payload_bytes | preparation | TEN 1ns | TEN 10ns | TEN 100ns | simulation |
|---:|---|---|---|---|---:|---|---|---|---|---|
| 1 | `fullmesh256__ar_fullmesh__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | success: UB run 10.185404s; case total 22.227s; MTP threads=8 |
| 2 | `fullmesh256__ar_ring__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_ring` | 65536 | generated_and_validated | success | success | success | success: UB run 6.985484s; case total 16.989s; MTP threads=8 |
| 3 | `fullmesh256__ar_nhr__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | success: UB run 2.470059s; case total 7.248s; MTP threads=8 |
| 4 | `fullmesh256__ar_nhr_oneshot__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | success: UB run 2.104998s; case total 6.256s; MTP threads=8 |
| 5 | `fullmesh256__ar_rhd__64KB` | `fullmesh256__64KB` | `fullmesh256` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | success: UB run 2.444377s; case total 7.275s; MTP threads=8 |
| 6 | `ring256__ar_fullmesh__64KB` | `ring256__64KB` | `ring256` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | success: UB run 126.697207s; case total 133.679s; MTP threads=8 |
| 7 | `ring256__ar_ring__64KB` | `ring256__64KB` | `ring256` | `ar_ring` | 65536 | generated_and_validated | success | success | success | success: UB run 4.555248s; case total 14.303s; MTP threads=8 |
| 8 | `ring256__ar_nhr__64KB` | `ring256__64KB` | `ring256` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | success: UB run 1.739976s; case total 6.231s; MTP threads=8 |
| 9 | `ring256__ar_nhr_oneshot__64KB` | `ring256__64KB` | `ring256` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | success: UB run 1.635590s; case total 5.691s; MTP threads=8 |
| 10 | `ring256__ar_rhd__64KB` | `ring256__64KB` | `ring256` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | success: UB run 3.254432s; case total 8.322s; MTP threads=8 |
| 11 | `ndfm16x16__ar_fullmesh__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | success: UB run 12.330118s; case total 22.447s; MTP threads=8 |
| 12 | `ndfm16x16__ar_ring__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_ring` | 65536 | generated_and_validated | success | success | success | success: UB run 5.114278s; case total 13.375s; MTP threads=8 |
| 13 | `ndfm16x16__ar_nhr__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | success: UB run 1.664329s; case total 6.375s; MTP threads=8 |
| 14 | `ndfm16x16__ar_nhr_oneshot__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | success: UB run 1.129423s; case total 4.137s; MTP threads=8 |
| 15 | `ndfm16x16__ar_rhd__64KB` | `ndfm16x16__64KB` | `ndfm16x16` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | success: UB run 2.072490s; case total 5.241s; MTP threads=8 |
| 16 | `clos32l8s__ar_fullmesh__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | success: UB run 47.845937s; case total 54.777s; MTP threads=8 |
| 17 | `clos32l8s__ar_ring__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_ring` | 65536 | generated_and_validated | success | success | success | success: UB run 7.631159s; case total 19.085s; MTP threads=8 |
| 18 | `clos32l8s__ar_nhr__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | success: UB run 2.340619s; case total 6.261s; MTP threads=8 |
| 19 | `clos32l8s__ar_nhr_oneshot__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | success: UB run 1.216003s; case total 5.168s; MTP threads=8 |
| 20 | `clos32l8s__ar_rhd__64KB` | `clos32l8s__64KB` | `clos32l8s` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | success: UB run 1.911615s; case total 6.211s; MTP threads=8 |
| 21 | `dragonfly256-custom__ar_fullmesh__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_fullmesh` | 65536 | generated_and_validated | success | success | success | success: UB run 33.349326s; case total 41.559s; MTP threads=8 |
| 22 | `dragonfly256-custom__ar_ring__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_ring` | 65536 | generated_and_validated | success | success | success | success: UB run 8.141994s; case total 23.079s; MTP threads=8 |
| 23 | `dragonfly256-custom__ar_nhr__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_nhr` | 65536 | generated_and_validated | success | success | success | success: UB run 1.144379s; case total 5.184s; MTP threads=8 |
| 24 | `dragonfly256-custom__ar_nhr_oneshot__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 65536 | generated_and_validated | success | success | success | success: UB run 1.081847s; case total 5.176s; MTP threads=8 |
| 25 | `dragonfly256-custom__ar_rhd__64KB` | `dragonfly256-custom__64KB` | `dragonfly256-custom` | `ar_rhd` | 65536 | generated_and_validated | success | success | success | success: UB run 1.658420s; case total 6.207s; MTP threads=8 |
| 26 | `fullmesh256__ar_fullmesh__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | success: UB run 7.967565s; case total 17.432s; MTP threads=8 |
| 27 | `fullmesh256__ar_ring__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_ring` | 262144 | generated_and_validated | success | success | success | success: UB run 7.055533s; case total 15.325s; MTP threads=8 |
| 28 | `fullmesh256__ar_nhr__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | success: UB run 2.227813s; case total 6.233s; MTP threads=8 |
| 29 | `fullmesh256__ar_nhr_oneshot__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | success: UB run 2.388787s; case total 6.719s; MTP threads=8 |
| 30 | `fullmesh256__ar_rhd__256KB` | `fullmesh256__256KB` | `fullmesh256` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | success: UB run 5.291920s; case total 12.507s; MTP threads=8 |
| 31 | `ring256__ar_fullmesh__256KB` | `ring256__256KB` | `ring256` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | success: UB run 112.384527s; case total 128.486s; MTP threads=8 |
| 32 | `ring256__ar_ring__256KB` | `ring256__256KB` | `ring256` | `ar_ring` | 262144 | generated_and_validated | success | success | success | success: UB run 6.415317s; case total 14.912s; MTP threads=8 |
| 33 | `ring256__ar_nhr__256KB` | `ring256__256KB` | `ring256` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | success: UB run 2.381434s; case total 6.203s; MTP threads=8 |
| 34 | `ring256__ar_nhr_oneshot__256KB` | `ring256__256KB` | `ring256` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | success: UB run 1.768779s; case total 6.178s; MTP threads=8 |
| 35 | `ring256__ar_rhd__256KB` | `ring256__256KB` | `ring256` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | success: UB run 11.066456s; case total 14.148s; MTP threads=8 |
| 36 | `ndfm16x16__ar_fullmesh__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | success: UB run 11.432141s; case total 20.397s; MTP threads=8 |
| 37 | `ndfm16x16__ar_ring__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_ring` | 262144 | generated_and_validated | success | success | success | success: UB run 6.386136s; case total 18.007s; MTP threads=8 |
| 38 | `ndfm16x16__ar_nhr__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | success: UB run 1.092555s; case total 5.171s; MTP threads=8 |
| 39 | `ndfm16x16__ar_nhr_oneshot__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | success: UB run 1.528355s; case total 4.173s; MTP threads=8 |
| 40 | `ndfm16x16__ar_rhd__256KB` | `ndfm16x16__256KB` | `ndfm16x16` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | success: UB run 1.612304s; case total 5.207s; MTP threads=8 |
| 41 | `clos32l8s__ar_fullmesh__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | success: UB run 55.640142s; case total 66.253s; MTP threads=8 |
| 42 | `clos32l8s__ar_ring__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_ring` | 262144 | generated_and_validated | success | success | success | success: UB run 8.325719s; case total 19.495s; MTP threads=8 |
| 43 | `clos32l8s__ar_nhr__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | success: UB run 2.543673s; case total 6.784s; MTP threads=8 |
| 44 | `clos32l8s__ar_nhr_oneshot__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | success: UB run 1.639192s; case total 5.184s; MTP threads=8 |
| 45 | `clos32l8s__ar_rhd__256KB` | `clos32l8s__256KB` | `clos32l8s` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | success: UB run 2.824527s; case total 5.184s; MTP threads=8 |
| 46 | `dragonfly256-custom__ar_fullmesh__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_fullmesh` | 262144 | generated_and_validated | success | success | success | success: UB run 30.101764s; case total 39.304s; MTP threads=8 |
| 47 | `dragonfly256-custom__ar_ring__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_ring` | 262144 | generated_and_validated | success | success | success | success: UB run 9.747178s; case total 19.187s; MTP threads=8 |
| 48 | `dragonfly256-custom__ar_nhr__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_nhr` | 262144 | generated_and_validated | success | success | success | success: UB run 1.869876s; case total 5.189s; MTP threads=8 |
| 49 | `dragonfly256-custom__ar_nhr_oneshot__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 262144 | generated_and_validated | success | success | success | success: UB run 1.485079s; case total 6.177s; MTP threads=8 |
| 50 | `dragonfly256-custom__ar_rhd__256KB` | `dragonfly256-custom__256KB` | `dragonfly256-custom` | `ar_rhd` | 262144 | generated_and_validated | success | success | success | success: UB run 2.052260s; case total 5.200s; MTP threads=8 |
| 51 | `fullmesh256__ar_fullmesh__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | success: UB run 13.142165s; case total 20.189s; MTP threads=8 |
| 52 | `fullmesh256__ar_ring__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | success: UB run 11.597171s; case total 24.157s; MTP threads=8 |
| 53 | `fullmesh256__ar_nhr__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | success: UB run 4.502243s; case total 10.265s; MTP threads=8 |
| 54 | `fullmesh256__ar_nhr_oneshot__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | success: UB run 7.583588s; case total 11.350s; MTP threads=8 |
| 55 | `fullmesh256__ar_rhd__4MB` | `fullmesh256__4MB` | `fullmesh256` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | success: UB run 3.391160s; case total 8.865s; MTP threads=8 |
| 56 | `ring256__ar_fullmesh__4MB` | `ring256__4MB` | `ring256` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | timeout: watchdog 3600s before `[run] Simulation finished` |
| 57 | `ring256__ar_ring__4MB` | `ring256__4MB` | `ring256` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | success: UB run 5.433552s; case total 13.437s; MTP threads=8 |
| 58 | `ring256__ar_nhr__4MB` | `ring256__4MB` | `ring256` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | success: UB run 6.067465s; case total 8.893s; MTP threads=8 |
| 59 | `ring256__ar_nhr_oneshot__4MB` | `ring256__4MB` | `ring256` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | success: UB run 8.393722s; case total 10.865s; MTP threads=8 |
| 60 | `ring256__ar_rhd__4MB` | `ring256__4MB` | `ring256` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | success: UB run 141.314521s; case total 145.944s; MTP threads=8 |
| 61 | `ndfm16x16__ar_fullmesh__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | success: UB run 15.131312s; case total 23.277s; MTP threads=8 |
| 62 | `ndfm16x16__ar_ring__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | success: UB run 6.402303s; case total 15.100s; MTP threads=8 |
| 63 | `ndfm16x16__ar_nhr__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | success: UB run 4.147630s; case total 8.071s; MTP threads=8 |
| 64 | `ndfm16x16__ar_nhr_oneshot__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | success: UB run 4.523450s; case total 7.688s; MTP threads=8 |
| 65 | `ndfm16x16__ar_rhd__4MB` | `ndfm16x16__4MB` | `ndfm16x16` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | success: UB run 2.834213s; case total 8.168s; MTP threads=8 |
| 66 | `clos32l8s__ar_fullmesh__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | success: UB run 81.106298s; case total 94.115s; MTP threads=8 |
| 67 | `clos32l8s__ar_ring__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | success: UB run 12.731114s; case total 24.707s; MTP threads=8 |
| 68 | `clos32l8s__ar_nhr__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | success: UB run 11.840160s; case total 16.973s; MTP threads=8 |
| 69 | `clos32l8s__ar_nhr_oneshot__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | success: UB run 8.740029s; case total 13.816s; MTP threads=8 |
| 70 | `clos32l8s__ar_rhd__4MB` | `clos32l8s__4MB` | `clos32l8s` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | success: UB run 47.174101s; case total 51.899s; MTP threads=8 |
| 71 | `dragonfly256-custom__ar_fullmesh__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_fullmesh` | 4194304 | generated_and_validated | success | success | success | success: UB run 49.291626s; case total 71.903s; MTP threads=8 |
| 72 | `dragonfly256-custom__ar_ring__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_ring` | 4194304 | generated_and_validated | success | success | success | success: UB run 11.759461s; case total 30.471s; MTP threads=8 |
| 73 | `dragonfly256-custom__ar_nhr__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_nhr` | 4194304 | generated_and_validated | success | success | success | success: UB run 9.083096s; case total 14.768s; MTP threads=8 |
| 74 | `dragonfly256-custom__ar_nhr_oneshot__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 4194304 | generated_and_validated | success | success | success | success: UB run 11.208898s; case total 17.265s; MTP threads=8 |
| 75 | `dragonfly256-custom__ar_rhd__4MB` | `dragonfly256-custom__4MB` | `dragonfly256-custom` | `ar_rhd` | 4194304 | generated_and_validated | success | success | success | success: UB run 13.155334s; case total 23.370s; MTP threads=8 |
| 76 | `fullmesh256__ar_fullmesh__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | success: UB run 17.211049s; case total 35.396s; MTP threads=8 |
| 77 | `fullmesh256__ar_ring__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | success: UB run 15.969634s; case total 31.084s; MTP threads=8 |
| 78 | `fullmesh256__ar_nhr__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | success: UB run 11.661248s; case total 24.248s; MTP threads=8 |
| 79 | `fullmesh256__ar_nhr_oneshot__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | success: UB run 27.683509s; case total 37.448s; MTP threads=8 |
| 80 | `fullmesh256__ar_rhd__16MB` | `fullmesh256__16MB` | `fullmesh256` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | success: UB run 11.130367s; case total 17.532s; MTP threads=8 |
| 81 | `ring256__ar_fullmesh__16MB` | `ring256__16MB` | `ring256` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | timeout: watchdog 3600s before `[run] Simulation finished` |
| 82 | `ring256__ar_ring__16MB` | `ring256__16MB` | `ring256` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | success: UB run 12.311993s; case total 28.331s; MTP threads=8 |
| 83 | `ring256__ar_nhr__16MB` | `ring256__16MB` | `ring256` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | timeout: watchdog 3600s before `[run] Simulation finished` |
| 84 | `ring256__ar_nhr_oneshot__16MB` | `ring256__16MB` | `ring256` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | success: UB run 35.585147s; case total 43.103s; MTP threads=8 |
| 85 | `ring256__ar_rhd__16MB` | `ring256__16MB` | `ring256` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | success: UB run 567.136869s; case total 573.031s; MTP threads=8 |
| 86 | `ndfm16x16__ar_fullmesh__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | success: UB run 33.492873s; case total 43.272s; MTP threads=8 |
| 87 | `ndfm16x16__ar_ring__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | success: UB run 14.216711s; case total 22.876s; MTP threads=8 |
| 88 | `ndfm16x16__ar_nhr__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | success: UB run 11.561464s; case total 16.179s; MTP threads=8 |
| 89 | `ndfm16x16__ar_nhr_oneshot__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | success: UB run 13.304767s; case total 19.180s; MTP threads=8 |
| 90 | `ndfm16x16__ar_rhd__16MB` | `ndfm16x16__16MB` | `ndfm16x16` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | success: UB run 6.765973s; case total 11.099s; MTP threads=8 |
| 91 | `clos32l8s__ar_fullmesh__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | success: UB run 196.301552s; case total 203.424s; MTP threads=8 |
| 92 | `clos32l8s__ar_ring__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | success: UB run 22.844987s; case total 32.264s; MTP threads=8 |
| 93 | `clos32l8s__ar_nhr__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | success: UB run 45.484169s; case total 51.239s; MTP threads=8 |
| 94 | `clos32l8s__ar_nhr_oneshot__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | success: UB run 31.153789s; case total 38.233s; MTP threads=8 |
| 95 | `clos32l8s__ar_rhd__16MB` | `clos32l8s__16MB` | `clos32l8s` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | success: UB run 113.408911s; case total 120.331s; MTP threads=8 |
| 96 | `dragonfly256-custom__ar_fullmesh__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_fullmesh` | 16777216 | generated_and_validated | success | success | success | timeout: watchdog 3600s before `[run] Simulation finished` |
| 97 | `dragonfly256-custom__ar_ring__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_ring` | 16777216 | generated_and_validated | success | success | success | success: UB run 26.695638s; case total 36.465s; MTP threads=8 |
| 98 | `dragonfly256-custom__ar_nhr__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_nhr` | 16777216 | generated_and_validated | success | success | success | success: UB run 28.322458s; case total 33.352s; MTP threads=8 |
| 99 | `dragonfly256-custom__ar_nhr_oneshot__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_nhr_oneshot` | 16777216 | generated_and_validated | success | success | success | success: UB run 33.601816s; case total 40.305s; MTP threads=8 |
| 100 | `dragonfly256-custom__ar_rhd__16MB` | `dragonfly256-custom__16MB` | `dragonfly256-custom` | `ar_rhd` | 16777216 | generated_and_validated | success | success | success | success: UB run 50.625047s; case total 54.893s; MTP threads=8 |

## Durable Rules
- matrix rows and manifest commands are never deleted, merged, hidden, or pruned by theory results
- no UB simulation command has run in stage 2
- no TEN prediction command has run in stage 2
- a failed or incomplete case is retained and cannot silently contribute a ranking relation
- no output directory may be shared by two case IDs or by two TEN quantums

## First UB Attempt

- attempted case: `fullmesh256__ar_fullmesh__64KB`
- status: `failed` before `Simulator::Run()`; no UB completion time or ranking metric was produced
- return code: `250` (`NS_FATAL` / `SIGABRT`)
- cause: the command used `--dependency-visibility-delay=0ns` while the generated
  `traffic.csv` contains phase dependencies; MTP rejects zero visible-completion
  delay for a dependent DAG
- evidence: `simulation/ub-run-results-mtp8/fullmesh256__ar_fullmesh__64KB/console.log`
  and `stderr.log`
- corrective action: all manifest commands now use the fixed positive
  `--dependency-visibility-delay=10ns`; this is distinct from
  `phase_delay=0ns` and link propagation delay
- no result from this failed attempt is included in ranking analysis

## Input Generation Completion
- generated and validated: `100/100` cases
- no `./ns3 run` command was executed
- no TEN prediction was executed
- all case inputs use the shared runtime snapshot hash recorded in each case record
- next stage: stage 4 approval and execution selection

## TEN Prediction Execution

- started_at_utc: `2026-08-12T07:38:36.229+00:00`
- finished_at_utc: `2026-08-12T08:39:25.002+00:00`
- attempted runs: 300 / 300
- successful runs: 300
- failed runs: 0
- TEN results are frozen before any UB simulation; no `./ns3 run` command was executed
- output records: `ten_predictions_1ns.csv`, `ten_predictions_10ns.csv`, `ten_predictions_100ns.csv`, `ten_wallclock.csv`, `ten_prediction_status.csv`

## UB MTP Runner Repair

- observed execution state: `55` cases successful; `ring256__ar_fullmesh__4MB`
  reached the one-hour timeout; `44` later cases were not started
- failure mechanism: the runner rescanned a growing `4.83 GiB` progress log once
  per second, so watchdog enforcement and timeout cleanup became unreliable
- repair: stdout is now consumed through a streaming filter; high-frequency
  `Simulation time progress` lines are omitted from `console.log`, marker files
  drive watchdog detection, and timeout cleanup writes the case status before
  continuing
- verification: shell syntax check passed; full 100-case dry-run passed; no UB
  simulation was started during the repair

## Manual Timeout Recording

- case: `ring256__ar_fullmesh__4MB`
- status: `timeout`
- watchdog budget: `3600s`
- UB internal run wallclock: unavailable because `[run] Simulation finished` was not observed
- MTP threads: `8`
- next case launched separately in matrix order: `ring256__ar_ring__4MB`
- first launch of `ring256__ar_ring__4MB` did not enter UB: `/mnt/d` does not
  support `mkfifo`; runner repair moves the transient FIFO to WSL `/tmp`
- retry of `ring256__ar_ring__4MB`: `success`, UB run wallclock `5.433552s`,
  case total wallclock `13.437s`, return code `0`, required output CSVs present

## Large-Payload Watchdog Repair

- case: `ring256__ar_fullmesh__16MB`
- observed behavior: exceeded the one-hour budget without a completion marker;
  the prior runner then blocked waiting on the launcher shell
- safety action: manually terminated the case and runner; no other case was
  running concurrently
- runner repair: watchdog now monitors the launcher PID directly and bounds
  post-timeout waits for both launcher and process group

## MTP=1 Residual Timeout Retry

- selection file: `execution-selection-mtp1.yaml`
- selection partition: `4` residual retries in matrix order; `96` explicit skips
- execution mode: serial, `mtp_threads=1`, `dependency_visibility_delay=0ns`, `--no-build`
- watchdog: `1800s` per selected case; timeout is recorded as `status: timeout`
- result root: `simulation/ub-run-results-mtp1/`
- outcomes: all four selected cases timed out; no UB completion wallclock was recorded
- residual IDs: `ring256__ar_fullmesh__4MB`, `ring256__ar_fullmesh__16MB`,
  `ring256__ar_nhr__16MB`, `dragonfly256-custom__ar_fullmesh__16MB`
- runner log: `simulation/ub-run-results-mtp1/runner-detached.stdout.log`
- final process audit: no active runner or UB simulation process remained

## MTP=1 vs MTP=8 Timing Comparison

- paired artifact: `analysis/mtp1_vs_mtp8_case_comparison.csv`
- summary artifact: `analysis/mtp1_vs_mtp8_summary.md`
- paired population: `96` cases successful in both profiles; `4` cases timed out in both and remain non-comparable
- UB run wallclock: MTP=1 / MTP=8 median ratio `2.330388x`; mean delta `45.235372s`
- case-total wallclock: MTP=1 / MTP=8 median ratio `1.764094x`; mean delta `45.232792s`
- simulated completion time: MTP=1 / MTP=8 median ratio `0.998171x`; mean delta `-2.919771us`
- interpretation boundary: MTP=8 used `mtp_threads=8` and `dependency_visibility_delay=10ns`; MTP=1 used `mtp_threads=1` and `dependency_visibility_delay=0ns`, so the result is a runtime-profile comparison rather than a pure thread-count causal estimate
- the simulated-time metric is `max(taskCompletesTime(us))` from TaskTrace-derived `task_statistics.csv`; wallclock is not used as simulated completion time

## Final UB MTP Execution

- execution order: matrix order; payload/topology/algorithm order unchanged
- execution mode: serial cases, `mtp_threads=8`, `--no-build`
- dependency visibility: `10ns` for every case
- watchdog: `3600s` UB simulation wallclock budget per case; trace parsing is
  outside that budget
- matrix rows: `100`
- status records: `100/100`
- successful cases: `96`
- timeout cases: `4`
- ordinary failed cases: `0`
- incomplete cases: `0`
- required-output audit: every successful case has `output/task_statistics.csv`
  and `output/throughput.csv`
- observability audit: `0` non-TaskTrace files in case `runlog` directories
- stderr audit: `0` non-empty per-case `stderr.log` files
- anomaly scan: no `Potential Deadlock`, `buffer full`, `NS_FATAL`, or `aborted`
  matches in runner logs
- remaining active processes: none

Timeout cases, retained as visible inconclusive rows rather than ranking data:

| case_id | reason |
|---|---|
| `ring256__ar_fullmesh__4MB` | watchdog timeout before `[run] Simulation finished` |
| `ring256__ar_fullmesh__16MB` | watchdog timeout before `[run] Simulation finished` |
| `ring256__ar_nhr__16MB` | watchdog timeout before `[run] Simulation finished` |
| `dragonfly256-custom__ar_fullmesh__16MB` | watchdog timeout before `[run] Simulation finished` |

The authoritative per-case details are the `status.json` files under
`simulation/ub-run-results-mtp8/<case-id>/`; timeout cases have no UB internal run
wallclock and must not be treated as completed slow measurements.

## Final Ranking Analysis

- analysis scope: topology x payload block; 20 blocks, five algorithms per block
- UB matrix rows analyzed: `100`
- TEN prediction records analyzed: `300` (`1ns`, `10ns`, `100ns` for every matrix case)
- primary result: TEN `1ns`; sensitivity results: TEN `10ns` and `100ns`
- strict measured UB blocks: `17/20`; three blocks remain incomplete because at least one UB case timed out
- TEN `1ns` vs UB: `165/185` comparable pairs matched (`89.189%`)
- TEN `10ns` vs UB: `166/185` comparable pairs matched (`89.730%`)
- TEN `100ns` vs UB: `159/185` comparable pairs matched (`85.946%`)
- TEN stability: `1ns/10ns` stable in `17/20` blocks; `1ns/100ns` stable in `10/20`; all three stable in `10/20`
- pairwise policy: exact completion-time equality remains `tie`; no arbitrary tie-break and no UB-driven TEN adjustment
- UB ranking metric: `max(taskCompletesTime(us))` from `output/task_statistics.csv`; timeout cases have no fabricated metric
- wallclock outputs separate TEN quantum wallclocks, UB simulation wallclock, input-generation wallclock, and unrecorded/excluded build wallclock
- final trace evidence remains TaskTrace-only; parsed `task_statistics.csv` and `throughput.csv` are summary artifacts
- generated analysis files: `analysis/ranking_comparison.csv`, `analysis/ranking_comparison.md`, `analysis/ten_vs_ub_pairwise.csv`, `analysis/ten_stability.csv`, `analysis/wallclock_comparison.csv`, `analysis/strict_measured_view.csv`, `analysis/summary.md`, `analysis/failure_inventory.csv`, `analysis/case_status.csv`, `analysis/trace_inventory.csv`
- analysis script: `analysis/generate_full_analysis.py`; it is deterministic from the frozen TEN CSVs, matrix, case status JSONs, case summaries, and trace inventories

## TEN Wallclock and MTP=1 Accuracy Comparison

- pairwise audit: `analysis/ten_vs_mtp1_pairwise.csv` (`600` rows = 20 blocks x 10 pairs x 3 quantums)
- block summary: `analysis/thread_accuracy_comparison.csv` (`60` rows = 20 blocks x 3 quantums)
- accuracy summary: `analysis/thread_accuracy_comparison.md`
- TEN-vs-single-thread wallclock audit: `analysis/ten_vs_mtp1_wallclock.csv` (`100` matrix rows)
- wallclock summary: `analysis/ten_vs_mtp1_wallclock_summary.md`
- strict pairwise accuracy under MTP=1 and MTP=8 is identical for every quantum: `1ns 165/185 (89.189%)`, `10ns 166/185 (89.730%)`, `100ns 159/185 (85.946%)`
- no comparable pair changed relation between MTP=1 and MTP=8 (`0` relation differences across `185` pairs per quantum); this does not make the profiles causally identical because MTP=1 uses `dependency_visibility_delay=0ns` and MTP=8 uses `10ns`
- paired TEN/ MTP=1 wallclock population: `96` successful cases per quantum; four shared timeout cases have blank UB wallclock
- TEN median wallclock vs MTP=1 UB median wallclock: `1ns 3.892386s vs 22.904491s (UB/TEN 2.652683x)`, `10ns 3.660525s vs 22.904491s (2.773049x)`, `100ns 3.507218s vs 22.904491s (2.669574x)`
- corresponding means are `TEN 9.962486s / 9.831616s / 9.714076s` versus `MTP=1 UB 70.287021s`; means are inflated by long-running cases, so medians are the primary descriptive comparison
- the wallclock comparison is process elapsed time only: TEN prediction process versus UB `ub_run_wallclock_seconds`; it is not simulated completion time and excludes build/input-generation time
