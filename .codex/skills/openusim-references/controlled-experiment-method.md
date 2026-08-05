# Controlled Experiment Method

<reference-hint>
<use-when>Use this reference when an OpenUSim task compares cases, controls variables, builds a matrix, or analyzes prediction vs actual.</use-when>
<focus>Experiment-group design, case artifact generation contracts, run ledgers, and evidence-backed analysis.</focus>
<keywords>experiment-group, control, treatment, matrix, prediction, falsification, checkpoint, run ledger</keywords>
</reference-hint>

## Contents

- Purpose
- Mode selection
- Controlled-variable design
- OpenUSim matrix shape
- Case artifact generation contract
- Experiment-group pre-run theory and user selection
- Checkpoint policy
- Artifact contract
- Run ledger
- Lightweight run checks
- Prediction-vs-actual analysis
- Evidence and report discipline
- Mismatch investigation
- Minimal package templates

## Purpose

Use controlled experiments when the user wants to compare alternatives, validate an effect, sweep a parameter, or decide which configuration is better.

The purpose is not to add bureaucracy to a simple smoke run. It is to prevent post-hoc reasoning when several OpenUSim cases are meant to support one claim.

## Mode selection

Use `single-case` when:

- the user wants a smoke run, startup check, or old-case reproduction
- the user is debugging one failed case
- one topology/workload/parameter combination is enough
- the answer only needs one runnable OpenUSim case

Use `experiment-group` when:

- the user says compare, A/B, baseline, treatment, sweep, sensitivity, impact, or which is better
- the user wants to test whether one variable changes throughput, latency, stalls, drops, or trace evidence
- the next decision depends on a control case and one or more treatment cases
- multiple cases must be run under one shared claim

If the user asks for a comparison but only gives one case, ask for the intended changed variable or propose the smallest defensible baseline.

## Controlled-variable design

Choose the comparison mode before generating cases:

- `baseline`: the user selects one control and the remaining cases are treatments
- `absolute-sweep`: no baseline is selected; all cases use `role: sweep` and analysis reports absolute metrics without control-relative deltas

Never infer a baseline from matrix order, the smallest value, or a theoretical ranking.

Every experiment block must state:

- `claim`: the one-sentence question or hypothesis
- `comparison_mode`: `baseline` or `absolute-sweep`
- `control`: the user-selected baseline case when `comparison_mode: baseline`
- `treatments` or `sweep cases`: the cases being compared
- `changed_variable`: the main variable changed in the treatment
- `fixed_controls`: topology, workload family, concrete workload algorithm, routing, transport-channel mode, observability, runtime path, and metric definitions that must stay fixed
- `prediction`: expected direction and metric, written before running
- `reason`: why that direction is expected
- `falsification_signal`: what result would weaken or reject the prediction
- `evidence_plan`: artifacts or fields needed to decide

Change one main variable per block. If two variables must change together, label the block as an `interaction-study` and avoid single-variable conclusions.

Do not add or rewrite predictions after seeing results. Negative results remain evidence.

## OpenUSim matrix shape

The matrix top level should identify its comparison semantics:

```yaml
comparison_mode: baseline | absolute-sweep
baseline_size: <user-selected value or null>
changed_variable:
cases:
```

Each matrix case row should include:

```yaml
case_id:
display_name:
topology_summary:
block_id:
role: control | treatment | sweep
case_dir:
changed_variable:
fixed_controls:
prediction:
reason:
falsification_signal:
metric_checks:
expected_artifacts:
parallel_group:
checkpoint_ids:
```

`case_id` is the stable machine-facing identifier. Keep it concise and include the topology token when topology is the changed variable; when topology is fixed, let the ID focus on the changed variable. `display_name` and `topology_summary` carry the fuller user-readable topology and case description.

Use `control` and `treatment` only in baseline mode. Use `sweep` for every row in absolute-sweep mode. Choosing a baseline later changes only matrix comparison metadata; it does not require case or traffic regeneration.

For a `single-case` package, the matrix may contain one row whose `role` is `single`.

## Case artifact generation contract

Plan owns the matrix. Run must not invent cases, commands, predictions, or output directories.

If the workload family is AllReduce, Plan must record `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, `ar_rhd`, or a bounded custom algorithm in the package and every per-case spec before generation. AllReduce without a concrete algorithm is not preparation-ready, and the algorithm must not be inferred from matrix order, topology, examples, or theory maturity.

Before handoff to run, an `experiment-group` package should contain:

```text
experiment-plan.md
matrix.yaml
command-manifest.yaml
run-ledger.md
cases/<case-id>/experiment-spec.md
```

`execution-selection.yaml` is created only after the user chooses which cases to run. It is not a required initial planning artifact.

The package root remains stable through plan, run, analysis, and any later report-like summary.

Generation scripts, if used, need a small contract:

```yaml
script_contract:
  purpose:
  entrypoint:
  inputs:
  outputs:
  idempotency:
  overwrite_policy:
  failure_behavior:
  forbidden_actions:
```

Generation scripts may create case files and summaries, but must not run simulations, rewrite predictions after results exist, or write outside the package unless the package documents that path.

## Experiment-group pre-run theory and user selection

After the matrix exists, ask whether the user wants pre-run theory validation. If the user agrees:

1. Run prepares and validates every case input in `prepare-only` mode and executes no simulation.
2. Theory invokes the existing case-level validator independently for each preparation-ready row, in matrix order.
3. Each successful result stays under `<case_dir>/output/theory_summary.json`; failures are recorded per case and do not abort the remaining rows.
4. The user sees one matrix-order result table containing `case_id`, `display_name` or changed variable, algorithm/effective variant, `N`, completion-time lower bound, per-rank bandwidth upper bound, and status/error. Show `S/B/L` per row when they vary; otherwise state them once above the table. `topology_summary` may remain as case context but is not a bottleneck field.
5. The decision is written to `execution-selection.yaml`; matrix rows and manifest commands remain unchanged.

Do not include a bottleneck column or infer a path, phase, link, port, or causal resource from the formula result. Do not automatically rank, recommend, or prune cases. A failed theory calculation is not an automatic skip. A preparation-failed case cannot run until fixed or explicitly skipped.

Use this selection shape:

```yaml
schema_version: 1
source: user
run_case_ids: []
skip_case_ids: []
```

Both lists must be disjoint, contain only matrix case IDs, and cover the complete matrix exactly once. If theory is declined, an explicitly approved full run uses all case IDs in `run_case_ids`.

## Checkpoint policy

Choose checkpoint behavior before running an experiment group:

- record the selected value as `checkpoint_policy` in `experiment-plan.md`
- `pause_for_user`: pause if early evidence contradicts the prediction, invalidates a block, or needs a matrix revision
- `continue_full_matrix`: keep running despite prediction mismatch, but record the trigger and continue decision
- `manual_approval_gate: true`: stop after a named checkpoint even if it succeeds, only when the user explicitly asked for this gate

Checkpoint success is not automatically a pause condition. Safety stops override `continue_full_matrix`.

## Artifact contract

Each case must state the artifacts expected after execution. Typical OpenUSim evidence includes:

- root case files: `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`
- optional case files: `transport_channel.csv` when `transport_channel_mode = precomputed`
- run outputs: console log, `runlog/`, trace outputs, parser summaries, generated CSV/JSON summaries
- execution records: exact `./ns3` command, return code, runtime switches, explicit failure text

Metric and evidence labels should distinguish:

- `measured`: directly emitted by the simulator or parser
- `trace-derived`: computed from trace files
- `log-derived`: extracted from console or run logs
- `case-derived`: inferred from input CSVs or `network_attribute.txt`
- `theory-derived`: computed from case inputs and explicit theoretical assumptions
- `proxy`: a substitute metric that cannot prove the full claim alone

Do not accept a metric name until its source artifact and interpretation are clear.

## Run ledger

The run ledger is the durable execution record for a package. Record:

- package root, repo root, branch, dirty status, runtime, and runner entrypoint
- per-case preparation status, input artifact inventory, and preparation failure
- per-case theory status, case-local artifact path, and theory failure
- per-case status: `pending`, `running`, `success`, `failed`, `skipped`, `paused_for_user`
- exact command, return code, start/end time, artifact inventory, failure category, retryability
- checkpoint policy confirmation and every user decision that changes execution
- interim observations, clearly marked as interim

For single-case runs, the same fields can live in `experiment-spec.md` under `Execution Record`.

## Lightweight run checks

During run, check only:

- artifact presence
- metric availability
- obvious direction against the pre-registered prediction
- repeated failure patterns
- output collisions or overwrite risk

Do not write final causal conclusions during run. If a mismatch matters, apply checkpoint policy and leave final interpretation to analysis.

## Prediction-vs-actual analysis

Use prediction-vs-actual as the analysis spine:

1. Recover the planned comparison mode, cases, changed variable, fixed controls, prediction, reason, metric, and falsification signal; recover control and treatment roles only for baseline mode.
2. Inventory evidence from artifacts before reading code.
3. Validate metric meaning and source labels.
4. In baseline mode, compare each treatment against its planned control with absolute and percent deltas when numeric. In absolute-sweep mode, compare the absolute metric table.
5. Mark status as `matched`, `partially_matched`, `mismatched`, or `inconclusive`.
6. Explain with evidence and name missing evidence explicitly.

For `absolute-sweep`, compare the absolute metric table across all successful cases and do not report control-relative percentages. Sorting absolute values is allowed, but it does not turn the best observed case into an implicit baseline. For `baseline`, report absolute and percent deltas against the user-selected control.

Keep failed, skipped, paused, negative, flat, and inconclusive cases visible in the result table.

## Evidence and report discipline

Even without a separate report stage, analysis should be report-ready:

- every conclusion must link to artifacts, summary tables, logs, traces, or code paths
- do not hide failed, skipped, paused, negative, or inconclusive cases
- charts, if requested, must support a conclusion and cite their data source
- do not imply real hardware measurement when evidence is simulation-derived or proxy-derived
- distinguish resource saturation from latency or completion-path attribution

## Mismatch investigation

When prediction and result disagree, test these before concluding:

- unfair or wrong control
- hidden changed variable
- stale, missing, or overwritten artifact
- failed or skipped case
- proxy metric used outside its valid scope
- simulator boundary differs from the claim
- routing, flow-control, transport-channel, or runtime semantics were misunderstood
- implementation or reporting bug

Evidence gap is a valid outcome. Mark it `inconclusive` rather than filling the gap with theory.

## Minimal package templates

Single case:

```text
scratch/<case-slug>/
  experiment-spec.md
  node.csv
  topology.csv
  routing_table.csv
  traffic.csv
  network_attribute.txt
```

Experiment group:

```text
scratch/<experiment-slug>/
  experiment-plan.md
  matrix.yaml
  command-manifest.yaml
  execution-selection.yaml  # appears after the user selects cases
  run-ledger.md
  cases/
    control/
      experiment-spec.md
    treatment-<changed-variable>/
      experiment-spec.md
```

An absolute sweep uses semantic case IDs such as `cases/cd-004-linear/`; it does not create a synthetic `control/` directory.
