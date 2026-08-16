# TEN Accuracy Under MTP=1 and MTP=8 UB

TEN predictions are the frozen prediction artifacts; only the UB observation profile changes.
MTP=8 is the archived primary UB run (`mtp_threads=8`, `dependency_visibility_delay=10ns`).
MTP=1 is the single-thread rerun (`mtp_threads=1`, `dependency_visibility_delay=0ns`).
Because the dependency-visibility setting differs, this is a profile comparison, not a pure thread-count causal test.

## Coverage

- Matrix cases: `100`
- Blocks: `20`
- MTP=8 successful cases: `96`
- MTP=1 successful cases: `96`
- Both profiles have the same four timeout case IDs; those cases remain visible and contribute no completion metric.

## Strict Pairwise Accuracy

A pair is comparable only when both UB cases in that block have a measured completion time. Exact equal times remain ties.

| TEN quantum | MTP=8 matched/comparable | MTP=8 accuracy | MTP=1 matched/comparable | MTP=1 accuracy | accuracy delta (pp) |
|---:|---:|---:|---:|---:|---:|
| 1ns | 165/185 | 0.8919 | 165/185 | 0.8919 | 0.00 |
| 10ns | 166/185 | 0.8973 | 166/185 | 0.8973 | 0.00 |
| 100ns | 159/185 | 0.8595 | 159/185 | 0.8595 | 0.00 |

## Interpretation

- The denominator is pairwise comparable count, not 200 or 300 prediction rows.
- The same frozen TEN relation is compared with each UB profile; no TEN parameter or tie policy is changed.
- A difference between MTP=1 and MTP=8 accuracy can arise from the runtime profile, scheduling, trace-observed completion, or the different dependency visibility delay; it is not evidence that MTP changes TEN itself.
- Timeout blocks are incomplete. Their completed algorithms can still form comparable pairs, but no ranking involving a missing algorithm is invented.

The per-block/per-quantum records are in `analysis/thread_accuracy_comparison.csv`; the pair-level audit is in `analysis/ten_vs_mtp1_pairwise.csv`.
