# Prediction vs Actual Analysis

## Scope And Evidence

- Generated: `2026-07-27T15:25:20+08:00`
- Comparison mode: `baseline`; each topology-algorithm block uses N=12 as control and N=40/N=84 as treatments.
- Theory time: theory-derived from each `output/theory_summary.json`.
- Simulation time: trace-derived from each `output/task_statistics.csv` as `max(taskCompletesTime(us)) - min(taskStartTime(us))`.
- Attainment and task completeness: validation-derived from each `output/validation_summary.json`.
- Execution status: log-derived from `run-ledger.md`; the current matrix result is 45 success after one explicitly authorized retry.
- Consistency check: all 45 makespans, task counts, theory inputs, and attainments were independently reproduced; all 45 `network_attribute.txt` files are identical.
- Prediction status is assigned at block level and repeated on all three rows belonging to that block.

## Overall Result

| metric | numerator / denominator | value |
|---|---:|---:|
| completion_rate | 45 / 45 | 100.00% |
| conditional_attainment_rate | 12 / 45 complete cases | 26.67% |
| strict_overall_pass_rate | 12 / 45 matrix cases | 26.67% |
| scaling-pass rate | 13 / 30 treatment rows | 43.33% |

Only 13/30 treatment rows and 6/15 complete blocks pass the <=10% scaling-error threshold at both N=40 and N=84. The formula therefore describes scale growth accurately for a bounded subset, not for the matrix as a whole.

## Absolute-Pass And Scaling-Pass Counts

| topology family | absolute-pass / 9 | scaling-pass / 6 treatments |
|---|---:|---:|
| FullMesh | 9/9 | 6/6 |
| Physical Ring | 3/9 | 2/6 |
| nDFM | 0/9 | 1/6 |
| Clos | 0/9 | 2/6 |
| Dragonfly | 0/9 | 2/6 |

| algorithm | absolute-pass / 15 | scaling-pass / 10 treatments |
|---|---:|---:|
| ar_ring | 6/15 | 6/10 |
| ar_nhr | 3/15 | 4/10 |
| ar_rhd | 3/15 | 3/10 |

The only topology-algorithm combinations whose N=12, N=40, and N=84 rows all reach absolute-pass are FullMesh with `ar_ring`, `ar_nhr`, or `ar_rhd`, and Physical Ring with `ar_ring`.

## Block Scale Trends

| topology | algorithm | attainment N12 / N40 / N84 | N40 Fsim / Ftheory / error | N84 Fsim / Ftheory / error | scaling passes | prediction | observation |
|---|---|---|---|---|---|---|---|
| FullMesh | ar_ring | 0.968670 / 0.952885 / 0.939303 | 1.084860 / 1.067182 / 1.63% | 1.121151 / 1.087161 / 3.03% | 40, 84 | matched | Highest or tied-highest attainment at N=12/40/84. |
| FullMesh | ar_nhr | 0.971586 / 0.969980 / 0.968638 | 1.065625 / 1.063863 / 0.17% | 1.081552 / 1.078272 / 0.30% | 40, 84 | matched | Highest attainment at N=12/40/84. |
| FullMesh | ar_rhd | 0.941585 / 0.939100 / 0.938874 | 1.052891 / 1.050113 / 0.26% | 1.061563 / 1.058507 / 0.29% | 40, 84 | matched | Highest attainment at N=12/40/84. |
| Physical Ring | ar_ring | 0.968670 / 0.952885 / 0.939303 | 1.084860 / 1.067182 / 1.63% | 1.121151 / 1.087161 / 3.03% | 40, 84 | matched | All three rows are absolute-pass and tie FullMesh; both treatment scaling errors are <=10%. |
| Physical Ring | ar_nhr | 0.535064 / 0.376350 / 0.299344 | 1.512512 / 1.063863 / 29.66% | 1.927359 / 1.078272 / 44.05% | none | matched | Simulation growth exceeds formula growth at N=40 and N=84. |
| Physical Ring | ar_rhd | 0.461789 / 0.147024 / 0.077826 | 3.298296 / 1.050113 / 68.16% | 6.280726 / 1.058507 / 83.15% | none | matched | Simulation growth exceeds formula growth at N=40 and N=84. |
| nDFM | ar_ring | 0.560080 / 0.494000 / 0.479581 | 1.209932 / 1.067182 / 11.80% | 1.269644 / 1.087161 / 14.37% | none | mismatched | Attainment decreases at both scale transitions; the suggested non-monotonic exception does not appear. |
| nDFM | ar_nhr | 0.616753 / 0.509307 / 0.486809 | 1.288302 / 1.063863 / 17.42% | 1.366094 / 1.078272 / 21.07% | none | mismatched | Attainment decreases at both scale transitions; the suggested non-monotonic exception does not appear. |
| nDFM | ar_rhd | 0.823705 / 0.750358 / 0.637418 | 1.152760 / 1.050113 / 8.90% | 1.367857 / 1.058507 / 22.62% | 40 | mismatched | Attainment decreases at both scale transitions; the suggested non-monotonic exception does not appear. |
| Clos | ar_ring | 0.852565 / 0.743144 / 0.638500 | 1.224314 / 1.067182 / 12.83% | 1.451645 / 1.087161 / 25.11% | none | partially_matched | The fixed-four-spine/increasing-leaf construction is confirmed, but no quantitative timing direction was preregistered. |
| Clos | ar_nhr | 0.558562 / 0.534332 / 0.518092 | 1.112105 / 1.063863 / 4.34% | 1.162500 / 1.078272 / 7.25% | 40, 84 | partially_matched | The fixed-four-spine/increasing-leaf construction is confirmed, but no quantitative timing direction was preregistered. |
| Clos | ar_rhd | 0.722361 / 0.477290 / 0.459640 | 1.589308 / 1.050113 / 33.93% | 1.663531 / 1.058507 / 36.37% | none | partially_matched | The fixed-four-spine/increasing-leaf construction is confirmed, but no quantitative timing direction was preregistered. |
| Dragonfly | ar_ring | 0.451949 / 0.453225 / 0.417805 | 1.064179 / 1.067182 / 0.28% | 1.176008 / 1.087161 / 7.55% | 40, 84 | partially_matched | Algorithm-dependent scale behavior is observed, but strengthen had no preregistered numeric test. |
| Dragonfly | ar_nhr | 0.321134 / 0.286833 / 0.279357 | 1.191083 / 1.063863 / 10.68% | 1.239523 / 1.078272 / 13.01% | none | partially_matched | Algorithm-dependent scale behavior is observed, but strengthen had no preregistered numeric test. |
| Dragonfly | ar_rhd | 0.648812 / 0.227575 / 0.210080 | 2.993854 / 1.050113 / 64.92% | 3.269100 / 1.058507 / 67.62% | none | partially_matched | Algorithm-dependent scale behavior is observed, but strengthen had no preregistered numeric test. |

## Pre-Registered Predictions

| prediction | actual | assessment |
|---|---|---|
| FullMesh has highest or near-highest tightness for all algorithms and scales | It is highest, or tied with Physical Ring `ar_ring`, in all 9 comparisons; all 9 rows are absolute-pass | matched |
| Physical Ring + `ar_ring` retains high tightness | Attainment is 0.968670, 0.952885, and 0.939303; all rows are absolute-pass and both treatments are scaling-pass | matched |
| Physical Ring + `ar_nhr`/`ar_rhd` simulation growth may exceed formula growth | N=84 scaling errors are 44.05% and 83.15%, respectively | matched |
| nDFM attainment need not decrease monotonically | All three algorithms decrease monotonically at both N transitions | mismatched |
| Clos scales through more leaves with four fixed spines | Input construction matches, but the prediction has no quantitative timing direction | partially_matched |
| Dragonfly topology-algorithm interaction strengthens as groups grow | Scale behavior is algorithm-dependent, especially `ar_rhd`, but strengthen lacks a preregistered numeric test and other Dragonfly structure changes with N | partially_matched |
| All Physical Ring `ar_nhr` rows remain and fail only after actual failure | All three rows remained in the matrix and completed | matched |
| Complete attainment above 1.00 triggers anomaly checks | No row exceeds 1.00; the trigger was not reached | matched conditional procedure, no anomaly observed |

Row-level prediction status: matched=`18`, partially_matched=`18`, mismatched=`9`, inconclusive=`0`. Overall preregistration status: `partially_matched`.

## All 45 Cases

Control rows use zero deltas, factors of 1.0, and zero scaling error by definition; they are not counted as scaling-pass.

### N=12

| case_id | role | topology | algorithm | theory_us | dTheory us / % | Ftheory | simulation_us | dSimulation us / % | Fsim | scale error | scaling | attainment | absolute | prediction |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---|---|
| fullmesh-ar-ring-n012 | control | FullMesh | ar_ring | 154.011147 | 0.000000 / 0.00% | 1.000000 | 158.992360 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.968670 | absolute-pass | matched |
| fullmesh-ar-nhr-n012 | control | FullMesh | ar_nhr | 153.871147 | 0.000000 / 0.00% | 1.000000 | 158.371120 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.971586 | absolute-pass | matched |
| fullmesh-ar-rhd-n012 | control | FullMesh | ar_rhd | 314.662800 | 0.000000 / 0.00% | 1.000000 | 334.184220 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.941585 | absolute-pass | matched |
| ring-ar-ring-n012 | control | Physical Ring | ar_ring | 154.011147 | 0.000000 / 0.00% | 1.000000 | 158.992360 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.968670 | absolute-pass | matched |
| ring-ar-nhr-n012 | control | Physical Ring | ar_nhr | 153.871147 | 0.000000 / 0.00% | 1.000000 | 287.575460 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.535064 | below-target | matched |
| ring-ar-rhd-n012 | control | Physical Ring | ar_rhd | 314.662800 | 0.000000 / 0.00% | 1.000000 | 681.400140 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.461789 | below-target | matched |
| ndfm3x4-ar-ring-n012 | control | nDFM 3x4 | ar_ring | 154.011147 | 0.000000 / 0.00% | 1.000000 | 274.980680 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.560080 | below-target | mismatched |
| ndfm3x4-ar-nhr-n012 | control | nDFM 3x4 | ar_nhr | 153.871147 | 0.000000 / 0.00% | 1.000000 | 249.485820 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.616753 | below-target | mismatched |
| ndfm3x4-ar-rhd-n012 | control | nDFM 3x4 | ar_rhd | 314.662800 | 0.000000 / 0.00% | 1.000000 | 382.009260 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.823705 | below-target | mismatched |
| clos3l4s4hpl-ar-ring-n012 | control | Clos 3L x 4S x 4H/L | ar_ring | 154.011147 | 0.000000 / 0.00% | 1.000000 | 180.644500 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.852565 | below-target | partially_matched |
| clos3l4s4hpl-ar-nhr-n012 | control | Clos 3L x 4S x 4H/L | ar_nhr | 153.871147 | 0.000000 / 0.00% | 1.000000 | 275.477300 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.558562 | below-target | partially_matched |
| clos3l4s4hpl-ar-rhd-n012 | control | Clos 3L x 4S x 4H/L | ar_rhd | 314.662800 | 0.000000 / 0.00% | 1.000000 | 435.602980 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.722361 | below-target | partially_matched |
| df-p2a2h1g3-ar-ring-n012 | control | Dragonfly p=2/a=2/h=1/g=3 | ar_ring | 154.011147 | 0.000000 / 0.00% | 1.000000 | 340.770880 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.451949 | below-target | partially_matched |
| df-p2a2h1g3-ar-nhr-n012 | control | Dragonfly p=2/a=2/h=1/g=3 | ar_nhr | 153.871147 | 0.000000 / 0.00% | 1.000000 | 479.149780 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.321134 | below-target | partially_matched |
| df-p2a2h1g3-ar-rhd-n012 | control | Dragonfly p=2/a=2/h=1/g=3 | ar_rhd | 314.662800 | 0.000000 / 0.00% | 1.000000 | 484.982840 | 0.000000 / 0.00% | 1.000000 | 0.00% | control-not-scored | 0.648812 | below-target | partially_matched |

### N=40

| case_id | role | topology | algorithm | theory_us | dTheory us / % | Ftheory | simulation_us | dSimulation us / % | Fsim | scale error | scaling | attainment | absolute | prediction |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---|---|
| fullmesh-ar-ring-n040 | treatment | FullMesh | ar_ring | 164.357856 | 10.346709 / 6.72% | 1.067182 | 172.484520 | 13.492160 / 8.49% | 1.084860 | 1.63% | scaling-pass | 0.952885 | absolute-pass | matched |
| fullmesh-ar-nhr-n040 | treatment | FullMesh | ar_nhr | 163.697856 | 9.826709 / 6.39% | 1.063863 | 168.764160 | 10.393040 / 6.56% | 1.065625 | 0.17% | scaling-pass | 0.969980 | absolute-pass | matched |
| fullmesh-ar-rhd-n040 | treatment | FullMesh | ar_rhd | 330.431440 | 15.768640 / 5.01% | 1.050113 | 351.859540 | 17.675320 / 5.29% | 1.052891 | 0.26% | scaling-pass | 0.939100 | absolute-pass | matched |
| ring-ar-ring-n040 | treatment | Physical Ring | ar_ring | 164.357856 | 10.346709 / 6.72% | 1.067182 | 172.484520 | 13.492160 / 8.49% | 1.084860 | 1.63% | scaling-pass | 0.952885 | absolute-pass | matched |
| ring-ar-nhr-n040 | treatment | Physical Ring | ar_nhr | 163.697856 | 9.826709 / 6.39% | 1.063863 | 434.961240 | 147.385780 / 51.25% | 1.512512 | 29.66% | scaling-below-target | 0.376350 | below-target | matched |
| ring-ar-rhd-n040 | treatment | Physical Ring | ar_rhd | 330.431440 | 15.768640 / 5.01% | 1.050113 | 2247.459400 | 1566.059260 / 229.83% | 3.298296 | 68.16% | scaling-below-target | 0.147024 | below-target | matched |
| ndfm5x8-ar-ring-n040 | treatment | nDFM 5x8 | ar_ring | 164.357856 | 10.346709 / 6.72% | 1.067182 | 332.708000 | 57.727320 / 20.99% | 1.209932 | 11.80% | scaling-below-target | 0.494000 | below-target | mismatched |
| ndfm5x8-ar-nhr-n040 | treatment | nDFM 5x8 | ar_nhr | 163.697856 | 9.826709 / 6.39% | 1.063863 | 321.413120 | 71.927300 / 28.83% | 1.288302 | 17.42% | scaling-below-target | 0.509307 | below-target | mismatched |
| ndfm5x8-ar-rhd-n040 | treatment | nDFM 5x8 | ar_rhd | 330.431440 | 15.768640 / 5.01% | 1.050113 | 440.365040 | 58.355780 / 15.28% | 1.152760 | 8.90% | scaling-pass | 0.750358 | below-target | mismatched |
| clos10l4s4hpl-ar-ring-n040 | treatment | Clos 10L x 4S x 4H/L | ar_ring | 164.357856 | 10.346709 / 6.72% | 1.067182 | 221.165580 | 40.521080 / 22.43% | 1.224314 | 12.83% | scaling-below-target | 0.743144 | below-target | partially_matched |
| clos10l4s4hpl-ar-nhr-n040 | treatment | Clos 10L x 4S x 4H/L | ar_nhr | 163.697856 | 9.826709 / 6.39% | 1.063863 | 306.359780 | 30.882480 / 11.21% | 1.112105 | 4.34% | scaling-pass | 0.534332 | below-target | partially_matched |
| clos10l4s4hpl-ar-rhd-n040 | treatment | Clos 10L x 4S x 4H/L | ar_rhd | 330.431440 | 15.768640 / 5.01% | 1.050113 | 692.307440 | 256.704460 / 58.93% | 1.589308 | 33.93% | scaling-below-target | 0.477290 | below-target | partially_matched |
| df-p2a4h1g5-ar-ring-n040 | treatment | Dragonfly p=2/a=4/h=1/g=5 | ar_ring | 164.357856 | 10.346709 / 6.72% | 1.067182 | 362.641120 | 21.870240 / 6.42% | 1.064179 | 0.28% | scaling-pass | 0.453225 | below-target | partially_matched |
| df-p2a4h1g5-ar-nhr-n040 | treatment | Dragonfly p=2/a=4/h=1/g=5 | ar_nhr | 163.697856 | 9.826709 / 6.39% | 1.063863 | 570.706920 | 91.557140 / 19.11% | 1.191083 | 10.68% | scaling-below-target | 0.286833 | below-target | partially_matched |
| df-p2a4h1g5-ar-rhd-n040 | treatment | Dragonfly p=2/a=4/h=1/g=5 | ar_rhd | 330.431440 | 15.768640 / 5.01% | 1.050113 | 1451.967660 | 966.984820 / 199.39% | 2.993854 | 64.92% | scaling-below-target | 0.227575 | below-target | partially_matched |

### N=84

| case_id | role | topology | algorithm | theory_us | dTheory us / % | Ftheory | simulation_us | dSimulation us / % | Fsim | scale error | scaling | attainment | absolute | prediction |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---|---|
| fullmesh-ar-ring-n084 | treatment | FullMesh | ar_ring | 167.434872 | 13.423726 / 8.72% | 1.087161 | 178.254440 | 19.262080 / 12.12% | 1.121151 | 3.03% | scaling-pass | 0.939303 | absolute-pass | matched |
| fullmesh-ar-nhr-n084 | treatment | FullMesh | ar_nhr | 165.914872 | 12.043726 / 7.83% | 1.078272 | 171.286680 | 12.915560 / 8.16% | 1.081552 | 0.30% | scaling-pass | 0.968638 | absolute-pass | matched |
| fullmesh-ar-rhd-n084 | treatment | FullMesh | ar_rhd | 333.072880 | 18.410080 / 5.85% | 1.058507 | 354.757620 | 20.573400 / 6.16% | 1.061563 | 0.29% | scaling-pass | 0.938874 | absolute-pass | matched |
| ring-ar-ring-n084 | treatment | Physical Ring | ar_ring | 167.434872 | 13.423726 / 8.72% | 1.087161 | 178.254440 | 19.262080 / 12.12% | 1.121151 | 3.03% | scaling-pass | 0.939303 | absolute-pass | matched |
| ring-ar-nhr-n084 | treatment | Physical Ring | ar_nhr | 165.914872 | 12.043726 / 7.83% | 1.078272 | 554.261240 | 266.685780 / 92.74% | 1.927359 | 44.05% | scaling-below-target | 0.299344 | below-target | matched |
| ring-ar-rhd-n084 | treatment | Physical Ring | ar_rhd | 333.072880 | 18.410080 / 5.85% | 1.058507 | 4279.687820 | 3598.287680 / 528.07% | 6.280726 | 83.15% | scaling-below-target | 0.077826 | below-target | matched |
| ndfm7x12-ar-ring-n084 | treatment | nDFM 7x12 | ar_ring | 167.434872 | 13.423726 / 8.72% | 1.087161 | 349.127640 | 74.146960 / 26.96% | 1.269644 | 14.37% | scaling-below-target | 0.479581 | below-target | mismatched |
| ndfm7x12-ar-nhr-n084 | treatment | nDFM 7x12 | ar_nhr | 165.914872 | 12.043726 / 7.83% | 1.078272 | 340.821200 | 91.335380 / 36.61% | 1.366094 | 21.07% | scaling-below-target | 0.486809 | below-target | mismatched |
| ndfm7x12-ar-rhd-n084 | treatment | nDFM 7x12 | ar_rhd | 333.072880 | 18.410080 / 5.85% | 1.058507 | 522.534140 | 140.524880 / 36.79% | 1.367857 | 22.62% | scaling-below-target | 0.637418 | below-target | mismatched |
| clos21l4s4hpl-ar-ring-n084 | treatment | Clos 21L x 4S x 4H/L | ar_ring | 167.434872 | 13.423726 / 8.72% | 1.087161 | 262.231680 | 81.587180 / 45.16% | 1.451645 | 25.11% | scaling-below-target | 0.638500 | below-target | partially_matched |
| clos21l4s4hpl-ar-nhr-n084 | treatment | Clos 21L x 4S x 4H/L | ar_nhr | 165.914872 | 12.043726 / 7.83% | 1.078272 | 320.242320 | 44.765020 / 16.25% | 1.162500 | 7.25% | scaling-pass | 0.518092 | below-target | partially_matched |
| clos21l4s4hpl-ar-rhd-n084 | treatment | Clos 21L x 4S x 4H/L | ar_rhd | 333.072880 | 18.410080 / 5.85% | 1.058507 | 724.639040 | 289.036060 / 66.35% | 1.663531 | 36.37% | scaling-below-target | 0.459640 | below-target | partially_matched |
| df-p2a6h1g7-ar-ring-n084 | treatment | Dragonfly p=2/a=6/h=1/g=7 | ar_ring | 167.434872 | 13.423726 / 8.72% | 1.087161 | 400.749120 | 59.978240 / 17.60% | 1.176008 | 7.55% | scaling-pass | 0.417805 | below-target | partially_matched |
| df-p2a6h1g7-ar-nhr-n084 | treatment | Dragonfly p=2/a=6/h=1/g=7 | ar_nhr | 165.914872 | 12.043726 / 7.83% | 1.078272 | 593.917000 | 114.767220 / 23.95% | 1.239523 | 13.01% | scaling-below-target | 0.279357 | below-target | partially_matched |
| df-p2a6h1g7-ar-rhd-n084 | treatment | Dragonfly p=2/a=6/h=1/g=7 | ar_rhd | 333.072880 | 18.410080 / 5.85% | 1.058507 | 1585.457220 | 1100.474380 / 226.91% | 3.269100 | 67.62% | scaling-below-target | 0.210080 | below-target | partially_matched |

## Direct Answers

1. **Can the formulas accurately describe scale growth?** Not overall. They pass the <=10% trend criterion for 13/30 treatments and for both treatments in 6/15 blocks. By algorithm, scaling-pass counts are `ar_ring=6/10`, `ar_nhr=4/10`, and `ar_rhd=3/10`.
2. **Which combinations reach 90% absolute tightness?** FullMesh with all three algorithms and Physical Ring with `ar_ring`; every N row in those four blocks passes. No other combination has an absolute-pass row.
3. **Which combinations miss absolute tightness but retain <=10% scale error?** Clos + `ar_nhr` and Dragonfly + `ar_ring` pass scaling at both N=40 and N=84 while remaining below 0.90 attainment. nDFM + `ar_rhd` does so only at N=40, not N=84.
4. **Which N=12 to N=84 simulations grow materially faster than theory?** Using the preregistered >10% scaling-error boundary, the following nine blocks qualify:

| topology | algorithm | Fsim(84) | Ftheory(84) | scaling error |
|---|---|---:|---:|---:|
| Physical Ring | ar_nhr | 1.927359 | 1.078272 | 44.05% |
| Physical Ring | ar_rhd | 6.280726 | 1.058507 | 83.15% |
| nDFM | ar_ring | 1.269644 | 1.087161 | 14.37% |
| nDFM | ar_nhr | 1.366094 | 1.078272 | 21.07% |
| nDFM | ar_rhd | 1.367857 | 1.058507 | 22.62% |
| Clos | ar_ring | 1.451645 | 1.087161 | 25.11% |
| Clos | ar_rhd | 1.663531 | 1.058507 | 36.37% |
| Dragonfly | ar_nhr | 1.239523 | 1.078272 | 13.01% |
| Dragonfly | ar_rhd | 3.269100 | 1.058507 | 67.62% |

5. **Do results support the preregistered predictions?** Partially. FullMesh, Physical Ring `ar_ring`, and the faster-than-formula Ring `ar_nhr`/`ar_rhd` trends match. The nDFM non-monotonic suggestion is not observed. Clos is structurally consistent but lacks a quantitative prediction, and Dragonfly shows algorithm-dependent scaling without a preregistered numeric definition of strengthen.

## Exception Lists

- Current failed cases: none.
- Current timeout cases: none.
- Current incomplete cases: none.
- Theory-bound anomalies: none.
- Historical execution note: `fullmesh-ar-rhd-n012` had an initial runner interruption before simulator process creation; its explicitly authorized retry completed successfully, so its current result is complete and is not classified as failed.

## Evidence Boundaries

- Formula gaps do not identify a topology bottleneck, path, link, port, queue, scheduler, flow-control mechanism, or protocol root cause.
- FullMesh, nDFM, Clos, and Dragonfly change different structural attributes as N grows; cross-family differences are not a pure causal N effect.
- Wall-clock time and peak memory in `run-ledger.md` describe execution cost, not simulated network performance.
- The analysis uses complete timing only; missing evidence would be `inconclusive` rather than imputed.
- No rerun or detailed trace experiment was initiated by this analysis.
