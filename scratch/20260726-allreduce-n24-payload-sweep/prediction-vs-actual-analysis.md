# Prediction vs Actual Analysis

## Scope And Evidence

- Comparison mode: `absolute-sweep`; no implicit baseline is introduced.
- Matrix: 45 sweep cases in `matrix.yaml` order, grouped into 15 topology-algorithm blocks.
- Theory time: theory-derived from each `output/theory_summary.json`.
- Simulation time: trace-derived from each `output/task_statistics.csv` as `max(taskCompletesTime(us)) - min(taskStartTime(us))`.
- Attainment and task completeness: validation-derived from each `output/validation_summary.json`.
- Execution failure status: log-derived from `run-ledger.md`.
- Consistency check: all 44 complete makespans and attainments were independently recalculated from the requested raw artifacts; no mismatch was found.

## Overall Result

| metric | numerator / denominator | value |
|---|---:|---:|
| completion_rate | 44 / 45 | 97.78% |
| conditional_attainment_rate | 9 / 44 complete cases | 20.45% |
| strict_overall_pass_rate | 9 / 45 matrix cases | 20.00% |

The 90% tightness criterion is not achieved across the experiment matrix: only 9 of 44 complete cases pass, and only 9 of all 45 planned cases pass under the strict rule.

Payload slices:

| payload | complete | pass | conditional pass rate | strict pass rate |
|---|---:|---:|---:|---:|
| 64 KiB | 15/15 | 1 | 6.67% | 6.67% |
| 4 MiB | 15/15 | 4 | 26.67% | 26.67% |
| 32 MiB | 14/15 | 4 | 28.57% | 26.67% |

The four pre-registered 32 MiB replication rows all pass. The same four combinations also pass at 4 MiB, so that bounded four-combination conclusion extends to 4 MiB. At 64 KiB only FullMesh `ar_rhd` passes, so the 32 MiB conclusion does not extend to 64 KiB.

## Pre-Registered Predictions

| prediction | actual | assessment |
|---|---|---|
| Theory and simulation time increase with payload in every complete block | All 14 complete blocks increase for both measures; Physical Ring `ar_nhr` lacks 32 MiB timing | matched for complete blocks; one block inconclusive |
| FullMesh all algorithms and Physical Ring `ar_ring` have nondecreasing attainment | All four blocks increase at both payload transitions | matched, 4/4 blocks |
| Four named 32 MiB replication rows pass | FullMesh `ar_ring`, `ar_nhr`, `ar_rhd` and Physical Ring `ar_ring` all pass | matched, 4/4 rows |
| Other complete non-FullMesh rows are below same-size FullMesh for the same algorithm | 32/32 evaluable predicted comparisons are below FullMesh; Ring `ar_nhr` 32 MiB is incomplete | matched where evaluable; one row inconclusive |
| 64 KiB may have lower attainment | 64 KiB is below 4 MiB in all 15 blocks | observed pattern matches; fixed-overhead cause remains unproven |
| Physical Ring `ar_nhr` remains in matrix and fails only after actual execution failure | 64 KiB and 4 MiB complete below target; 32 MiB reaches the 300 s timeout | matched procedural handling; 32 MiB outcome inconclusive |
| Complete rows above 1.00 are theory-bound anomalies | No complete row exceeds 1.00 | no anomaly observed |
| N=24 `ar_rhd` uses non-power-of-two branch | All 15 `ar_rhd` theory summaries report `recursive_halving_doubling_non_power_of_two` | matched, 15/15 rows |

Row-level prediction status: matched=44, partially_matched=0, mismatched=0, inconclusive=1.

## Block Attainment Trends

| topology | algorithm | 64 KiB | 4 MiB | 32 MiB | transitions | prediction assessment |
|---|---|---:|---:|---:|---|---|
| FullMesh | ar_ring | 0.541864 | 0.961440 | 0.972668 | up, up | matched: pre-registered nondecreasing attainment trend |
| FullMesh | ar_nhr | 0.802582 | 0.970815 | 0.973638 | up, up | matched: pre-registered nondecreasing attainment trend |
| FullMesh | ar_rhd | 0.907203 | 0.939935 | 0.941991 | up, up | matched: pre-registered nondecreasing attainment trend |
| Physical Ring | ar_ring | 0.541864 | 0.961440 | 0.972668 | up, up | matched: pre-registered nondecreasing attainment trend |
| Physical Ring | ar_nhr | 0.318282 | 0.429844 | n/a | up, incomplete | inconclusive: 32 MiB timeout |
| Physical Ring | ar_rhd | 0.257878 | 0.265183 | 0.264769 | up, down | matched: complete rows below same-size FullMesh |
| nDFM 4x6 | ar_ring | 0.292636 | 0.517208 | 0.521305 | up, up | matched: complete rows below same-size FullMesh |
| nDFM 4x6 | ar_nhr | 0.428105 | 0.486932 | 0.488027 | up, up | matched: complete rows below same-size FullMesh |
| nDFM 4x6 | ar_rhd | 0.586330 | 0.665849 | 0.665429 | up, down | matched: complete rows below same-size FullMesh |
| Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_ring | 0.154584 | 0.793395 | 0.892068 | up, up | matched: complete rows below same-size FullMesh |
| Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_nhr | 0.331903 | 0.672251 | 0.682054 | up, up | matched: complete rows below same-size FullMesh |
| Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_rhd | 0.413765 | 0.549558 | 0.552158 | up, up | matched: complete rows below same-size FullMesh |
| Dragonfly p=2/a=3/h=1/g=4 | ar_ring | 0.123325 | 0.466476 | 0.485952 | up, up | matched: complete rows below same-size FullMesh |
| Dragonfly p=2/a=3/h=1/g=4 | ar_nhr | 0.221925 | 0.325696 | 0.276531 | up, down | matched: complete rows below same-size FullMesh |
| Dragonfly p=2/a=3/h=1/g=4 | ar_rhd | 0.401915 | 0.526761 | 0.523468 | up, down | matched: complete rows below same-size FullMesh |

All 15 blocks rise from 64 KiB to 4 MiB. From 4 MiB to 32 MiB, 10 complete blocks rise, Physical Ring `ar_rhd`, nDFM `ar_rhd`, Dragonfly `ar_nhr`, and Dragonfly `ar_rhd` decline, and Physical Ring `ar_nhr` is incomplete. The two `ar_rhd` declines outside Dragonfly are less than 0.0005 absolute attainment; this report records the direction without assigning a cause.

## Experiment Matrix And Per-Payload Results

### 64 KiB

| case_id | topology | algorithm | theory_us | simulation_us | attainment | tasks | execution | classification | prediction |
|---|---|---|---:|---:|---:|---:|---|---|---|
| fullmesh-ar-ring-s64k | FullMesh | ar_ring | 2.972213 | 5.485160 | 0.541864 | 1104/1104 | success | below-target | matched |
| fullmesh-ar-nhr-s64k | FullMesh | ar_nhr | 2.612213 | 3.254760 | 0.802582 | 240/240 | success | below-target | matched |
| fullmesh-ar-rhd-s64k | FullMesh | ar_rhd | 5.189040 | 5.719820 | 0.907203 | 144/144 | success | pass | matched |
| ring-ar-ring-s64k | Physical Ring | ar_ring | 2.972213 | 5.485160 | 0.541864 | 1104/1104 | success | below-target | matched |
| ring-ar-nhr-s64k | Physical Ring | ar_nhr | 2.612213 | 8.207220 | 0.318282 | 240/240 | success | below-target | matched |
| ring-ar-rhd-s64k | Physical Ring | ar_rhd | 5.189040 | 20.122040 | 0.257878 | 144/144 | success | below-target | matched |
| ndfm4x6-ar-ring-s64k | nDFM 4x6 | ar_ring | 2.972213 | 10.156680 | 0.292636 | 1104/1104 | success | below-target | matched |
| ndfm4x6-ar-nhr-s64k | nDFM 4x6 | ar_nhr | 2.612213 | 6.101800 | 0.428105 | 240/240 | success | below-target | matched |
| ndfm4x6-ar-rhd-s64k | nDFM 4x6 | ar_rhd | 5.189040 | 8.850040 | 0.586330 | 144/144 | success | below-target | matched |
| clos4l6s6hpl-ar-ring-s64k | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_ring | 2.972213 | 19.227200 | 0.154584 | 1104/1104 | success | below-target | matched |
| clos4l6s6hpl-ar-nhr-s64k | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_nhr | 2.612213 | 7.870420 | 0.331903 | 240/240 | success | below-target | matched |
| clos4l6s6hpl-ar-rhd-s64k | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_rhd | 5.189040 | 12.541040 | 0.413765 | 144/144 | success | below-target | matched |
| df-p2a3h1g4-ar-ring-s64k | Dragonfly p=2/a=3/h=1/g=4 | ar_ring | 2.972213 | 24.100620 | 0.123325 | 1104/1104 | success | below-target | matched |
| df-p2a3h1g4-ar-nhr-s64k | Dragonfly p=2/a=3/h=1/g=4 | ar_nhr | 2.612213 | 11.770700 | 0.221925 | 240/240 | success | below-target | matched |
| df-p2a3h1g4-ar-rhd-s64k | Dragonfly p=2/a=3/h=1/g=4 | ar_rhd | 5.189040 | 12.910800 | 0.401915 | 144/144 | success | below-target | matched |

### 4 MiB

| case_id | topology | algorithm | theory_us | simulation_us | attainment | tasks | execution | classification | prediction |
|---|---|---|---:|---:|---:|---:|---|---|---|
| fullmesh-ar-ring-s4m | FullMesh | ar_ring | 161.241653 | 167.708520 | 0.961440 | 1104/1104 | success | pass | matched |
| fullmesh-ar-nhr-s4m | FullMesh | ar_nhr | 160.881653 | 165.718120 | 0.970815 | 240/240 | success | pass | matched |
| fullmesh-ar-rhd-s4m | FullMesh | ar_rhd | 325.168560 | 345.948060 | 0.939935 | 144/144 | success | pass | matched |
| ring-ar-ring-s4m | Physical Ring | ar_ring | 161.241653 | 167.708520 | 0.961440 | 1104/1104 | success | pass | matched |
| ring-ar-nhr-s4m | Physical Ring | ar_nhr | 160.881653 | 374.278740 | 0.429844 | 240/240 | success | below-target | matched |
| ring-ar-rhd-s4m | Physical Ring | ar_rhd | 325.168560 | 1226.203480 | 0.265183 | 144/144 | success | below-target | matched |
| ndfm4x6-ar-ring-s4m | nDFM 4x6 | ar_ring | 161.241653 | 311.753960 | 0.517208 | 1104/1104 | success | below-target | matched |
| ndfm4x6-ar-nhr-s4m | nDFM 4x6 | ar_nhr | 160.881653 | 330.398440 | 0.486932 | 240/240 | success | below-target | matched |
| ndfm4x6-ar-rhd-s4m | nDFM 4x6 | ar_rhd | 325.168560 | 488.351580 | 0.665849 | 144/144 | success | below-target | matched |
| clos4l6s6hpl-ar-ring-s4m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_ring | 161.241653 | 203.229880 | 0.793395 | 1104/1104 | success | below-target | matched |
| clos4l6s6hpl-ar-nhr-s4m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_nhr | 160.881653 | 239.317840 | 0.672251 | 240/240 | success | below-target | matched |
| clos4l6s6hpl-ar-rhd-s4m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_rhd | 325.168560 | 591.690560 | 0.549558 | 144/144 | success | below-target | matched |
| df-p2a3h1g4-ar-ring-s4m | Dragonfly p=2/a=3/h=1/g=4 | ar_ring | 161.241653 | 345.659360 | 0.466476 | 1104/1104 | success | below-target | matched |
| df-p2a3h1g4-ar-nhr-s4m | Dragonfly p=2/a=3/h=1/g=4 | ar_nhr | 160.881653 | 493.962700 | 0.325696 | 240/240 | success | below-target | matched |
| df-p2a3h1g4-ar-rhd-s4m | Dragonfly p=2/a=3/h=1/g=4 | ar_rhd | 325.168560 | 617.298420 | 0.526761 | 144/144 | success | below-target | matched |

### 32 MiB

| case_id | topology | algorithm | theory_us | simulation_us | attainment | tasks | execution | classification | prediction |
|---|---|---|---:|---:|---:|---:|---|---|---|
| fullmesh-ar-ring-s32m | FullMesh | ar_ring | 1286.713227 | 1322.869960 | 0.972668 | 1104/1104 | success | pass | matched |
| fullmesh-ar-nhr-s32m | FullMesh | ar_nhr | 1286.353227 | 1321.181800 | 0.973638 | 240/240 | success | pass | matched |
| fullmesh-ar-rhd-s32m | FullMesh | ar_rhd | 2600.578480 | 2760.725920 | 0.941991 | 144/144 | success | pass | matched |
| ring-ar-ring-s32m | Physical Ring | ar_ring | 1286.713227 | 1322.869960 | 0.972668 | 1104/1104 | success | pass | matched |
| ring-ar-nhr-s32m | Physical Ring | ar_nhr | 1286.353227 | n/a | n/a | n/a/240 | timeout | failed-incomplete | inconclusive |
| ring-ar-rhd-s32m | Physical Ring | ar_rhd | 2600.578480 | 9822.056780 | 0.264769 | 144/144 | success | below-target | matched |
| ndfm4x6-ar-ring-s32m | nDFM 4x6 | ar_ring | 1286.713227 | 2468.252240 | 0.521305 | 1104/1104 | success | below-target | matched |
| ndfm4x6-ar-nhr-s32m | nDFM 4x6 | ar_nhr | 1286.353227 | 2635.823360 | 0.488027 | 240/240 | success | below-target | matched |
| ndfm4x6-ar-rhd-s32m | nDFM 4x6 | ar_rhd | 2600.578480 | 3908.125540 | 0.665429 | 144/144 | success | below-target | matched |
| clos4l6s6hpl-ar-ring-s32m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_ring | 1286.713227 | 1442.394180 | 0.892068 | 1104/1104 | success | below-target | matched |
| clos4l6s6hpl-ar-nhr-s32m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_nhr | 1286.353227 | 1886.000140 | 0.682054 | 240/240 | success | below-target | matched |
| clos4l6s6hpl-ar-rhd-s32m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_rhd | 2600.578480 | 4709.845520 | 0.552158 | 144/144 | success | below-target | matched |
| df-p2a3h1g4-ar-ring-s32m | Dragonfly p=2/a=3/h=1/g=4 | ar_ring | 1286.713227 | 2647.820520 | 0.485952 | 1104/1104 | success | below-target | matched |
| df-p2a3h1g4-ar-nhr-s32m | Dragonfly p=2/a=3/h=1/g=4 | ar_nhr | 1286.353227 | 4651.746500 | 0.276531 | 240/240 | success | below-target | matched |
| df-p2a3h1g4-ar-rhd-s32m | Dragonfly p=2/a=3/h=1/g=4 | ar_rhd | 2600.578480 | 4967.980320 | 0.523468 | 144/144 | success | below-target | matched |

## Complete Exception Lists

### Theory-Bound Anomaly

- None.

### Below-Target

| case_id | attainment |
|---|---:|
| fullmesh-ar-ring-s64k | 0.541864 |
| fullmesh-ar-nhr-s64k | 0.802582 |
| ring-ar-ring-s64k | 0.541864 |
| ring-ar-nhr-s64k | 0.318282 |
| ring-ar-nhr-s4m | 0.429844 |
| ring-ar-rhd-s64k | 0.257878 |
| ring-ar-rhd-s4m | 0.265183 |
| ring-ar-rhd-s32m | 0.264769 |
| ndfm4x6-ar-ring-s64k | 0.292636 |
| ndfm4x6-ar-ring-s4m | 0.517208 |
| ndfm4x6-ar-ring-s32m | 0.521305 |
| ndfm4x6-ar-nhr-s64k | 0.428105 |
| ndfm4x6-ar-nhr-s4m | 0.486932 |
| ndfm4x6-ar-nhr-s32m | 0.488027 |
| ndfm4x6-ar-rhd-s64k | 0.586330 |
| ndfm4x6-ar-rhd-s4m | 0.665849 |
| ndfm4x6-ar-rhd-s32m | 0.665429 |
| clos4l6s6hpl-ar-ring-s64k | 0.154584 |
| clos4l6s6hpl-ar-ring-s4m | 0.793395 |
| clos4l6s6hpl-ar-ring-s32m | 0.892068 |
| clos4l6s6hpl-ar-nhr-s64k | 0.331903 |
| clos4l6s6hpl-ar-nhr-s4m | 0.672251 |
| clos4l6s6hpl-ar-nhr-s32m | 0.682054 |
| clos4l6s6hpl-ar-rhd-s64k | 0.413765 |
| clos4l6s6hpl-ar-rhd-s4m | 0.549558 |
| clos4l6s6hpl-ar-rhd-s32m | 0.552158 |
| df-p2a3h1g4-ar-ring-s64k | 0.123325 |
| df-p2a3h1g4-ar-ring-s4m | 0.466476 |
| df-p2a3h1g4-ar-ring-s32m | 0.485952 |
| df-p2a3h1g4-ar-nhr-s64k | 0.221925 |
| df-p2a3h1g4-ar-nhr-s4m | 0.325696 |
| df-p2a3h1g4-ar-nhr-s32m | 0.276531 |
| df-p2a3h1g4-ar-rhd-s64k | 0.401915 |
| df-p2a3h1g4-ar-rhd-s4m | 0.526761 |
| df-p2a3h1g4-ar-rhd-s32m | 0.523468 |

### Failed-Incomplete

- `ring-ar-nhr-s32m`: wall-clock timeout at 300 seconds; no complete `task_statistics.csv`; simulation time and attainment remain unavailable.

## Supported Conclusions And Limits

- Supported: payload strongly changes formula tightness for many blocks. The pass count rises from 1 at 64 KiB to 4 at 4 MiB and remains 4 among the 14 complete 32 MiB rows.
- Supported: the pre-registered FullMesh and Physical Ring `ar_ring` attainment trends match, and all four 32 MiB replication predictions pass.
- Supported as a pattern only: attainment rising from 64 KiB to 4 MiB is consistent with a declining relative contribution from costs omitted by the formula.
- Not supported as a root cause: the formula gap and minimal observability do not identify a topology path, queue, port, link, scheduler, flow-control mechanism, or protocol component.
- Missing evidence: queue/flow-control traces, phase-level completion decomposition, path/link utilization, scheduling-delay evidence, and a completed Physical Ring `ar_nhr` 32 MiB timing record.
- No rerun or directed diagnosis was initiated by this analysis.
