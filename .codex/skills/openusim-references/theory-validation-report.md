# Theory Validation Report

<reference-hint>
<use-when>Use this reference when writing formula-only AllReduce theory reports or comparing them with simulation results.</use-when>
<focus>Artifact fields, parameter provenance, attainment, anomaly checks, and experiment-group reporting.</focus>
<keywords>theory report, formula inputs, parameter sources, attainment, simulation comparison, experiment group</keywords>
</reference-hint>

## Contents

- Pre-run report fields
- Post-run comparison fields
- Automatic formula-gap check
- Artifact contract
- Experiment-group reporting

## Pre-run report fields

Every successful pre-run report must expose:

- case path or `direct-input`
- `model: formula-only-allreduce`
- algorithm and `effective_variant`
- `N`, `S` in Byte/rank, `B` in bit/s, and `L`
- `parameter_sources` for all five inputs
- symbolic formula
- `K_L` as `latency_steps`
- `K_S` as `bandwidth_factor`
- latency and serialization components
- theoretical completion-time lower bound
- per-rank effective-bandwidth upper bound
- assumptions and intentionally unmodeled behavior

Do not include bottleneck phase/resource, path, route solver, multipath, SciPy, link utilization, aggregate payload bandwidth, or wire bandwidth fields.

## Post-run comparison fields

A post-run report includes:

- theory and simulation artifact sources
- expected and completed task counts
- theoretical and simulated completion time
- `completion_time_attainment = theory_time / simulation_time`
- theoretical and simulated per-rank effective bandwidth
- bandwidth attainment using the same `S`
- anomaly flags
- deterministic `automatic_diagnosis` formula-gap status, findings, and missing evidence

If simulation time is lower than theory time, flag `simulation_faster_than_theory_lower_bound` and check inputs and units before interpretation.

## Automatic formula-gap check

The deterministic check may use these statuses:

- `no-material-gap`: complete timing and at least 90% attainment
- `gap-observed`: complete timing with a larger gap
- `anomalous`: simulation is faster than the formula bound
- `incomplete`: at least one task lacks complete timing

The check describes the numeric gap only. It must explicitly state that the formula-only model cannot identify a topology, route, phase, link, port, or root cause. Deeper analysis requires simulation traces, logs, and configuration evidence.

## Artifact contract

The stable producer is the single `scripts/theory_validate.py` file.

Files under `{case_dir}/output/`:

- `theory_summary.json`
- `theory_report.md`
- `validation_summary.json`
- `validation_summary.csv`
- `validation_report.md`

The Markdown files are human-readable views. JSON and CSV are the stable tooling inputs. Consumers must depend on output fields, not internal functions in the script.

`theory_summary.json` schema version 2 contains:

- model identity and scope
- algorithm and effective variant
- `rank_count`, `bytes_per_rank`, `bandwidth_bps`, `latency_ns`
- `parameter_sources`
- formula and formula coefficients
- latency and serialization components
- completion-time lower bound and per-rank bandwidth upper bound
- input coverage and assumptions

For `ar_nhr`, `formula_coefficients` includes `ceil_log2_rank_count`. Let `k = ceil(log2(N))`; then `latency_steps = 2 * k` and `bandwidth_factor = 2 * (N - 1) / N`.

## Experiment-group reporting

Run the same case-level command independently in `matrix.yaml` order. Keep artifacts under each case. Do not add `theory_validate_group.py` or package-level theory summaries.

The user-facing table contains:

- `case_id`
- `display_name` or changed variable
- optional `topology_summary` as context, not as a calculated bottleneck
- algorithm and effective variant
- `N`; show `S/B/L` per row when they vary, otherwise state them once above the table
- completion-time lower bound
- per-rank bandwidth upper bound
- status or error

Record only per-case theory status, artifact path, and failure in `run-ledger.md`. One case failure does not abort later rows and does not automatically remove a case from execution. Do not rank, recommend, or prune cases from theory values.
