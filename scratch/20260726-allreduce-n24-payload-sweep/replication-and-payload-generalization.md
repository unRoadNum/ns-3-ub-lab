# 32 MiB Replication And Payload Generalization

## Evidence And Comparison Definition

- Prior package is read-only: `scratch/20260726-allreduce-n24-topology-algorithm-calibration/`.
- Current 32 MiB rows are paired by removing the `-s32m` suffix from each current case ID.
- Absolute difference is `|current - prior|`; percentage difference is `|current - prior| / |prior| * 100%`.
- Simulation time is `max(taskCompletesTime(us)) - min(taskStartTime(us))` in both rounds.
- Pre-registered replication success is evaluated on the four named pass predictions; the remaining 11 rows are reported for classification and numerical concordance.

## 32 MiB Pairwise Comparison

| topology | algorithm | prior theory_us | current theory_us | abs diff | pct diff | prior simulation_us | current simulation_us | abs diff | pct diff | prior attainment | current attainment | abs diff | pct diff | classifications | reproduction |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| FullMesh | ar_ring | 1286.713227 | 1286.713227 | 0.000000 | 0.000000% | 1322.869960 | 1322.869960 | 0.000000 | 0.000000% | 0.972668 | 0.972668 | 0.000000 | 0.000000% | pass / pass | exact-output-replication |
| FullMesh | ar_nhr | 1286.353227 | 1286.353227 | 0.000000 | 0.000000% | 1321.181800 | 1321.181800 | 0.000000 | 0.000000% | 0.973638 | 0.973638 | 0.000000 | 0.000000% | pass / pass | exact-output-replication |
| FullMesh | ar_rhd | 2600.578480 | 2600.578480 | 0.000000 | 0.000000% | 2760.725920 | 2760.725920 | 0.000000 | 0.000000% | 0.941991 | 0.941991 | 0.000000 | 0.000000% | pass / pass | exact-output-replication |
| Physical Ring | ar_ring | 1286.713227 | 1286.713227 | 0.000000 | 0.000000% | 1322.869960 | 1322.869960 | 0.000000 | 0.000000% | 0.972668 | 0.972668 | 0.000000 | 0.000000% | pass / pass | exact-output-replication |
| Physical Ring | ar_nhr | 1286.353227 | 1286.353227 | 0.000000 | 0.000000% | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | failed-incomplete / failed-incomplete | same-incomplete-outcome |
| Physical Ring | ar_rhd | 2600.578480 | 2600.578480 | 0.000000 | 0.000000% | 9822.056780 | 9822.056780 | 0.000000 | 0.000000% | 0.264769 | 0.264769 | 0.000000 | 0.000000% | below-target / below-target | exact-output-replication |
| nDFM 4x6 | ar_ring | 1286.713227 | 1286.713227 | 0.000000 | 0.000000% | 2468.252240 | 2468.252240 | 0.000000 | 0.000000% | 0.521305 | 0.521305 | 0.000000 | 0.000000% | below-target / below-target | exact-output-replication |
| nDFM 4x6 | ar_nhr | 1286.353227 | 1286.353227 | 0.000000 | 0.000000% | 2635.823360 | 2635.823360 | 0.000000 | 0.000000% | 0.488027 | 0.488027 | 0.000000 | 0.000000% | below-target / below-target | exact-output-replication |
| nDFM 4x6 | ar_rhd | 2600.578480 | 2600.578480 | 0.000000 | 0.000000% | 3908.125540 | 3908.125540 | 0.000000 | 0.000000% | 0.665429 | 0.665429 | 0.000000 | 0.000000% | below-target / below-target | exact-output-replication |
| Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_ring | 1286.713227 | 1286.713227 | 0.000000 | 0.000000% | 1442.394180 | 1442.394180 | 0.000000 | 0.000000% | 0.892068 | 0.892068 | 0.000000 | 0.000000% | below-target / below-target | exact-output-replication |
| Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_nhr | 1286.353227 | 1286.353227 | 0.000000 | 0.000000% | 1886.000140 | 1886.000140 | 0.000000 | 0.000000% | 0.682054 | 0.682054 | 0.000000 | 0.000000% | below-target / below-target | exact-output-replication |
| Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_rhd | 2600.578480 | 2600.578480 | 0.000000 | 0.000000% | 4709.845520 | 4709.845520 | 0.000000 | 0.000000% | 0.552158 | 0.552158 | 0.000000 | 0.000000% | below-target / below-target | exact-output-replication |
| Dragonfly p=2/a=3/h=1/g=4 | ar_ring | 1286.713227 | 1286.713227 | 0.000000 | 0.000000% | 2647.820520 | 2647.820520 | 0.000000 | 0.000000% | 0.485952 | 0.485952 | 0.000000 | 0.000000% | below-target / below-target | exact-output-replication |
| Dragonfly p=2/a=3/h=1/g=4 | ar_nhr | 1286.353227 | 1286.353227 | 0.000000 | 0.000000% | 4651.746500 | 4651.746500 | 0.000000 | 0.000000% | 0.276531 | 0.276531 | 0.000000 | 0.000000% | below-target / below-target | exact-output-replication |
| Dragonfly p=2/a=3/h=1/g=4 | ar_rhd | 2600.578480 | 2600.578480 | 0.000000 | 0.000000% | 4967.980320 | 4967.980320 | 0.000000 | 0.000000% | 0.523468 | 0.523468 | 0.000000 | 0.000000% | below-target / below-target | exact-output-replication |

## Replication Decision

- Primary replication prediction: 4/4 named rows pass again.
- Complete numeric reproduction: 14/14 complete pairs have zero theory, simulation, and attainment differences and byte-identical `task_statistics.csv`.
- Classification concordance: 15/15 pairs have the same classification.
- Physical Ring `ar_nhr` is failed-incomplete in both rounds, so it reproduces the incomplete outcome but provides no numerical simulation-time or attainment comparison.
- Conclusion: the registered 32 MiB outcome is successfully reproduced. This is an outcome and classification reproduction; it is not a five-file byte-identical input reproduction.

Input qualification:

- `node.csv`, `topology.csv`, `routing_table.csv`, and `traffic.csv` are byte-identical for all 15 pairs.
- `network_attribute.txt` differs in three defaults: prior/current `UbLink::Delay` is `+0ns`/`10ns`, `UbPort::UbDataRate` is `400000000000bps`/`400Gbps`, and `UbSwitch::InPortProcessingDelay` is `+0ns`/`1ns`.
- The explicit per-link and per-node case files are identical and all 14 complete task-statistics files are byte-identical. The comparison therefore demonstrates identical observed outputs for these runs, but does not claim that differing defaults are irrelevant in every possible case.

## Payload Attainment And Gap Shape

Gap is `T_simulation - T_theory`. The descriptive linearity flag uses the 4 MiB deviation from the line through 64 KiB and 32 MiB, normalized by endpoint gap growth. A ratio at or below 10% is labeled approximately linear. This is a transparent post-run descriptor, not a pre-registered hypothesis test.

| topology | algorithm | attainment 64K / 4M / 32M | gap_us 64K / 4M / 32M | midpoint deviation ratio | R2 | shape |
|---|---|---|---|---:|---:|---|
| FullMesh | ar_ring | 0.541864 / 0.961440 / 0.972668 | 2.512947 / 6.466867 / 36.156733 | 0.576% | 0.999969 | approximately-linear |
| FullMesh | ar_nhr | 0.802582 / 0.970815 / 0.973638 | 0.642547 / 4.836467 / 34.828573 | 0.061% | 1.000000 | approximately-linear |
| FullMesh | ar_rhd | 0.907203 / 0.939935 / 0.941991 | 0.530780 / 20.779500 / 160.147440 | 0.357% | 0.999988 | approximately-linear |
| Physical Ring | ar_ring | 0.541864 / 0.961440 / 0.972668 | 2.512947 / 6.466867 / 36.156733 | 0.576% | 0.999969 | approximately-linear |
| Physical Ring | ar_nhr | 0.318282 / 0.429844 / n/a | 5.595007 / 213.397087 / n/a | n/a | n/a | incomplete |
| Physical Ring | ar_rhd | 0.257878 / 0.265183 / 0.264769 | 14.933000 / 901.034920 / 7221.478300 | 0.033% | 1.000000 | approximately-linear |
| nDFM 4x6 | ar_ring | 0.292636 / 0.517208 / 0.521305 | 7.184467 / 150.512307 / 1181.539013 | 0.124% | 0.999999 | approximately-linear |
| nDFM 4x6 | ar_nhr | 0.428105 / 0.486932 / 0.488027 | 3.489587 / 169.516787 / 1349.470133 | 0.006% | 1.000000 | approximately-linear |
| nDFM 4x6 | ar_rhd | 0.586330 / 0.665849 / 0.665429 | 3.661000 / 163.183020 / 1307.547060 | 0.094% | 0.999999 | approximately-linear |
| Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_ring | 0.154584 / 0.793395 / 0.892068 | 16.254987 / 41.988227 / 155.680953 | 6.128% | 0.996283 | approximately-linear |
| Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_nhr | 0.331903 / 0.672251 / 0.682054 | 5.258207 / 78.436187 / 599.646913 | 0.017% | 1.000000 | approximately-linear |
| Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_rhd | 0.413765 / 0.549558 / 0.552158 | 7.352000 / 266.522000 / 2109.267040 | 0.001% | 1.000000 | approximately-linear |
| Dragonfly p=2/a=3/h=1/g=4 | ar_ring | 0.123325 / 0.466476 / 0.485952 | 21.128407 / 184.417707 / 1361.107293 | 0.143% | 0.999998 | approximately-linear |
| Dragonfly p=2/a=3/h=1/g=4 | ar_nhr | 0.221925 / 0.325696 / 0.276531 | 9.158487 / 333.081047 / 3365.393273 | 2.677% | 0.999340 | approximately-linear |
| Dragonfly p=2/a=3/h=1/g=4 | ar_rhd | 0.401915 / 0.526761 / 0.523468 | 7.721760 / 292.129860 / 2367.401840 | 0.276% | 0.999993 | approximately-linear |

- Attainment rises from 64 KiB to 4 MiB in all 15 blocks. This supports a declining relative contribution from payload-independent costs, but it does not identify which fixed cost is responsible.
- Four complete blocks decline from 4 MiB to 32 MiB: Physical Ring `ar_rhd`, nDFM `ar_rhd`, Dragonfly `ar_nhr`, and Dragonfly `ar_rhd`. The first two declines are below 0.0005 absolute attainment; they are recorded without causal interpretation.
- All 14 complete blocks have an approximately linear gap by the stated descriptor; the maximum midpoint-deviation ratio is 6.128% for Clos `ar_ring`. This is evidence consistent with a data-related additional cost, but three payload levels cannot identify a bottleneck link or prove a specific mechanism.
- Physical Ring `ar_nhr` has only two complete payload points and is marked incomplete for gap-shape assessment.

## Generalization Decision

- To 4 MiB: yes for the 90% classification conclusion. The same four combinations pass, and the other 11 are below target; among the 14 rows with complete 32 MiB timing, classification agrees 14/14. Numeric attainment is not identical and is generally lower at 4 MiB.
- To 64 KiB: no. Only FullMesh `ar_rhd` passes, while the other three combinations that pass at 32 MiB fall below 90%.
- Therefore the original N=24, 32 MiB conclusion generalizes to 4 MiB at the threshold-classification level, but not to 64 KiB and not as a claim of payload-independent numeric attainment.

## Missing Evidence

- More payload levels and repeated seeds/runs are needed to distinguish robust linear scaling from a three-point fit and quantify variance.
- Queue, flow-control, port, transport, scheduling, and phase-level traces are missing under `observability=minimal`; no specific topology, link, port, or protocol root cause can be named.
- Physical Ring `ar_nhr` still lacks a completed 32 MiB timing record.
- A normalized effective-parameter snapshot or explicit precedence audit would be needed to call the two packages strictly configuration-identical despite the three `network_attribute.txt` default differences.
- No directed diagnostic or rerun was initiated.
