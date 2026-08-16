# Run Ledger

## Environment
- repo root: `D:/Project/ns-3-ub`
- branch and dirty status: dirty worktree; unrelated user changes are preserved
- runtime: WSL serial execution; explicit local single-thread mode (`mtp-threads=1`), `dependency-visibility-delay=0ns`, and `RngRun=10`
- runner entrypoint: `scratch/a7_l1_in_rack/p4_64KB_oom_canary/run_oom_canary.py`

## Checkpoint Decisions
- policy: `continue_full_matrix`, with memory-safety stop taking precedence
- 2026-08-16: user approved running all five selected cases sequentially and requested immediate OOM termination/reporting.
- selection: all five matrix IDs are in `execution-selection.yaml`; no cases are skipped.

## Preparation Status
- `a7_l1_in_rack_p4__ar_fullmesh__64KB`: ready; 7 required files; 165312 traffic rows; failure: none
- `a7_l1_in_rack_p4__ar_ring__64KB`: ready; 7 required files; 146944 traffic rows; failure: none
- `a7_l1_in_rack_p4__ar_nhr__64KB`: ready; 7 required files; 4848 traffic rows; failure: none
- `a7_l1_in_rack_p4__ar_nhr_oneshot__64KB`: ready; 7 required files; 574 traffic rows; failure: none
- `a7_l1_in_rack_p4__ar_rhd__64KB`: ready; 7 required files; 4160 traffic rows; failure: none
- shared validation: 456 nodes, 16128 physical links, 36456 compressed route rows, and 2362752 exact route lookups checked

## Theory Status
- pre-run theory: declined; completion-time theory does not classify simulator OOM feasibility
- post-run TEN=1ns: 5/5 success with `N=288`, `S=65536B/rank`, `capacity-slots=1`, and `rank-mapping=round-robin`
- `ar_fullmesh`: 4874460ns predicted; TEN wallclock 269.187189s; artifact `cases/a7_l1_in_rack_p4__ar_fullmesh__64KB/output/ten/1ns/ten_theory_summary.json`
- `ar_ring`: 195160ns predicted; TEN wallclock 40.123491s; artifact `cases/a7_l1_in_rack_p4__ar_ring__64KB/output/ten/1ns/ten_theory_summary.json`
- `ar_nhr`: 84535ns predicted; TEN wallclock 10.210887s; artifact `cases/a7_l1_in_rack_p4__ar_nhr__64KB/output/ten/1ns/ten_theory_summary.json`
- `ar_nhr_oneshot`: 74220ns predicted; TEN wallclock 4.095853s; artifact `cases/a7_l1_in_rack_p4__ar_nhr_oneshot__64KB/output/ten/1ns/ten_theory_summary.json`
- `ar_rhd`: 220782ns predicted; TEN wallclock 6.070670s; artifact `cases/a7_l1_in_rack_p4__ar_rhd__64KB/output/ten/1ns/ten_theory_summary.json`
- TEN total tool wallclock: 329.688090s
- ranking comparison: 2/6 comparable pairs matched (33.33%), 4/6 mismatched, and 4/10 total pairs inconclusive because FullMesh has no UB completion metric
- ranking evidence: `analysis/ten_vs_ub_pairwise.csv`, `analysis/ten_vs_ub_ranking_summary.json`, and `analysis/ten_vs_ub_ranking_report.md`

## Case Status
- attempt 1, all five cases: failed before `Simulator::Run()` with return code 250; no OOM evidence and no TaskTrace output
- attempt 1 cause: manifest omitted `--dependency-visibility-delay`; phase-dependent traffic therefore failed `UbTrafficGen::ValidateDependencyVisibilityDelay()`
- attempt 1 evidence: `execution-attempts/<case-id>/`; FullMesh peak RSS 1435792 KiB, Ring 247648 KiB, NHR 294500 KiB, NHR Oneshot 239008 KiB, RHD 261668 KiB
- retry correction: add the fixed runtime controls `--mtp-threads=1 --dependency-visibility-delay=0ns --RngRun=10` to every manifest command; CSV inputs remain unchanged
- `a7_l1_in_rack_p4__ar_fullmesh__64KB`: memory_guard; return code -15; total wallclock 51.450766s; UB run time unavailable; peak process-group RSS 7055900KiB; minimum MemAvailable 27312KiB; minimum SwapFree 431036KiB; 288 partial TaskTrace files; no task statistics; no kernel OOM evidence; retryability: unsafe without more memory or a reduced workload/schedule footprint
- `a7_l1_in_rack_p4__ar_ring__64KB`: success; return code 0; total wallclock 41.155097s; UB run wallclock 25.907637s; peak process-group RSS 3409400KiB; 146944/146944 task rows complete; 288 TaskTrace files
- `a7_l1_in_rack_p4__ar_nhr__64KB`: success; return code 0; total wallclock 9.122748s; UB run wallclock 3.492771s; peak process-group RSS 601144KiB; 4848/4848 task rows complete; 288 TaskTrace files
- `a7_l1_in_rack_p4__ar_nhr_oneshot__64KB`: success; return code 0; total wallclock 8.179377s; UB run wallclock 2.498374s; peak process-group RSS 297760KiB; 574/574 task rows complete; 288 TaskTrace files
- `a7_l1_in_rack_p4__ar_rhd__64KB`: success; return code 0; total wallclock 10.213338s; UB run wallclock 3.676094s; peak process-group RSS 522736KiB; 4160/4160 task rows complete; 288 TaskTrace files
- attempt 2 evidence: `execution-attempts/attempt-02/<case-id>/`, `execution-summary-attempt-02.json`, and `execution-summary-attempt-02.csv`
- post-run check: no residual UB process and no WSL kernel OOM message
