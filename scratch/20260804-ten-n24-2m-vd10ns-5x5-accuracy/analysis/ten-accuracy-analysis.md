# Final TEN Accuracy Analysis

This is the final theory-vs-simulation accuracy analysis for the fixed 25-case absolute sweep. The experiment is an interaction study: the data-size change and 10 ns dependency-visibility change are interpreted jointly, not separately.

## Method and Evidence

- `T_TEN` is `ten_modeled_completion_time_ns` from each case-local `output/ten_theory_summary.json` and is in nanoseconds.
- `task_statistics.csv` exposes `taskStartTime(us)` and `taskCompletesTime(us)` in microseconds. `T_sim` converts their span to nanoseconds with a factor of 1000.
- Expected task count is the number of data rows in `traffic.csv`; completed count is the number of rows with both task timestamps. Completeness also requires matching unique task IDs and no invalid time ordering.
- Theory values are theory-derived; simulation times are trace/parser-derived; attainment, accuracy, group summaries, and classifications are analysis-derived.
- All 25 TEN summaries report `segment_size_bytes=4096`, `visibility_delay_ns=10`, and `arbitration_policy=ub-sp-rr`.

## Matrix Results

| order | topology | algorithm | T_TEN (ns) | T_sim (ns) | attainment | accuracy | expected/completed | complete | classification |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | fullmesh24 | ar_fullmesh | 3554 | 3669.16000 | 0.968614069705 | 0.968614069705 | 1104/1104 | yes | matched |
| 2 | fullmesh24 | ar_ring | 82008 | 83565.56000 | 0.981361221058 | 0.981361221058 | 1104/1104 | yes | matched |
| 3 | fullmesh24 | ar_nhr | 80826 | 82359.64000 | 0.981378743278 | 0.981378743278 | 240/240 | yes | matched |
| 4 | fullmesh24 | ar_nhr_oneshot | 420150 | 428120.2000 | 0.981383265728 | 0.981383265728 | 46/46 | yes | matched |
| 5 | fullmesh24 | ar_rhd | 162998 | 167275.24000 | 0.974429927585 | 0.974429927585 | 144/144 | yes | matched |
| 6 | ring24 | ar_fullmesh | 273582 | 283009.38000 | 0.966688807276 | 0.966688807276 | 1104/1104 | yes | matched |
| 7 | ring24 | ar_ring | 82008 | 83565.56000 | 0.981361221058 | 0.981361221058 | 1104/1104 | yes | matched |
| 8 | ring24 | ar_nhr | 182796 | 186210.36000 | 0.981663963273 | 0.981663963273 | 240/240 | yes | matched |
| 9 | ring24 | ar_nhr_oneshot | 423894 | 431902.36000 | 0.981457938780 | 0.981457938780 | 46/46 | yes | matched |
| 10 | ring24 | ar_rhd | 531438 | 548913.52000 | 0.968163436747 | 0.968163436747 | 144/144 | yes | matched |
| 11 | ndfm4x6 | ar_fullmesh | 24652 | 27379.22000 | 0.900390880383 | 0.900390880383 | 1104/1104 | yes | matched |
| 12 | ndfm4x6 | ar_ring | 163043 | 166157.2000 | 0.981257507950 | 0.981257507950 | 1104/1104 | yes | matched |
| 13 | ndfm4x6 | ar_nhr | 161378 | 164792.88000 | 0.979277745495 | 0.979277745495 | 240/240 | yes | matched |
| 14 | ndfm4x6 | ar_nhr_oneshot | 420982 | 428960.68000 | 0.981399973536 | 0.981399973536 | 46/46 | yes | matched |
| 15 | ndfm4x6 | ar_rhd | 205630 | 211570.2000 | 0.971923267076 | 0.971923267076 | 144/144 | yes | matched |
| 16 | clos24-l4-s6 | ar_fullmesh | 82280 | 89872.86000 | 0.915515540509 | 0.915515540509 | 1104/1104 | yes | matched |
| 17 | clos24-l4-s6 | ar_ring | 96452 | 99220.28000 | 0.972099655433 | 0.972099655433 | 1104/1104 | yes | matched |
| 18 | clos24-l4-s6 | ar_nhr | 111762 | 114995.48000 | 0.971881677436 | 0.971881677436 | 240/240 | yes | matched |
| 19 | clos24-l4-s6 | ar_nhr_oneshot | 422854 | 430851.76000 | 0.981437327771 | 0.981437327771 | 46/46 | yes | matched |
| 20 | clos24-l4-s6 | ar_rhd | 270662 | 278280.02000 | 0.972624624650 | 0.972624624650 | 144/144 | yes | matched |
| 21 | df24-p2-a3-h1-g4 | ar_fullmesh | 128594 | 132652.76000 | 0.969403124368 | 0.969403124368 | 1104/1104 | yes | matched |
| 22 | df24-p2-a3-h1-g4 | ar_ring | 173187 | 176262.84000 | 0.982549696805 | 0.982549696805 | 1104/1104 | yes | matched |
| 23 | df24-p2-a3-h1-g4 | ar_nhr | 241192 | 245664.48000 | 0.981794356270 | 0.981794356270 | 240/240 | yes | matched |
| 24 | df24-p2-a3-h1-g4 | ar_nhr_oneshot | 423062 | 431061.88000 | 0.981441458011 | 0.981441458011 | 46/46 | yes | matched |
| 25 | df24-p2-a3-h1-g4 | ar_rhd | 281320 | 288708.28000 | 0.974409185632 | 0.974409185632 | 144/144 | yes | matched |

The five canary runs and the 20 continuation runs all have final return code 0 and complete task statistics. `fullmesh24-ar-ring` has one resolved historical configuration-log failure on its first canary attempt; its final attempt is clean and complete, so the final row is `matched`, not `inconclusive`.

## Aggregate Targets

| metric | result | target/method | assessment |
| --- | --- | --- | --- |
| complete cases | 25/25 | all 25 complete and conclusive | pass |
| median accuracy | 0.979277745495 | >= 0.95 | pass |
| P10 accuracy | 0.966688807276 | >= 0.90; nearest-rank third-smallest of 25 | pass |
| complete-case accuracy >= 0.90 | 25/25 = 1.000000000000 | complete-case denominator | pass |
| strict 25-case pass rate | 25/25 = 1.000000000000 | fixed denominator 25 | pass |
| at least 23 cases >= 0.90 | 25/25 | >= 23/25 | pass |

The sorted valid accuracy list uses all 25 complete cases. The median is the 13th value after sorting; P10 is the preregistered nearest-rank value at rank `ceil(0.10*25)=3`, i.e. the third-smallest accuracy.

## By Topology

| topology | n | complete | median accuracy | mean accuracy | min-max accuracy | >=0.90 |
| --- | --- | --- | --- | --- | --- | --- |
| fullmesh24 | 5 | 5 | 0.981361221058 | 0.977433445471 | 0.968614069705 - 0.981383265728 | 5/5 |
| ring24 | 5 | 5 | 0.981361221058 | 0.975867073427 | 0.966688807276 - 0.981663963273 | 5/5 |
| ndfm4x6 | 5 | 5 | 0.979277745495 | 0.962849874888 | 0.900390880383 - 0.981399973536 | 5/5 |
| clos24-l4-s6 | 5 | 5 | 0.972099655433 | 0.962711765160 | 0.915515540509 - 0.981437327771 | 5/5 |
| df24-p2-a3-h1-g4 | 5 | 5 | 0.981441458011 | 0.977919564217 | 0.969403124368 - 0.982549696805 | 5/5 |

## By Algorithm

| algorithm | n | complete | median accuracy | mean accuracy | min-max accuracy | >=0.90 |
| --- | --- | --- | --- | --- | --- | --- |
| ar_fullmesh | 5 | 5 | 0.966688807276 | 0.944122484448 | 0.900390880383 - 0.969403124368 | 5/5 |
| ar_ring | 5 | 5 | 0.981361221058 | 0.979725860461 | 0.972099655433 - 0.982549696805 | 5/5 |
| ar_nhr | 5 | 5 | 0.981378743278 | 0.979199297150 | 0.971881677436 - 0.981794356270 | 5/5 |
| ar_nhr_oneshot | 5 | 5 | 0.981437327771 | 0.981423992765 | 0.981383265728 - 0.981457938780 | 5/5 |
| ar_rhd | 5 | 5 | 0.972624624650 | 0.972310088338 | 0.968163436747 - 0.974429927585 | 5/5 |

Because this is an `absolute-sweep`, these grouped results are descriptive absolute summaries; no control-relative delta or implicit baseline is introduced.

## Worst Case and Anomalies

- Worst accuracy: `ndfm4x6-ar-fullmesh` with accuracy `0.900390880383`, attainment `0.900390880383`, `T_TEN=24652 ns`, `T_sim=27379.22000 ns`.
- `T_TEN > T_sim` anomalies: none. All 25 cases have `T_TEN <= T_sim`.

## Conclusion

All 25 rows are complete and conclusive, and all 25 are `matched` against the preregistered per-case prediction of symmetric accuracy at least 0.90. The fixed-denominator strict 25-case pass rate is 1.0. The interaction-study result supports the preregistered accuracy targets for this exact joint configuration; it does not separately attribute effects to data size or visibility delay.

No experiment prediction, matrix row, command, ledger row, or project-level document was modified by this analysis.
