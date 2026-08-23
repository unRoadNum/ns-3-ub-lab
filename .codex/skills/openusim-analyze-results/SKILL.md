---
name: openusim-analyze-results
description: Use when OpenUSim outputs, partial outputs, logs, stalls, or failures need interpretation against an experiment goal.
---

# OpenUSim Analyze Results

## Overview

Interpret completed run outputs against the original experiment goal or experiment-group claim.
Make claims only to the extent supported by output files, case inputs, run ledgers, and repo code. For experiment groups, use prediction-vs-actual as the spine and preserve failed, skipped, paused, negative, and inconclusive cases.
For TEN algorithm-selection groups, compare the predicted ordinal algorithm order with the actual order observed among executed candidates within the same selection group. TEN `total_time_ns` is a ranking score, not a simulation-time prediction, so do not calculate a TEN-time error or attainment.
When formula-validation artifacts exist, use them as bounded evidence for the explicitly requested theory-vs-simulation comparison; do not merge formula timing with TEN ranking evidence or treat either as causal proof without trace, configuration, or log evidence.
When `validation_summary.json` contains `automatic_diagnosis`, treat it as a deterministic formula-gap classification, not a bottleneck or root-cause diagnosis. Preserve it without rewriting `validation_report.md`.
The default deliverable is a user-facing comparison-group summary. Persist an analysis report only when the user explicitly requests one.

<HARD-GATE>
When choosing a knowledge card from `../openusim-references/`, do not read full cards first.

The routing phase must stay low-cost:
- first list candidate files
- then extract only each candidate card's `<reference-hint>...</reference-hint>` block
- only after choosing 1-2 matching cards may you open those cards in full

Use structured-block extraction during routing with this preference order:
1. prefer `rg -U -o` when available
2. fallback to `perl -0ne` for multiline extraction
3. fallback to `python3` only when the CLI extractors above are unavailable or awkward

All of these are valid only if they extract `<reference-hint>...</reference-hint>` and nothing else. For example:
- `find ../openusim-references -maxdepth 1 -name '*.md' | sort`
- `python3 - <<'PY'`
- `import pathlib, re; text = pathlib.Path('../openusim-references/throughput-evidence.md').read_text(encoding='utf-8'); print(re.search(r'<reference-hint>.*?</reference-hint>', text, re.S).group(0))`
- `PY`
- `perl -0ne 'print $1 if /(<reference-hint>.*?<\/reference-hint>)/s' ../openusim-references/throughput-evidence.md`
- `rg -U -o '<reference-hint>[\\s\\S]*?</reference-hint>' ../openusim-references/throughput-evidence.md`

Do not use line counts or `cat` whole cards just to decide what to read.
</HARD-GATE>

## When to Use

- The simulation has completed and outputs already exist.
- The simulation failed or stalled, and there are partial outputs, error logs, or console messages to interpret.
- The user wants to know whether the results match the intended experiment goal.
- The user wants help investigating likely causes for an unexpected outcome.
- The user wants to compare control and treatment cases, parameter sweeps, or an experiment-group matrix.

Do not use this skill to initialize the repo or to define a new experiment from scratch.
Do not use this skill for pre-run readiness, case-file gating, or execution-path validation.

## The Process

Completion criterion: the answer separates supported claims, unsupported claims, and remaining uncertainty; for TEN algorithm selection, every comparison group has one group-level validation result, while failed, skipped, paused, and negative case statuses remain visible; any next iteration is reduced to one bounded planning decision.

1. Identify the planning mode:
   - `single-case`: read the current `experiment-spec.md`
   - `experiment-group`: read `experiment-plan.md`, `matrix.yaml`, `run-ledger.md`, and per-case `experiment-spec.md`
2. Inspect the relevant case inputs, output artifacts, and run ledger entries.
2b. If a run failed or stalled, collect failure evidence:
    - Console messages (`buffer full`, `Potential Deadlock`, `No task completed`, etc.)
    - Partial trace files in `runlog/`
    - Compare the failing case's `network_attribute.txt` against a known-good baseline case
    - Identify the minimal parameter difference that could explain the failure
3. For `experiment-group`, recover the comparison mode from `controlled-experiment-method.md`. For `baseline`, recover the user-selected control and treatments; for `absolute-sweep`, recover all `role: sweep` cases. In both modes, recover the changed variable, selection-group rule when applicable, prediction source and target, reason, metric, and falsification signal.
4. Before answering specialized domain questions, list candidate cards under `../openusim-references/`.
5. Extract only each candidate card's `<reference-hint>...</reference-hint>` block with regex.
6. Choose the matching knowledge card(s) from those `<reference-hint>` blocks, then open only the relevant cards in full.
7. If no single card is obvious yet, start from the cards whose `<use-when>` or `<keywords>` mention the current symptom most directly, such as throughput interpretation, trace/debug semantics, queue/backpressure behavior, transport-channel mode, stuck-simulation debugging, or controlled experiment method.
8. Validate metric meaning and evidence source labels before making conclusions. Label proxy, trace-derived, log-derived, measured, and case-derived evidence.
9. If `output/theory_summary.json` or `output/validation_summary.json` exists, label formula-derived timing evidence separately from measured simulation evidence.
9b. If `automatic_diagnosis` exists, preserve its `findings` and `missing_evidence` as script-derived inputs. The formula-only check cannot identify topology, route, phase, link, port, or root cause; use trace, configuration, and log evidence for attribution.
9c. If `ten_algorithm_ranking.csv` or `ten_algorithm_ranking.json` exists, recover its selection group from the matrix and compare only candidates in that group. Treat `total_time_ns` as the TEN ordering score.
10. Compare the observed evidence against the original experiment goal or each planned prediction. For TEN selection, actual completion time is used to order executed candidates, not to compare against the TEN score as a time prediction.
11. For experiment groups, produce one comparison summary per comparison group. Keep case-level failed/skipped/paused statuses visible, but do not assign a TEN validation class to each case row. Report control-relative deltas only in baseline mode; absolute sweeps compare absolute metrics without inventing a control.
12. State what the evidence supports, what it does not support, and what remains uncertain.
13. If another iteration is needed, hand the next bounded decision back to planning.
14. If the analysis has produced a verified root cause, reusable simulation insight, or stable interpretation rule, ask the user whether they want to preserve it as a knowledge card before handing off to `openusim-capture-insights`.

## TEN Ranking Analysis

Return one summary for each comparison group, not one validation class per candidate row. In TEN algorithm selection, a comparison group is the plan-defined `selection_group`; do not merge unrelated groups. Use the TEN ranking artifact for `ten_predicted_order`, `execution-selection.yaml` for `selected_case_ids`, and the run ledger and outputs for successful `executed_case_ids` and `actual_order`.

The group-level result contains:

```yaml
comparison_group_id:
ten_predicted_order: []
selected_case_ids: []
executed_case_ids: []
actual_order: []
validation_status: matched | partially_matched | mismatched | inconclusive
reason:
```

`executed_case_ids` contains only cases with usable completed timing for the actual order. Failed and skipped cases remain visible in the run ledger but do not enter `actual_order`.

Classify the comparison group as follows:

- `matched`: every candidate in the TEN comparison group completed successfully and the actual full order equals `ten_predicted_order`.
- `partially_matched`: at least two candidates completed successfully and their observed relative order agrees with TEN, but one or more group candidates were not successfully executed.
- `mismatched`: at least one observed pair has an actual relative order that contradicts the TEN prediction.
- `inconclusive`: fewer than two candidates have usable completed timing, or the available evidence cannot establish an order.

When only the TEN first-ranked case is executed, report its observed result but set the group `validation_status` to `inconclusive`; one observed case cannot establish that it is fastest. When two selected cases are compared, report their actual order even if other group candidates were skipped, and use `partially_matched` or `mismatched` for TEN validation as appropriate.

## Stop And Ask

- The necessary output artifacts do not exist.
- The requested conclusion depends on evidence the repo does not currently produce.
- The experiment-group matrix or run ledger is missing and the baseline or absolute-sweep design cannot be reconstructed.
- The user is actually changing the experiment definition rather than asking for result interpretation.

## Handoff

Stay in this skill when:

- the user is still asking for interpretation of the current run
- the next question is still about result evidence or likely causes

Hand off to `openusim-plan-experiment` when:

- the user wants to change the experiment for another iteration
- the current analysis identifies a new bounded decision for the next run

Hand off to `openusim-capture-insights` when:

- the analysis has already produced a stable reusable conclusion
- the conclusion is broader than the current case
- the user explicitly agrees that it should be captured as a knowledge card

Before handoff, record in `experiment-spec.md`:

- the most important findings that affect the next iteration
- the specific result gaps or hypotheses that motivated the next change

When handing off a verified root cause or a next bounded iteration, record or update the analysis notes at package level with:

- evidence source labels
- mismatch investigations
- limitations and missing artifacts
- the next bounded planning decision

Before handing off to `openusim-capture-insights`, pass along:

- the conclusion summary
- the strongest supporting evidence
- whether this looks like a new card or an update to an existing one
- any candidate existing card discovered through `<reference-hint>` routing

## Integration

- Called by: `openusim-run-experiment`, direct requests about existing outputs
- Hands off to: `openusim-plan-experiment`, `openusim-capture-insights`
- Knowledge card directory: `../openusim-references/`
- Required method reference for experiment groups: `../openusim-references/controlled-experiment-method.md`
- Knowledge card selection rule:
  - first list candidate cards in the directory
  - then extract only the `<reference-hint>...</reference-hint>` block from each candidate card
  - prefer `rg -U -o` first
  - fallback to `perl -0ne` second
  - fallback to `python3` regex third
  - Python regex is the fallback extractor, not the only allowed implementation
  - route on `<use-when>`, `<focus>`, and `<keywords>` only
  - then open only the card(s) whose `<reference-hint>` matches the user's current question
  - do not hardcode a fixed card list as the only valid source, because new cards may be added over time
  - do not rely on line-number heuristics during routing
  - do not `cat` every card in the directory just to choose
  - every card should expose one `<reference-hint>...</reference-hint>` block near the top
  - each block should contain `<use-when>`, `<focus>`, and `<keywords>`
  - keep `<use-when>` as one short routing sentence, ideally within about 160 characters

## Failure Interpretation Checklist

When the run failed or produced unexpected results, check in this order:

1. **Is it a simulation result or a toolchain bug?**
   - `buffer full. Packet Dropped!`, `Potential Deadlock`, `No task completed` → simulation result, not a bug
   - Segfault, Python traceback, missing file → toolchain bug, return to run-experiment

2. **Compare against baseline:**
   - Find the closest known-good case (e.g., `scratch/2nodes_single-tp`)
   - Diff `network_attribute.txt` to identify parameter differences
   - Focus on: `FlowControl`, buffer sizes, `EnableRetrans`, routing mode

3. **Form a single-variable hypothesis:**
   - Change exactly one parameter from the failing case toward the baseline value
   - Re-run and compare

4. **Record durable findings in `experiment-spec.md`:**
   - The failure symptom and its code-level origin
   - The parameter change that resolved it (or didn't)
   - The root cause chain (e.g., "synchronous burst + no backpressure + finite ingress buffer + no retransmission")

## Experiment Group Checklist

When analyzing an experiment group:

1. Confirm the authoritative `experiment-plan.md`, `matrix.yaml`, and `run-ledger.md`.
2. Reconstruct `comparison_mode` before reading final results. Recover control/treatment roles for baseline mode or all `role: sweep` cases for absolute-sweep mode.
3. Check the selection-group controls for hidden differences: workload, routing, transport-channel mode, observability, runtime path, and metric definition. Do not assume that any particular factor, such as topology or data size, is always a grouping dimension; use the experiment's declared selection-group rule.
4. Compare actual evidence to the pre-registered prediction and falsification signal.
5. For TEN selection, compare actual order only within each selection group and return one group-level summary with `ten_predicted_order`, `selected_case_ids`, `executed_case_ids`, `actual_order`, and `validation_status`.
6. Investigate mismatches for unfair control, hidden changed variable, stale artifact, failed case, proxy metric misuse, simulator boundary mismatch, runtime semantics, or reporting bug.
7. Keep negative, flat, failed, skipped, paused, and inconclusive outcomes visible.

## Common Mistakes

- Claiming line-rate conclusions without stating both the metric and the comparison target.
- Confusing runtime overhead from trace settings with simulated network semantics.
- Treating missing evidence as proof.
- Treating a theory-vs-simulation gap as a root cause without trace, config, or log support.
- Treating TEN `total_time_ns` as a calibrated simulation-time prediction or calculating time attainment from it.
- Ranking candidates from different selection groups together.
- Assigning `matched`, `partially_matched`, or `mismatched` to individual case rows instead of the comparison group.
- Treating one observed case as proof that it is the fastest candidate.
- Reporting an actual order without stating which selected cases produced it.
- Treating the automatic formula-gap check as Agent-authored prose, a bottleneck result, or causal proof.
- Rewriting `validation_report.md` during deeper result interpretation.
- Explaining an experiment group without reconstructing its baseline or absolute-sweep matrix.
- Selecting the best absolute-sweep result as an implicit baseline or reporting control-relative percentages without a user-selected control.
- Hiding negative, failed, skipped, paused, or inconclusive cases.
- Treating resource saturation as latency attribution without artifact evidence.
- Changing the experiment definition inside the analysis phase instead of handing back to planning.
