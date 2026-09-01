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
- Stratified algorithm selection and TEN ranking
- Comparison-group TEN validation
- Explicit experiment-group formula validation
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

## Stratified Algorithm Selection And TEN Ranking

Use this flow when the claim is to choose an AllReduce algorithm for each comparable experiment context. Set `candidate_dimension: allreduce_algorithm`. Define `selection_group` as the tuple of matrix-variable values that must remain equal for candidates to be compared. The method does not assume any particular factor, number of values, or matrix size; topology, data size, rank count, or other variables are selection dimensions only when the experiment claim requires them.

1. Plan records the candidate dimension, selection-group rule, TEN prediction target `ordinal_algorithm_ranking`, and evidence plan.
2. Run `prepare-only` generates or verifies every candidate case and records preparation status; it executes no simulation.
3. Theory partitions prepared case directories by `selection_group` and invokes `ten_theory_bound_ranker.py --mode phase-dag --case-dirs ... --algo auto` once per group. Do not rank unrelated groups together. Keep the evaluator's time step, MTU, advancement model, route-selection seed, and endpoint-injection seed fixed within a comparison group.
4. Each case supplies its own algorithm from `experiment-spec.md`; `--algorithms` is not a supported interface.
5. TEN `total_time_ns` is an ordering score, not a simulator-time prediction. Keep the ranking artifact group-scoped.
6. Present every candidate row, including failed candidates, and identify the first-ranked case as a proposal.
7. After the user chooses, write `execution-selection.yaml` with all matrix IDs partitioned into run/skip. Preserve skipped rows and ranking artifacts.

A selected TEN winner is not proven to be the actual optimum if no challenger runs. Analyze returns one validation result per comparison group, not one TEN validation class per case. Case-level execution status remains in the run ledger.

## Comparison-Group TEN Validation

For each comparison group, combine the TEN ranking artifact, `execution-selection.yaml`, the run ledger, and completed outputs into one summary:

```yaml
comparison_group_id:
ten_predicted_order: []
selected_case_ids: []
executed_case_ids: []
actual_order: []
validation_status: matched | partially_matched | mismatched | inconclusive
reason:
```

Analyze returns this comparison-group summary directly to the user. It is derived from the existing ranking, selection, ledger, and simulation artifacts.

`executed_case_ids` contains only candidates with usable completed timing for `actual_order`. Failed and skipped cases remain visible in the run ledger but do not enter the actual order.

- `matched`: every candidate in the TEN comparison group completed successfully and the actual full order equals the TEN predicted order.
- `partially_matched`: at least two candidates completed successfully and their observed relative order agrees with TEN, but one or more group candidates were not successfully executed.
- `mismatched`: at least one observed pair has an actual relative order that contradicts the TEN prediction.
- `inconclusive`: fewer than two candidates have usable completed timing, or the available evidence cannot establish an order.

If only the TEN first-ranked candidate runs, the group is `inconclusive`. If two selected candidates run, report their actual order even when other group candidates are skipped, and classify TEN validation as `partially_matched` or `mismatched` as supported by the observed order.

## Explicit Experiment-Group Formula Validation

Use formula validation in an experiment group only when the user explicitly requests formula facts or theory-vs-simulation timing evidence. Run the case-level validator independently in matrix order after preparation, keep artifacts under each case's `output/`, and record failures without aborting later rows. Formula values do not rank, recommend, or prune cases and do not replace TEN ranking when the claim is algorithm selection.

Use this selection shape:

```yaml
schema_version: 1
source: user
run_case_ids: []
skip_case_ids: []
```

Both lists must be disjoint, contain only matrix case IDs, and cover the complete matrix exactly once. The selection may follow a TEN ranking, an explicit formula discussion, or a direct user decision; the matrix rows and manifest commands remain unchanged.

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
- per-case TEN ranking status or explicit formula status, case-local artifact paths, and failures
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
