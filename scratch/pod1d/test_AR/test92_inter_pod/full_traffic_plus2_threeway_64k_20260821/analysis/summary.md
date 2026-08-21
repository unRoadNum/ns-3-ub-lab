# test92 full traffic plus two flows: three-way FCT comparison

## All-flow distribution

| case | flows | mean FCT (us) | median | p95 | p99 | max | safety errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| standard | 146 | 291.247375 | 310.046406 | 335.371152 | 439.053439 | 535.414196 | 0 |
| case8_current | 146 | 340.064079 | 361.133500 | 365.392905 | 527.496948 | 645.375887 | 0 |
| case8_original | 146 | 230.167121 | 218.149093 | 218.308084 | 714.936896 | 799.291843 | 0 |

## Key flows

| task | flow | standard FCT (us) | case8 current FCT (us) | case8 original FCT (us) |
| ---: | --- | ---: | ---: | ---: |
| 0 | 0->72 | 284.184167 | 429.790783 | 670.427520 |
| 1 | 72->0 | 535.414196 | 645.375887 | 799.291843 |
| 144 | 144->0 | 287.421191 | 528.362710 | 751.353658 |
| 145 | 72->144 | 522.616777 | 526.438795 | 406.803822 |

## Prediction versus actual

- Current-CBFC case8 versus standard: `matched`; 130/146 flows are slower.
- Original-CBFC case8 versus current-CBFC case8: `matched`; 3/146 flows are slower.
- The original-CBFC flows slower than current-CBFC are: `0->72, 72->0, 144->0`. Its mean is lower, but p99 and maximum FCT are higher.
- FCT is measured from task statistics. Per-flow absolute and percent deltas are in `all_flow_fct_comparison.csv`.
- Queue, lifecycle, packet, port, congestion-control, and TP-debug traces were disabled.
- Console scans found no drop, buffer-full, OOO-window, deadlock, abort, assertion, parser-failure, or incomplete-task signature.
