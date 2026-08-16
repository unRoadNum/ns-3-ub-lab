# TEN Wallclock vs Single-Thread UB

TEN wallclock is the elapsed time of the TEN prediction process for one case and quantum.
UB wallclock is `ub_run_wallclock_seconds`, the elapsed UB simulation run reported by the UB program; it excludes build and input generation.
The UB comparison uses the MTP=1 profile (`mtp_threads=1`, `dependency_visibility_delay=0ns`).

## Paired Results

Only cases with a successful TEN prediction and successful MTP=1 UB run are included in the numeric summaries. The four MTP=1 timeout cases remain in the CSV with blank UB wallclock.

| quantum | paired cases | TEN mean (s) | TEN median (s) | UB mean (s) | UB median (s) | UB/TEN median | UB/TEN mean |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1ns | 96 | 9.962486 | 3.892386 | 70.287021 | 22.904491 | 2.652683x | 12.753814x |
| 10ns | 96 | 9.831616 | 3.660525 | 70.287021 | 22.904491 | 2.773049x | 14.811881x |
| 100ns | 96 | 9.714076 | 3.507218 | 70.287021 | 22.904491 | 2.669574x | 15.274883x |

## Interpretation

- The ratios describe process elapsed time, not simulated network completion time.
- TEN quantum changes can alter model work and therefore TEN process wallclock; they do not turn the value into a predicted network completion time.
- The MTP=1 and MTP=8 runs used different dependency-visibility settings, so this comparison should be reported as two runtime profiles rather than a pure thread-only speedup claim.

The case-level values are in `analysis/ten_vs_mtp1_wallclock.csv`.
