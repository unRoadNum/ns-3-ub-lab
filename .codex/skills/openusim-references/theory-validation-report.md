# Theory Validation Report

<reference-hint>
<use-when>Use this reference when writing theory reports or comparing simulation results with theoretical bounds.</use-when>
<focus>Report fields, attainment definitions, anomaly checks, and user-facing summary style.</focus>
<keywords>theory report, validation report, attainment, simulation comparison, gap analysis</keywords>
</reference-hint>

## Contents

- Pre-Run Report Fields
- Post-Run Comparison Fields
- Attainment Definitions
- Anomaly Rules
- Automatic Diagnosis
- User-Facing Summary Style
- Artifact Contract
- Communication-Domain Matrix Reporting
- Experiment-Group Reporting

## Pre-Run Report Fields

A pre-run theory report should include:

- case path
- workload family and algorithm
- support level for the algorithm/model
- rank count and inferred bytes per rank
- model name
- theoretical completion-time lower bound
- bandwidth upper bounds with payload definitions
- bottleneck phase
- bottleneck resource
- route/multipath mode, including destination-port candidates for multi-port hosts
- intermediate-node delay coverage for both `DEVICE` and `SWITCH` rows
- resolved routing policy and per-phase solver
- whether SciPy was used
- explicit input coverage for topology, traffic, hardware, and algorithm configuration
- optional algorithm-only Ring sanity reference
- algorithm schedule validation status
- assumptions and limitations

## Post-Run Comparison Fields

A post-run validation report should include:

- theory summary source
- simulation output source
- theoretical completion-time lower bound
- simulated completion time
- completion-time attainment
- theoretical bandwidth upper bound
- simulated bandwidth
- bandwidth attainment
- anomaly flags
- likely gap categories when available
- deterministic automatic diagnosis status, findings, and missing evidence

## Attainment Definitions

Completion time is lower-is-better:

```text
completion_time_attainment = theory_completion_time_lower_bound / simulation_completion_time
```

Bandwidth is higher-is-better:

```text
bandwidth_attainment = simulation_bandwidth / theory_bandwidth_upper_bound
```

For consistent payload definitions, these two ratios should match when the same payload size is used.

## Anomaly Rules

If `simulation_completion_time < theory_completion_time_lower_bound`, mark the comparison as anomalous.

Check in this order:

1. time units
2. byte units
3. payload definition
4. rank count and bytes-per-rank inference
5. route parsing
6. phase dependency parsing
7. task makespan extraction
8. whether the theory bound used a conservative route assumption

If simulation is much slower than the bound, likely categories include:

- queueing/backpressure
- credit or flow-control waiting
- congestion-control behavior
- VL scheduling
- route hotspot
- protocol overhead
- packet spray or multipath behavior differing from the route assumption
- trace observability gaps

## Automatic Diagnosis

Every successful `post` run adds `automatic_diagnosis` to `validation_summary.json` and an `Automatic Diagnosis` section to `validation_report.md`.

The script always executes the diagnosis. Attainment bands classify the observed gap but never decide whether diagnosis runs. Required fields are:

- `executed`
- `status`
- `gap_class`
- expected and completed task counts
- largest comparable phase with theory time, simulation time, and slowdown
- theoretical bottleneck
- optional bottleneck run-average utilization
- `findings`
- `missing_evidence`

`findings` and `missing_evidence` are generated from fixed script rules, not Agent-authored analysis. `throughput.csv` is per-port-direction run-average evidence. A high matching `Tx` utilization may support link-capacity pressure as a contributor, but does not prove phase-local saturation or a complete root cause.

Write the Markdown report from the structured diagnosis on every run. Do not append to an existing report, and do not allow deeper result analysis to rewrite this file.

## Recommended User-Facing Summary

Pre-run summary:

```text
基于当前 case 输入，理论完成时间下界是 <T>，对应 <metric> 吞吐上界是 <BW>。瓶颈出现在 <phase/resource>。这个结果忽略协议开销、排队、流控等待和拥塞控制收敛，因此真实仿真通常不会快于它。
```

Post-run summary:

```text
仿真完成时间是 <T_sim>，理论下界是 <T_theory>，理论界达成率为 <ratio>。仿真吞吐达到理论上界的 <ratio>。主要差距优先从 <gap category> 排查。
```

## Artifact Contract

The stable producer command is `scripts/theory_validate.py`. Its reusable implementation lives in the `scripts/theory_validation/` package; report consumers must depend on the artifact fields below rather than internal module layout. Recorded `route_mode` values are `auto` or `fixed`.

Recommended files under `{case_dir}/output/`:

- `theory_summary.json`
- `theory_report.md`
- `validation_summary.json`
- `validation_summary.csv`
- `validation_report.md`

The Markdown report is for humans. The JSON/CSV files are for repeatable tooling and later analysis.

`theory_summary.json` must keep the following structured provenance fields:

- `input_coverage.network_topology`
- `input_coverage.network_traffic`
- `input_coverage.hardware_configuration`
- `input_coverage.algorithm_configuration`
- `routing_policy`, `route_mode`, `multipath_phase_count`, and `scipy_used`
- `algorithm_reference`

Each `phase_bounds` row records `route_solver`, candidate/multipath path counts, link and switch delay components, and traffic release-delay bounds. In this version, `schedule_validation` must be `not-performed`; do not imply that an `ar_ring` label proves Ring schedule conformance.

## Communication-Domain Matrix Reporting

The communication-domain matrix builder writes experiment artifacts, not theory reports. When theory validation is requested, write the normal case-level theory artifacts under each generated case's own `output/` directory. Consume that case's complete `traffic.csv`; do not emit isolated per-domain sweep summaries or rank layouts inside the theory stage.

An optional `baseline_size` belongs to `matrix.yaml`. It may guide later cross-case analysis but does not change the case-level theory artifact schema. For `absolute-sweep`, report absolute theory values per case and do not invent a control-relative speedup.

## Experiment-Group Reporting

For `experiment-group`, write these files under each case's own `output/` directory. Iterate the existing case-level `theory_validate.py` command in `matrix.yaml` order and reconstruct the user-facing table in conversation from each case's `theory_summary.json`.

Do not add `theory_validate_group.py`, shared `theory_summary.json`, or shared `validation_summary.*` files at the package root. Record only per-case status, artifact path, and failure in `run-ledger.md`. One case failure does not abort later rows and does not automatically remove that case from execution.

The table is descriptive, not a pruning policy. Show the stable `case_id`, readable matrix fields, theory values, bottleneck, and status; do not automatically rank or recommend cases. After the table, the user names any exact IDs to skip, and the resulting partition is stored only in `execution-selection.yaml`.
