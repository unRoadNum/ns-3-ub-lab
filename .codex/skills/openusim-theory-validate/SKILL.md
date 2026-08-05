---
name: openusim-theory-validate
description: Use when the user asks for ar_fullmesh, ar_ring, ar_nhr, ar_nhr_oneshot, or ar_rhd formulas or parameter meanings, direct-input or prepared-case theoretical bounds, or theory-vs-simulation comparison.
---

# OpenUSim Theory Validate

## Overview

Answer supported AllReduce formula questions and compute deterministic theory results. A symbolic formula explanation requires only an algorithm choice. A numeric result uses exactly five model inputs:

- algorithm: `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, or `ar_rhd`
- `N`: ranks participating in one communication domain
- `S`: AllReduce payload per rank in Byte
- `alpha`: scalar per-step startup latency
- `beta`: scalar communication bandwidth in Byte/s

Use `S / beta` in every transfer term. The unchanged `--latency` CLI input maps to
`alpha`; the unchanged `--bandwidth` CLI input accepts bit/s or Byte/s and is normalized
to `beta` in Byte/s. Do not multiply the result by the number of equal, independent
communication domains. Do not perform topology-aware path, phase, link, port,
multipath, or bottleneck analysis.

Read `../openusim-references/allreduce-theory-bounds.md` before answering a formula question or calculating a bound, and read `../openusim-references/theory-validation-report.md` before interpreting or presenting artifacts.

Completion criterion: a formula explanation has returned the requested formula, applicability, parameter meanings, units, and model boundary without creating artifacts. A requested numeric pre-run calculation has formula-only theory artifacts under the case/output directory (or the selected direct output directory), or its exact input error is reported. A requested post-run comparison additionally has validation artifacts or an explicit missing-simulation error. For experiment groups, every matrix row has a durable theory status and the user has made or explicitly deferred the run selection.

## When to Use

- The user asks for a supported AllReduce formula, parameter meaning, or applicability condition.
- The user requests an AllReduce theoretical time or bandwidth bound from direct inputs.
- A prepared case needs pre-run formula validation.
- Simulation outputs need comparison with an existing formula-only theory artifact.
- An experiment group needs per-case theory facts before the user chooses which cases to run.

Do not use this skill to generate AllReduce traffic, execute `./ns3`, or attribute a theory gap to a topology resource.

## Request Classification

Classify the request before asking for inputs or touching case artifacts:

- `formula-explanation`: return a symbolic formula, parameter meanings, units, applicability, and model boundary. Do not create or prepare a case, run the script, or require `N`, `S`, `alpha`, or `beta`.
- `direct-calculation`: collect `algorithm/N/S/alpha/beta` through the existing CLI-facing latency and bandwidth inputs, ask only for the smallest missing input, and run the direct formula command. Stay in Theory while the user supplies direct inputs.
- `case-pre`: calculate from one already prepared case, or accept explicit scalar overrides.
- `group-pre`: calculate each preparation-ready matrix row after `prepare-only`.
- `case-post`: compare an existing theory artifact with completed simulation timing.

For one unnamed algorithm, ask only which supported algorithm or user-provided formula they mean; when presenting bounded choices, offer the three most relevant choices among `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, and `ar_rhd`, with the fourth choice reserved for user input. If the user asks for all supported formulas, return all five without asking. For `ar_rhd` without `N`, show both the power-of-two Halving-Doubling branch and the non-power-of-two Recursive Halving-Doubling branch. For `ar_rhd` with `N`, show the effective branch. Do not infer an algorithm from topology, scale, or a prior example.

## Pre-Run Procedure

1. Prefer an already prepared case when one exists.
2. Resolve missing formula inputs from the case:
   - algorithm from `experiment-spec.md`
   - `N` from `experiment-spec.md` `comm_domain_size`
   - `S` from `experiment-spec.md` `data_size`
   - `beta` from a uniform `topology.csv` `bandwidth` column, converted to Byte/s
   - `alpha` from a uniform `topology.csv` `delay` column
3. Treat `topology.csv` only as the source of scalar `alpha` and `beta` proxies. Its
   delay is not measured communication-library startup overhead. Do not read
   `routing_table.csv`, `node.csv`, `network_attribute.txt`, or the `traffic.csv` phase
   DAG for the formula.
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

## Single-Case Optional Pre-Run Theory

Use this flow only when a supported AllReduce `single-case` has completed Run `execution_mode: prepare-only` after explicit user approval:

1. Verify that `experiment-spec.md` records `pre_run_theory: enabled` and preparation status.
2. Run the case-driven pre command and keep artifacts under the case's `output/` directory.
3. Record `theory_status`, `theory_artifact`, and any exact failure in `experiment-spec.md`.
4. Present the effective branch, `N/S/alpha/beta`, sources, lower bound, upper bound, and assumptions.
5. Ask separately whether to execute the simulation. A theory failure does not block a preparation-ready single case, but it must remain visible.
6. Hand the case to Run `execution_mode: execute` only after explicit simulation approval. A single case does not require `execution-selection.yaml`.

## Algorithm Selection

- For `ar_fullmesh`, use `T = 2 * alpha + 2 * (S / N) / beta` for every `N > 1`, report `communication_volume_bytes_per_rank = 2 * (N - 1) * S / N`, and record `effective_variant: mesh_reduce_scatter_allgather`.
- For `ar_ring`, use
  `T = 2 * (N - 1) * alpha + 2 * ((N - 1) / N) * (S / beta)` for every
  `N > 1`.
- For `ar_nhr`, set `k = ceil(log2(N))` and use
  `T = 2 * k * alpha + 2 * ((N - 1) / N) * (S / beta)`.
- For `ar_nhr_oneshot`, set `k = ceil(log2(N))`, use `T = 2 * k * alpha + 2 * k * (S / beta)`, and record `effective_variant: nhr_oneshot_binomial_tree`.
- For `ar_rhd` with power-of-two `N`, set `k = log2(N)`, use `T = 2 * k * alpha + 2 * ((N - 1) / N) * (S / beta)`, and record `effective_variant: halving_doubling_power_of_two`.
- For `ar_rhd` with non-power-of-two `N`, set `k = floor(log2(N))`, use `T = (2 + 2 * k) * alpha + 2 * (2 - 1 / 2^k) * (S / beta)`, and record `effective_variant: recursive_halving_doubling_non_power_of_two`.
- For `N = 1`, return the zero-communication branch.

Do not infer an algorithm from topology shape or rank count. `auto` is valid only when `experiment-spec.md` identifies exactly one supported algorithm.

## Post-Run Procedure

1. Require formula-only `output/theory_summary.json` and `output/task_statistics.csv` under the same case.
2. Compute simulation makespan as the latest completed task time minus the earliest task start.
3. Compare formula and simulation completion time with:

   ```text
   completion_time_attainment = theory_time / simulation_time
   ```

4. Compare per-rank effective bandwidth using the same `S` payload definition.
5. Preserve incomplete task counts and flag simulation results faster than the theory result.
6. Keep the automatic check descriptive. It may report a gap, but it must not name a topology, route, phase, link, port, or root cause.
7. Store the deterministic classification in `automatic_diagnosis` with script-derived `findings` and `missing_evidence`.
8. Hand deeper gap interpretation to result analysis with traces, logs, and configuration evidence.

```bash
python .codex/skills/openusim-theory-validate/scripts/theory_validate.py \
  --case-dir <case_dir> --mode post
```

## Experiment-Group Pre-Run Flow

Use this flow only after Run has completed `execution_mode: prepare-only`:

1. Read `matrix.yaml` and preserve matrix order.
2. Read `run-ledger.md`; mark preparation failures as `blocked-preparation` and continue.
3. Invoke the case-level pre command independently for every preparation-ready row.
4. Keep successful artifacts under each case's `output/`. Record only theory status, artifact path, and concise failure in the ledger. One case failure must not abort the rest.
5. Present a matrix-order table containing:
   - `case_id`
   - `display_name` or changed variable
   - optional `topology_summary` as experimental context only
   - algorithm and effective variant
   - `N`, and per-case `S/alpha/beta` when they vary
   - completion-time lower bound
   - per-rank bandwidth upper bound
   - status or error
6. Do not add bottleneck fields. Do not automatically rank, recommend, or prune cases.
7. Ask the user to run all cases or name exact case IDs to skip. A theory failure is not an automatic skip; a preparation-failed case cannot run until fixed.
8. Write the complete user-approved partition only to `execution-selection.yaml`. Do not edit matrix rows or manifest commands.
9. Require separate explicit approval before simulation execution.

## Stop And Ask

Stop and report the exact missing or ambiguous input when:

- a singular formula question does not identify an algorithm
- a numeric direct calculation is missing one of `algorithm/N/S/alpha/beta`
- case mode cannot resolve algorithm, `comm_domain_size`, or per-rank `data_size`
- `N < 1`, `S <= 0`, `beta <= 0`, or `alpha < 0`
- topology bandwidth or delay has multiple values and no scalar override was provided
- the workload is not `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, or `ar_rhd`
- post mode has no formula-only theory summary or no completed task timing
- a requested experiment-group run selection contains unknown/duplicate IDs or selects a preparation-failed case

## Artifact Contract

The single implementation file is `scripts/theory_validate.py`. Do not add a topology-aware helper package, a multipath dependency, or `theory_validate_group.py`.

Case-local outputs are:

- pre: `output/theory_summary.json`, `output/theory_report.md`
- post: `output/validation_summary.json`, `output/validation_summary.csv`, `output/validation_report.md`

New pre-run summaries use schema version 3 with `cost_model: alpha-beta`, `alpha_ns`, `beta_bytes_per_second`, `sequential_rounds`, `communication_volume_bytes_per_rank`, startup and transfer components. Post mode requires a schema version 3 theory summary. For any older schema, require pre mode to regenerate the theory artifacts. Do not rewrite existing artifacts in place.

For experiment groups, Plan owns the matrix and command manifest. Theory writes only per-case artifacts, ledger facts, and the user-approved `execution-selection.yaml`.

## Handoff

Stay in this skill when:

- the user is asking for a formula explanation or supplying a missing direct formula input
- the next action is another formula calculation on resolved `algorithm/N/S/alpha/beta`
- the user is reviewing formula artifacts or a formula-vs-simulation comparison
- an experiment-group matrix still needs per-case theory status or run selection

Hand off to `openusim-plan-experiment` when:

- the user explicitly wants to create or refine a case, or wants formula inputs derived from an experiment definition that does not yet exist

Hand off to `openusim-run-experiment` when:

- single-case pre-run theory is reviewed and the user explicitly approves simulation; no `execution-selection.yaml` is required
- experiment-group pre-run theory is reviewed, `execution-selection.yaml` is valid, and the user explicitly approves simulation

Hand off to `openusim-analyze-results` when:

- the user asks why simulation differs from the formula and causal trace/configuration evidence must be interpreted

## Required References

- `../openusim-references/allreduce-theory-bounds.md`
- `../openusim-references/theory-validation-report.md`
- `../openusim-references/workload-options.md`
- `../openusim-references/spec-to-toolchain.md`

## Common Mistakes

- Treating `N` as the number of communication domains instead of ranks within one domain.
- Treating `S` as aggregate data across ranks or multiplying the final per-rank payload by `N`.
- Using the raw bit/s CLI value directly with Byte-valued `S`; normalize
  `--bandwidth` to `beta` in Byte/s before evaluating `S / beta`.
- Multiplying formula time by `domain_count` for concurrent equal communication domains.
- Using the non-power-of-two RHD formula when `N` is a power of two.
- Averaging nonuniform topology links to manufacture `alpha` or `beta`.
- Reading route paths or `traffic.csv` phases and silently reintroducing topology awareness.
- Reporting a bottleneck resource or causal explanation from a formula-only result.
- Treating a theory calculation failure as an instruction to skip that case.
- Creating a case or asking for `N/S/alpha/beta` when the user requested only a symbolic formula.
- Sending missing direct formula inputs to Plan when the user is supplying them directly.
- Requiring `execution-selection.yaml` for a single case.
