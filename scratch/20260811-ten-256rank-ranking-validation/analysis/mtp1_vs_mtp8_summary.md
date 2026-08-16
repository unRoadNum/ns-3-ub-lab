# MTP=1 vs MTP=8 UB Timing Comparison

This comparison pairs the same 100 matrix case IDs from the archived MTP=8 run and the MTP=1 run.
Only cases successful in both runs are used for numeric paired summaries; timeout cases remain visible.

## Measurement Boundaries

- `UB run wallclock` is `ub_run_wallclock_seconds` reported by the UB program.
- `case total wallclock` is the runner's total process duration and is reported separately.
- `simulation completion time` is the maximum `taskCompletesTime(us)` from TaskTrace-derived `task_statistics.csv`.
- MTP=8 used `mtp_threads=8`, `dependency_visibility_delay=10ns`; MTP=1 used `mtp_threads=1`, `dependency_visibility_delay=0ns`.
- Therefore this is a runtime-profile comparison, not a pure thread-count causal experiment.
- Build time and input-generation time are excluded from both UB run wallclock values.

## Coverage

- Matrix cases: `100`
- Both successful and numerically paired: `96`
- Both timeout: `4`
- MTP=8 status counts: `{'success': 96, 'timeout': 4}`
- MTP=1 status counts: `{'success': 96, 'timeout': 4}`

## Paired Overall Difference

| metric | mean | median | maximum | interpretation |
|---|---:|---:|---:|---|
| MTP=1 - MTP=8 UB run wallclock (s) | 45.235372 | 14.257188 | 1243.593084 | positive means single-thread took longer |
| MTP=1 / MTP=8 UB run wallclock | 2.318913 | 2.330388 | 4.649854 | >1 means single-thread slower |
| MTP=1 - MTP=8 simulation completion time (us) | -2.919771 | -0.148760 | 1.100380 | positive means larger simulated completion time in MTP=1 |
| MTP=1 / MTP=8 simulation completion time | 0.982672 | 0.998171 | 1.000834 | >1 means larger simulated completion time in MTP=1 |

## By Topology

| topology | paired cases | mean run delta (s) | median run ratio | mean simulation delta (us) | median simulation ratio |
|---|---:|---:|---:|---:|---:|
| clos32l8s | 20 | 38.211619 | 1.832539 | -10.121695 | 0.998621 |
| dragonfly256-custom | 19 | 24.290435 | 2.232919 | -0.941815 | 0.998962 |
| fullmesh256 | 20 | 11.438254 | 2.229177 | -0.983024 | 0.990560 |
| ndfm16x16 | 20 | 13.714034 | 2.444794 | -1.046697 | 0.994736 |
| ring256 | 17 | 153.752898 | 3.192757 | -1.139721 | 0.999437 |

## By Payload

| payload | paired cases | mean run delta (s) | median run ratio | mean simulation delta (us) | median simulation ratio |
|---|---:|---:|---:|---:|---:|
| 64KB | 25 | 24.392625 | 1.569374 | -0.979838 | 0.994043 |
| 256KB | 25 | 23.856777 | 1.788162 | -0.981903 | 0.997537 |
| 4MB | 24 | 33.365097 | 2.550326 | -1.074372 | 0.999611 |
| 16MB | 22 | 106.163559 | 2.877328 | -9.339528 | 0.999888 |

## Timeout Cases

The following four cases timed out in both profiles and are excluded from numeric completion-time comparison:

- `ring256__ar_fullmesh__4MB`
- `ring256__ar_fullmesh__16MB`
- `ring256__ar_nhr__16MB`
- `dragonfly256-custom__ar_fullmesh__16MB`

The full per-case values, including status and missing values for timeout cases, are in `mtp1_vs_mtp8_case_comparison.csv`.
