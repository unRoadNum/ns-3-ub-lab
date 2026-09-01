---
name: openusim-theory-validate
description: Use when the user asks for TEN-based AllReduce algorithm ranking, supported AllReduce formulas or parameter meanings, direct formula calculations, prepared-case theory, or explicit theory-vs-simulation comparison.
---

# OpenUSim Theory Validate

## Overview

This skill has two independent responsibilities. TEN is the primary topology-aware coarse model for ranking prepared AllReduce algorithm cases. The formula validator is an on-demand alpha-beta calculator for symbolic formulas, numeric theory results, and explicit theory-vs-simulation comparison. Do not treat the two models as interchangeable.

TEN predicts an ordinal algorithm ranking. Its `total_time_ns` value is a deterministic ranking score used to order candidates, not a calibrated prediction of the simulator's wall-clock time. Formula artifacts may compare theoretical and simulated time, but TEN ranking analysis compares order and selection evidence instead of time error.

Use `S / beta` in every formula transfer term. The unchanged `--latency` CLI input maps to `alpha`; the unchanged `--bandwidth` CLI input accepts bit/s or Byte/s and is normalized to `beta` in Byte/s. Do not multiply the result by the number of equal, independent communication domains. Do not perform topology-aware path, phase, link, port, multipath, or bottleneck analysis in the formula model.

Read `../openusim-references/allreduce-theory-bounds.md` before answering a formula question or calculating a bound, and read `../openusim-references/theory-validation-report.md` before interpreting formula artifacts. For an experiment-group ranking request, also read `../openusim-references/controlled-experiment-method.md` and `../openusim-references/spec-rules.md`.

Completion criterion: a formula explanation returns the requested formula, applicability, parameter meanings, units, and model boundary without creating artifacts. A requested numeric formula calculation has formula-only artifacts under the case/output directory or selected direct output directory, or reports its exact input error. A requested formula-vs-simulation comparison has validation artifacts or an explicit missing-simulation error. A TEN ranking request has one ranking result per selection group, preserves every candidate row, and leaves execution selection for the user.

## When to Use

- The user asks which supported AllReduce algorithm is predicted to rank best for a prepared topology and experiment condition.
- The user asks for a TEN ranking across one or more prepared cases.
- The user asks for a supported AllReduce formula, parameter meaning, or applicability condition.
- The user requests a numeric formula result from direct inputs or one prepared case.
- The user explicitly asks to compare a formula result with completed simulation timing.

Do not use this skill to generate AllReduce traffic, execute `./ns3`, or attribute a TEN or formula result to a topology resource without trace, configuration, or log evidence.

## Request Classification

Classify the request before asking for inputs or touching case artifacts:

- `ten-algorithm-ranking`: rank prepared one-algorithm cases within each selection group. The group is defined by all experiment variables that must remain equal while comparing `allreduce_algorithm`; do not hard-code topology, data size, or any other factor as a universal grouping dimension.
- `formula-explanation`: return a symbolic formula, parameter meanings, units, applicability, and model boundary. Do not create or prepare a case, run a script, or require `N`, `S`, `alpha`, or `beta`.
- `direct-calculation`: collect `algorithm/N/S/alpha/beta` through the existing CLI-facing latency and bandwidth inputs, ask only for the smallest missing input, and run the direct formula command. Stay in Theory while the user supplies direct inputs.
- `case-pre`: calculate formula-only theory from one already prepared case, or accept explicit scalar overrides, only when the user requests theory first or a numeric formula result.
- `group-pre`: calculate formula-only theory independently for preparation-ready matrix rows only when the user explicitly requests group theory facts. This is not the default algorithm-selection flow.
- `case-post`: compare an existing formula artifact with completed simulation timing only when the user explicitly requests theory-vs-simulation comparison.

For one unnamed algorithm, ask only which supported algorithm or user-provided formula they mean; when presenting bounded choices, offer the three most relevant choices among `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, and `ar_rhd`, with the fourth choice reserved for user input. If the user asks for all supported formulas, return all five without asking. For `ar_rhd` without `N`, show both the power-of-two Halving-Doubling branch and the non-power-of-two Recursive Halving-Doubling branch. For `ar_rhd` with `N`, show the effective branch. Do not infer an algorithm from topology, scale, or a prior example.

## TEN Algorithm Ranking

Use this flow when the user wants to select an AllReduce algorithm for prepared experiment cases:

1. Read `matrix.yaml`, `run-ledger.md`, and every candidate case's `experiment-spec.md`.
2. Determine `selection_group` from the experiment claim. It is the tuple of experiment-variable values that must be equal for the candidate algorithms to be comparable. The method is generic and must not assume any particular number or name of factors.
3. Confirm that each case represents exactly one supported AllReduce algorithm and that the candidate cases in a group share the required controls. The case's own `experiment-spec.md` is the algorithm source when using `--algo auto`.
4. Require Run `execution_mode: prepare-only` before ranking. Preparation generates or verifies the case inputs and must not execute `./ns3 run`.
5. Partition the matrix into selection groups. Never pass cases from unrelated groups to one global TEN ranking.
6. For each group, invoke the existing evaluator with one case per candidate:

```bash
python .codex/skills/openusim-theory-validate/scripts/ten_theory_bound_ranker.py \
  --mode phase-dag --case-dirs <case_a> <case_b> ... \
  --algo auto --output-dir <group_output_dir>
```

7. Preserve every ranking row. Completed cases receive an ordinal rank; failed cases remain visible with their error and no rank. A partial group ranking is not a complete candidate result.
8. Present the ranking for each selection group and identify the TEN first-ranked candidate as a proposal, not as a proven actual optimum.
9. Ask the user which case IDs to execute. Write the complete partition to `execution-selection.yaml`; do not delete matrix rows or manifest commands.
10. Hand the selected package to Run `execution_mode: execute` only after the user has approved simulation.

TEN ranking outputs are group-scoped. The current MTU time-driven single-file evaluator writes one case-level `ten_summary.json` and, for a multi-case invocation, one `group_ranking.json` under the group output directory. A single case does not produce a ranking artifact. `group_ranking.json` keeps every case row and records the shared comparison contract. The evaluator accepts `--time-step-ns`, `--mtu-bytes`, `--endpoint-selection-seed`, and `--endpoint-injection-seed`; the last one controls only the stable initial order of device-source flows and is recorded in `ten_summary.json` and `group_ranking.json`. `ten_summary.json` also records the execution-only `advancement_model` and sparse runtime event counters.

The ranking artifact retains the evaluator's `total_time_ns` field for deterministic ordering and traceability. In user-facing analysis, describe it as a TEN ranking score. Do not compute a TEN-time-to-simulation-time attainment from it.

## Case Preparation Boundary

`prepare-only` is a Run execution mode, not a formula calculation. It generates or verifies the case inputs TEN needs, including `experiment-spec.md`, `node.csv`, `topology.csv`, `routing_table.csv`, `network_attribute.txt`, and `traffic.csv`, and records preparation status without executing `./ns3 run`.

For TEN algorithm selection, all candidate cases must be preparation-ready before ranking. For an ordinary single case with no TEN selection and no requested formula-first path, direct approved execution may use Run `execution_mode: execute`. Reusing an already prepared case may make `prepare-only` a verification pass rather than a regeneration pass.

## On-Demand Formula Validation

Use the formula validator only when the user requests a numeric theoretical result, explicitly asks for theory first, or explicitly asks for theory-vs-simulation comparison. A symbolic formula explanation uses the reference card and does not require a script or case.

### Pre-Run Formula Calculation

1. Prefer an already prepared case when one exists.
2. Resolve missing formula inputs from the case:
   - algorithm from `experiment-spec.md`
   - `N` from `experiment-spec.md` `comm_domain_size`
   - `S` from `experiment-spec.md` `data_size`
   - `beta` from a uniform `topology.csv` `bandwidth` column, converted to Byte/s
   - `alpha` from a uniform `topology.csv` `delay` column
3. Treat `topology.csv` only as the source of scalar `alpha` and `beta` proxies. Its delay is not measured communication-library startup overhead. Do not read `routing_table.csv`, `node.csv`, `network_attribute.txt`, or the `traffic.csv` phase DAG for the formula.
4. If topology bandwidths or delays are not uniform, require an explicit `--bandwidth` or `--latency` override. Do not choose a minimum, maximum, average, route, or path automatically.
5. Run the single stable script and inspect both generated artifacts.
6. Report the effective formula branch, `N/S/alpha/beta`, parameter sources, `sequential_rounds`, `communication_volume_bytes_per_rank`, completion lower bound, and per-rank bandwidth upper bound.
7. State that the model ignores route length, contention, protocol overhead, reduction compute, queueing, flow control, and congestion control.

Case-driven command:

```bash
python .codex/skills/openusim-theory-validate/scripts/theory_validate.py \
  --case-dir <case_dir> --mode pre
```

Direct formula command:

```bash
python .codex/skills/openusim-theory-validate/scripts/theory_validate.py \
  --mode pre --algo ar_ring --ranks 8 --bytes-per-rank 32MB \
  --bandwidth 400Gbps --latency 10ns --output-dir <output_dir>
```

CLI values override case-derived values and are recorded in `parameter_sources`.

### Single-Case Optional Formula-First Flow

Use this flow only when the user explicitly requests theory first for a supported AllReduce single case:

1. Verify that `experiment-spec.md` records the requested formula decision and preparation status.
2. Run the case-driven pre command and keep artifacts under the case's `output/` directory.
3. Record `theory_status`, `theory_artifact`, and any exact failure in `experiment-spec.md`.
4. Present the effective branch, `N/S/alpha/beta`, sources, lower bound, upper bound, and assumptions.
5. Ask separately whether to execute the simulation. A theory failure does not block a preparation-ready single case, but it must remain visible.
6. Hand the case to Run `execution_mode: execute` only after explicit simulation approval. A single case does not require `execution-selection.yaml`.

### Formula Selection

- For `ar_fullmesh`, use `T = 2 * alpha + 2 * (S / N) / beta` for every `N > 1`, report `communication_volume_bytes_per_rank = 2 * (N - 1) * S / N`, and record `effective_variant: mesh_reduce_scatter_allgather`.
- For `ar_ring`, use `T = 2 * (N - 1) * alpha + 2 * ((N - 1) / N) * (S / beta)` for every `N > 1`.
- For `ar_nhr`, set `k = ceil(log2(N))` and use `T = 2 * k * alpha + 2 * ((N - 1) / N) * (S / beta)`.
- For `ar_nhr_oneshot`, set `k = ceil(log2(N))`, use `T = 2 * k * alpha + 2 * k * (S / beta)`, and record `effective_variant: nhr_oneshot_binomial_tree`.
- For `ar_rhd` with power-of-two `N`, set `k = log2(N)`, use `T = 2 * k * alpha + 2 * ((N - 1) / N) * (S / beta)`, and record `effective_variant: halving_doubling_power_of_two`.
- For `ar_rhd` with non-power-of-two `N`, set `k = floor(log2(N))`, use `T = (2 + 2 * k) * alpha + 2 * (2 - 1 / 2^k) * (S / beta)`, and record `effective_variant: recursive_halving_doubling_non_power_of_two`.
- For `N = 1`, return the zero-communication branch.

Do not infer an algorithm from topology shape or rank count. `auto` is valid only when `experiment-spec.md` identifies exactly one supported algorithm.

### Explicit Post-Run Formula Comparison

Run post mode only when the user explicitly asks to compare a formula result with completed simulation output:

1. Require formula-only `output/theory_summary.json` and `output/task_statistics.csv` under the same case.
2. Compute simulation makespan as the latest completed task time minus the earliest task start.
3. Compare formula and simulation completion time with `completion_time_attainment = theory_time / simulation_time`.
4. Compare per-rank effective bandwidth using the same `S` payload definition.
5. Preserve incomplete task counts and flag simulation results faster than the theory result.
6. Keep the automatic check descriptive. It may report a gap, but it must not name a topology, route, phase, link, port, or root cause.
7. Store the deterministic classification in `automatic_diagnosis` with script-derived `findings` and `missing_evidence`.
8. Hand deeper gap interpretation to result analysis with traces, logs, and configuration evidence.

```bash
python .codex/skills/openusim-theory-validate/scripts/theory_validate.py \
  --case-dir <case_dir> --mode post
```

For an experiment group, an explicitly requested formula calculation may still run the case-level pre command independently in matrix order. Keep artifacts under each case, preserve failures, and do not use formula values to rank, recommend, or prune candidates.

## Stop And Ask

Stop and report the exact missing or ambiguous input when:

- a singular formula question does not identify an algorithm
- a numeric direct calculation is missing one of `algorithm/N/S/alpha/beta`
- a requested TEN ranking lacks prepared candidate cases or a determinable selection group
- a TEN candidate case does not identify exactly one supported algorithm
- `N < 1`, `S <= 0`, `beta <= 0`, or `alpha < 0`
- topology bandwidth or delay has multiple values and no scalar override was provided
- the workload is not `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, or `ar_rhd`
- post mode has no formula-only theory summary or no completed task timing
- a requested execution selection contains unknown or duplicate IDs, does not partition the matrix, or selects a preparation-failed case

## Artifact Contract

The formula implementation is the single `scripts/theory_validate.py` file. Do not add a topology-aware helper package, a multipath dependency, or `theory_validate_group.py`.

Formula case-local outputs are:

- pre: `output/theory_summary.json`, `output/theory_report.md`
- post: `output/validation_summary.json`, `output/validation_summary.csv`, `output/validation_report.md`

New formula summaries use schema version 3 with `cost_model: alpha-beta`, `alpha_ns`, `beta_bytes_per_second`, `sequential_rounds`, `communication_volume_bytes_per_rank`, startup and transfer components. Post mode requires a schema version 3 theory summary. For any older schema, require pre mode to regenerate the formula artifacts. Do not rewrite existing artifacts in place.

TEN case-local output is `ten_summary.json`. A multi-case TEN invocation additionally writes `group_ranking.json` under its group output directory. A single-case invocation does not write ranking files. `ten_summary.json` contains the MTU/time-step model parameters, routing metadata, validation status, runtime wallclock, sparse `advancement_model` metadata, event counters, and the deterministic `total_time_ns` ranking score.

For experiment groups, Plan owns the matrix and command manifest. Run owns case preparation and execution. TEN writes ranking artifacts for prepared selection groups. Formula validation writes only its case-local artifacts and explicit ledger facts. The complete user-approved execution partition remains in `execution-selection.yaml`.

## Handoff

Stay in this skill when:

- the user is asking which prepared AllReduce candidate ranks first within a selection group
- the user is asking for a formula explanation or supplying a missing direct formula input
- the next action is another formula calculation on resolved `algorithm/N/S/alpha/beta`
- the user is reviewing formula artifacts or an explicitly requested formula-vs-simulation comparison
- a prepared algorithm-selection group needs TEN ranking before execution selection

Hand off to `openusim-plan-experiment` when:

- the user explicitly wants to create or refine a case or selection matrix
- the requested ranking lacks a defined experiment claim or comparable candidate groups
- the user wants formula inputs derived from an experiment definition that does not yet exist

Hand off to `openusim-run-experiment` when:

- a TEN selection group is prepared and the user has approved case preparation or execution
- an explicitly requested single-case formula-first result is reviewed and the user approves simulation
- an execution selection is valid and the user explicitly approves simulation

Hand off to `openusim-analyze-results` when:

- the selected simulation cases completed or produced partial outputs
- the user asks whether actual algorithm order agrees with TEN ranking
- the user asks why an explicitly requested formula result differs from simulation and causal evidence is needed

## Required References

- `../openusim-references/allreduce-theory-bounds.md`
- `../openusim-references/theory-validation-report.md`
- `../openusim-references/workload-options.md`
- `../openusim-references/spec-to-toolchain.md`
- `../openusim-references/controlled-experiment-method.md`
- `../openusim-references/spec-rules.md`

## Common Mistakes

- Treating TEN `total_time_ns` as a calibrated simulation-time prediction instead of a ranking score.
- Ranking cases from different selection groups together.
- Calling `--case-dirs` with cases that differ in controls required for the comparison claim.
- Treating one executed TEN winner as proof that it is the actual best algorithm.
- Assigning an actual rank of one when only one candidate was executed; mark ranking evidence as `inconclusive`.
- Dropping failed or skipped candidate rows from the experiment-group analysis.
- Calling formula pre or post automatically for an ordinary experiment group.
- Treating a formula calculation failure as an instruction to skip that case.
- Using formula results to rank, recommend, or prune TEN candidates.
- Treating a TEN ranking mismatch as a formula-time gap or a root cause.
- Treating a formula-vs-simulation gap as a topology, route, phase, link, port, or root-cause diagnosis.
- Creating a case or asking for `N/S/alpha/beta` when the user requested only a symbolic formula.
- Sending missing direct formula inputs to Plan when the user is supplying them directly.
- Requiring `execution-selection.yaml` for a single case.
