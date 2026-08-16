# 256-Rank TEN vs UB Ranking Analysis

This is an absolute-sweep comparison at the topology x payload block level. The target is relative algorithm ordering, not absolute completion-time accuracy.

## Scope and Status

- UB matrix cases: 100 (required: 100)
- TEN prediction records: 300 (required: 300; 100 cases x 1ns, 10ns, 100ns)
- topology x payload blocks: 20
- blocks with all five measurable UB algorithms: 17/20
- case status counts: {'success': 96, 'timeout': 4}
- TEN 1ns is the primary result; TEN 10ns and 100ns are sensitivity results.

## Pairwise Agreement

The denominator is the number of comparable algorithm pairs. A pair is comparable only when both UB cases have a measured completion metric. Exact equal times are ties; no tie is broken.

- TEN 1ns vs UB: 165/185 matched pairs (89.1891891892%).
- TEN 10ns vs UB: 166/185 matched pairs (89.7297297297%).
- TEN 100ns vs UB: 159/185 matched pairs (85.9459459459%).

## TEN Stability

- 1ns vs 10ns stable blocks: 17/20.
- 1ns vs 100ns stable blocks: 10/20.
- all-three stable blocks: 10/20.

## Mismatches and Incomparable Pairs

- non-inconclusive TEN-vs-UB mismatched pair rows: 65
- inconclusive pair rows caused by missing UB completion metrics: 45

Mismatch inventory:
- fullmesh256__64KB TEN_1ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- fullmesh256__64KB TEN_10ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- fullmesh256__64KB TEN_100ns_vs_UB ar_ring vs ar_nhr_oneshot: TEN=second_faster, UB=first_faster
- fullmesh256__64KB TEN_100ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- ring256__64KB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- ring256__64KB TEN_1ns_vs_UB ar_fullmesh vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__64KB TEN_1ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__64KB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- ring256__64KB TEN_10ns_vs_UB ar_fullmesh vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__64KB TEN_10ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__64KB TEN_100ns_vs_UB ar_fullmesh vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__64KB TEN_100ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- ndfm16x16__64KB TEN_1ns_vs_UB ar_ring vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- ndfm16x16__64KB TEN_10ns_vs_UB ar_ring vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- ndfm16x16__64KB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr: TEN=second_faster, UB=first_faster
- ndfm16x16__64KB TEN_100ns_vs_UB ar_fullmesh vs ar_rhd: TEN=second_faster, UB=first_faster
- clos32l8s__64KB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- dragonfly256-custom__64KB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr: TEN=second_faster, UB=first_faster
- dragonfly256-custom__64KB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr: TEN=second_faster, UB=first_faster
- dragonfly256-custom__64KB TEN_10ns_vs_UB ar_fullmesh vs ar_rhd: TEN=second_faster, UB=first_faster
- dragonfly256-custom__64KB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr: TEN=second_faster, UB=first_faster
- dragonfly256-custom__64KB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=second_faster, UB=first_faster
- dragonfly256-custom__64KB TEN_100ns_vs_UB ar_fullmesh vs ar_rhd: TEN=second_faster, UB=first_faster
- fullmesh256__256KB TEN_1ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- fullmesh256__256KB TEN_10ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- fullmesh256__256KB TEN_100ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- ring256__256KB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- ring256__256KB TEN_1ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__256KB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- ring256__256KB TEN_10ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__256KB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- ring256__256KB TEN_100ns_vs_UB ar_fullmesh vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__256KB TEN_100ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- ndfm16x16__256KB TEN_100ns_vs_UB ar_ring vs ar_nhr_oneshot: TEN=second_faster, UB=first_faster
- clos32l8s__256KB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=second_faster, UB=first_faster
- dragonfly256-custom__256KB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr: TEN=second_faster, UB=first_faster
- dragonfly256-custom__256KB TEN_100ns_vs_UB ar_fullmesh vs ar_rhd: TEN=second_faster, UB=first_faster
- fullmesh256__4MB TEN_1ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- fullmesh256__4MB TEN_10ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- fullmesh256__4MB TEN_100ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- ring256__4MB TEN_1ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__4MB TEN_10ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__4MB TEN_100ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- clos32l8s__4MB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- clos32l8s__4MB TEN_1ns_vs_UB ar_fullmesh vs ar_rhd: TEN=first_faster, UB=second_faster
- clos32l8s__4MB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- clos32l8s__4MB TEN_10ns_vs_UB ar_fullmesh vs ar_rhd: TEN=first_faster, UB=second_faster
- clos32l8s__4MB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- clos32l8s__4MB TEN_100ns_vs_UB ar_fullmesh vs ar_rhd: TEN=first_faster, UB=second_faster
- dragonfly256-custom__4MB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr: TEN=first_faster, UB=second_faster
- dragonfly256-custom__4MB TEN_1ns_vs_UB ar_ring vs ar_nhr: TEN=first_faster, UB=second_faster
- dragonfly256-custom__4MB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr: TEN=first_faster, UB=second_faster
- dragonfly256-custom__4MB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr: TEN=first_faster, UB=second_faster
- fullmesh256__16MB TEN_1ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- fullmesh256__16MB TEN_10ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- fullmesh256__16MB TEN_100ns_vs_UB ar_nhr vs ar_rhd: TEN=tie, UB=first_faster
- ring256__16MB TEN_1ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__16MB TEN_10ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- ring256__16MB TEN_100ns_vs_UB ar_nhr_oneshot vs ar_rhd: TEN=second_faster, UB=first_faster
- clos32l8s__16MB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- clos32l8s__16MB TEN_1ns_vs_UB ar_fullmesh vs ar_rhd: TEN=first_faster, UB=second_faster
- clos32l8s__16MB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- clos32l8s__16MB TEN_10ns_vs_UB ar_fullmesh vs ar_rhd: TEN=first_faster, UB=second_faster
- clos32l8s__16MB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr_oneshot: TEN=first_faster, UB=second_faster
- clos32l8s__16MB TEN_100ns_vs_UB ar_fullmesh vs ar_rhd: TEN=first_faster, UB=second_faster

Incomparable pair inventory:
- ring256__4MB TEN_1ns_vs_UB ar_fullmesh vs ar_ring
- ring256__4MB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr
- ring256__4MB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr_oneshot
- ring256__4MB TEN_1ns_vs_UB ar_fullmesh vs ar_rhd
- ring256__4MB TEN_10ns_vs_UB ar_fullmesh vs ar_ring
- ring256__4MB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr
- ring256__4MB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr_oneshot
- ring256__4MB TEN_10ns_vs_UB ar_fullmesh vs ar_rhd
- ring256__4MB TEN_100ns_vs_UB ar_fullmesh vs ar_ring
- ring256__4MB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr
- ring256__4MB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr_oneshot
- ring256__4MB TEN_100ns_vs_UB ar_fullmesh vs ar_rhd
- ring256__16MB TEN_1ns_vs_UB ar_fullmesh vs ar_ring
- ring256__16MB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr
- ring256__16MB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr_oneshot
- ring256__16MB TEN_1ns_vs_UB ar_fullmesh vs ar_rhd
- ring256__16MB TEN_1ns_vs_UB ar_ring vs ar_nhr
- ring256__16MB TEN_1ns_vs_UB ar_nhr vs ar_nhr_oneshot
- ring256__16MB TEN_1ns_vs_UB ar_nhr vs ar_rhd
- ring256__16MB TEN_10ns_vs_UB ar_fullmesh vs ar_ring
- ring256__16MB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr
- ring256__16MB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr_oneshot
- ring256__16MB TEN_10ns_vs_UB ar_fullmesh vs ar_rhd
- ring256__16MB TEN_10ns_vs_UB ar_ring vs ar_nhr
- ring256__16MB TEN_10ns_vs_UB ar_nhr vs ar_nhr_oneshot
- ring256__16MB TEN_10ns_vs_UB ar_nhr vs ar_rhd
- ring256__16MB TEN_100ns_vs_UB ar_fullmesh vs ar_ring
- ring256__16MB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr
- ring256__16MB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr_oneshot
- ring256__16MB TEN_100ns_vs_UB ar_fullmesh vs ar_rhd
- ring256__16MB TEN_100ns_vs_UB ar_ring vs ar_nhr
- ring256__16MB TEN_100ns_vs_UB ar_nhr vs ar_nhr_oneshot
- ring256__16MB TEN_100ns_vs_UB ar_nhr vs ar_rhd
- dragonfly256-custom__16MB TEN_1ns_vs_UB ar_fullmesh vs ar_ring
- dragonfly256-custom__16MB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr
- dragonfly256-custom__16MB TEN_1ns_vs_UB ar_fullmesh vs ar_nhr_oneshot
- dragonfly256-custom__16MB TEN_1ns_vs_UB ar_fullmesh vs ar_rhd
- dragonfly256-custom__16MB TEN_10ns_vs_UB ar_fullmesh vs ar_ring
- dragonfly256-custom__16MB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr
- dragonfly256-custom__16MB TEN_10ns_vs_UB ar_fullmesh vs ar_nhr_oneshot
- dragonfly256-custom__16MB TEN_10ns_vs_UB ar_fullmesh vs ar_rhd
- dragonfly256-custom__16MB TEN_100ns_vs_UB ar_fullmesh vs ar_ring
- dragonfly256-custom__16MB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr
- dragonfly256-custom__16MB TEN_100ns_vs_UB ar_fullmesh vs ar_nhr_oneshot
- dragonfly256-custom__16MB TEN_100ns_vs_UB ar_fullmesh vs ar_rhd

## Tie Policy and Tie Inventory

Tie policy is exact equality of the measured or modeled completion-time values. Ties are retained as tie groups and are never changed using the UB ranking.
- fullmesh256__64KB TEN 1ns: ar_nhr = ar_rhd
- fullmesh256__64KB TEN 10ns: ar_nhr = ar_rhd
- fullmesh256__64KB TEN 100ns: ar_nhr = ar_rhd
- fullmesh256__256KB TEN 1ns: ar_nhr = ar_rhd
- fullmesh256__256KB TEN 10ns: ar_nhr = ar_rhd
- fullmesh256__256KB TEN 100ns: ar_nhr = ar_rhd
- fullmesh256__4MB TEN 1ns: ar_nhr = ar_rhd
- fullmesh256__4MB TEN 10ns: ar_nhr = ar_rhd
- fullmesh256__4MB TEN 100ns: ar_nhr = ar_rhd
- fullmesh256__16MB TEN 1ns: ar_nhr = ar_rhd
- fullmesh256__16MB TEN 10ns: ar_nhr = ar_rhd
- fullmesh256__16MB TEN 100ns: ar_nhr = ar_rhd

## Non-success Case Inventory

- failed=0, skipped=0, timeout=4, incomplete=0.
- ring256__ar_fullmesh__4MB: status=timeout; return_code=None; reason=watchdog timeout before [run] Simulation finished
- ring256__ar_fullmesh__16MB: status=timeout; return_code=None; reason=watchdog budget exceeded; prior runner cleanup was interrupted
- ring256__ar_nhr__16MB: status=timeout; return_code=143; reason=not recorded
- dragonfly256-custom__ar_fullmesh__16MB: status=timeout; return_code=143; reason=not recorded

## Timing Boundaries

- TEN wallclock is the per-process prediction command duration from process start through TEN output completion, separately recorded for 1ns, 10ns, and 100ns.
- UB wallclock is the simulator process run duration recorded by the runner; timeout cases have no valid UB wallclock measurement. Trace parsing is outside the one-hour simulation watchdog budget.
- Input generation wallclock is recorded separately and excluded from TEN and UB run wallclock.
- Build wallclock is not recorded in this package; the UB commands used --no-build, so build time is excluded rather than substituted into a case measurement.
- Wallclock is process execution time, not TEN theoretical completion time, UB simulated time, network completion time, or an algorithm-complexity proof.

## Evidence and Model Boundary

- Final trace evidence is TaskTrace only. PortTrace, PacketTrace, and other traces are not used as final evidence.
- task_statistics.csv and throughput.csv are retained parsed summaries. throughput.csv is present for the selected contract but has no port rows when PortTrace is disabled.
- TEN does not model ACK, CNP, PFC, CBFC, retransmission, or congestion-control behavior; UB uses FlowControl=CBFC.
- Dragonfly-256 is a custom Dragonfly-like realization with canonical_dragonfly=false; it is not canonical Dragonfly-256.
- Failed, skipped, timeout, and incomplete cases remain visible in case_status.csv and failure_inventory.csv; timeout cases are not turned into slow completion measurements.
- No detailed-trace rerun was used in this analysis; trace_inventory.csv records the final TaskTrace-only cleanup state.

## Generated Artifacts

- ranking_comparison.csv / ranking_comparison.md
- ten_vs_ub_pairwise.csv
- ten_stability.csv
- wallclock_comparison.csv
- strict_measured_view.csv
- failure_inventory.csv
- case_status.csv
- trace_inventory.csv

## Supplementary MTP=1 Profile Comparison

- The archived MTP=8 profile used `mtp_threads=8`, `dependency_visibility_delay=10ns`; the single-thread rerun used `mtp_threads=1`, `dependency_visibility_delay=0ns`.
- Both profiles completed the same `96/100` cases and timed out on the same four case IDs. The four timeout cases remain non-comparable for any pair involving a missing completion metric.
- TEN prediction accuracy is unchanged by the observed UB profile: `1ns 165/185 (89.189%)`, `10ns 166/185 (89.730%)`, and `100ns 159/185 (85.946%)` in both profiles. No comparable pair changed relation between the two profiles.
- Single-thread UB `ub_run_wallclock_seconds` has mean `70.287021s` and median `22.904491s` over the 96 paired successes. TEN median wallclock is `3.892386s` (1ns), `3.660525s` (10ns), and `3.507218s` (100ns), giving median UB/TEN ratios of `2.652683x`, `2.773049x`, and `2.669574x`.
- These are process wallclock comparisons, not simulated completion-time comparisons. Because the dependency-visibility setting differs, MTP=1 versus MTP=8 is a runtime-profile comparison rather than a pure thread-count causal experiment.
- Supplementary artifacts: `ten_vs_mtp1_pairwise.csv`, `thread_accuracy_comparison.csv`, `thread_accuracy_comparison.md`, `ten_vs_mtp1_wallclock.csv`, and `ten_vs_mtp1_wallclock_summary.md`.
