# Theory Validation Report

<reference-hint>
<use-when>Use this reference when writing formula-only AllReduce theory reports or comparing them with simulation results.</use-when>
<focus>Formula artifact fields, parameter provenance, attainment, anomaly checks, and explicit experiment-group formula reporting.</focus>
<keywords>theory report, formula inputs, parameter sources, attainment, simulation comparison, experiment group</keywords>
</reference-hint>

## Contents

- Pre-run report fields
- Post-run comparison fields
- Automatic formula-gap check
- Artifact contract
- Explicit experiment-group formula reporting

This reference describes the formula-only alpha-beta model and its theory-vs-simulation timing report. It does not define TEN algorithm ranking. TEN reports an ordinal order within an experiment-defined selection group and must be analyzed with its own ranking artifacts. The MTU/time-driven TEN output (`ten_summary.json` and `group_ranking.json`) is separate from the formula artifact `theory_summary.json`; its time step, sparse `advancement_model`, and endpoint-injection seed are model metadata, not formula parameters.

## Pre-run report fields

Every successful pre-run report must expose:

- case path or `direct-input`
- `model: formula-only-allreduce`
- `cost_model: alpha-beta`
- algorithm and `effective_variant`
- `N`, `S` in Byte/rank, `alpha` as time per step, and `beta` in Byte/s
- `parameter_sources` for all five inputs
- symbolic formula
- `sequential_rounds`, the number of serialized communication stages whose startup latency is accumulated; concurrent exchanges within one stage count once
- `communication_volume_bytes_per_rank`, representing the algorithm model's reported per-rank aggregate communication volume
- startup and transfer components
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

`theory_summary.json` schema version 3 contains:

- model identity and scope
- `cost_model: alpha-beta`
- algorithm and effective variant
- `rank_count`, `bytes_per_rank`, `alpha_ns`, `beta_bytes_per_second`
- `parameter_sources`
- formula and `formula_terms`
- startup and transfer components
- completion-time lower bound and per-rank bandwidth upper bound
- input coverage and assumptions

For `ar_nhr`, `formula_terms` includes `ceil_log2_rank_count`. Let `k = ceil(log2(N))`; then `sequential_rounds = 2 * k` and `communication_volume_bytes_per_rank = 2 * (N - 1) * S / N`.

For `ar_nhr_oneshot`, `formula_terms` also includes `ceil_log2_rank_count`. Let `k = ceil(log2(N))`; then `sequential_rounds = 2 * k`, `communication_volume_bytes_per_rank = 2 * k * S`, and `effective_variant = nhr_oneshot_binomial_tree`.

For `ar_fullmesh`, `sequential_rounds = 2`, `communication_volume_bytes_per_rank = 2 * (N - 1) * S / N`, and `effective_variant = mesh_reduce_scatter_allgather`. The reported communication volume describes the aggregate modeled traffic associated with one rank, while `transfer_component_ns` follows the FullMesh formula because the `N - 1` exchanges within each phase are concurrent. Do not derive the FullMesh transfer component by dividing `communication_volume_bytes_per_rank` by `beta`, and do not add another volume field to JSON or Markdown reports.

Post-run comparison requires a schema version 3 theory summary. Any older schema must be regenerated in pre mode. Existing artifacts are not rewritten in place.

## Explicit Experiment-Group Formula Reporting

Use this section only when the user explicitly requests formula facts for an experiment group or requests formula-vs-simulation timing evidence. Run the same case-level command independently in `matrix.yaml` order. Keep artifacts under each case. Do not add `theory_validate_group.py` or package-level formula summaries.

The user-facing table contains:

- `case_id`
- `display_name` or changed variable
- optional `topology_summary` as context, not as a calculated bottleneck
- algorithm and effective variant
- `N`; show `S/alpha/beta` per row when they vary, otherwise state them once above the table
- completion-time lower bound
- per-rank bandwidth upper bound
- status or error

Record only per-case formula status, artifact path, and failure in `run-ledger.md`. One case failure does not abort later rows and does not automatically remove a case from execution. Do not use formula values to rank, recommend, or prune cases. When the claim is algorithm selection, use the separate TEN ranking flow.
