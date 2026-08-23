# OpenUSim Skills

This directory contains repo-local Claude Code skills for the ns-3-ub project.

## Skill Overview

| Skill | Purpose | Entry Point |
|-------|---------|-------------|
| `openusim-welcome` | Mandatory first gate for repo initialization and readiness check | Always invoke first |
| `openusim-plan-experiment` | Single-case or experiment-group planning, custom topology clarification, routing-intent capture, and controlled-variable design | After welcome |
| `openusim-run-experiment` | Case artifact generation, validation, command-manifest execution, run-ledger updates, and explicit run errors | After plan |
| `openusim-analyze-results` | Result interpretation, prediction-vs-actual comparison, and likely-cause analysis | After run |
| `openusim-capture-insights` | User-approved knowledge-card capture for verified root causes and reusable insights | Optional after analyze |
| `openusim-theory-validate` | TEN-based AllReduce algorithm ranking plus on-demand formula validation and theory-vs-simulation comparison | After preparation or when explicitly requested |

## Usage Flow

For an experiment group that selects an AllReduce algorithm, the flow is Plan -> Run `prepare-only` -> TEN ranking within each selection group -> user selection -> Run `execute` -> Analyze. TEN ranks prepared one-algorithm cases and does not predict simulator time. Formula validation is a separate optional branch used only when the user explicitly requests formula facts or theory-vs-simulation timing evidence.

A formula explanation or direct-input calculation can enter Theory without Plan or case creation. For a supported AllReduce single case, formula-first validation is optional: Plan -> Run `prepare-only` -> Theory -> explicit simulation approval -> Run `execute` -> Analyze. If the user explicitly asks to run directly, keep the normal Plan -> Run `execute` -> Analyze flow and do not insert a theory question.

```
openusim-welcome (mandatory gate)
    ↓
openusim-plan-experiment (define experiment)
    ↓
openusim-run-experiment (generate & run)
    ↓
openusim-analyze-results (interpret results)
    ↓
openusim-capture-insights (optional, preserve reusable insight)
```

## Planning Modes

`openusim-plan-experiment` chooses the planning mode before generation:

- `single-case` for smoke runs, old-case reproduction, failed-case debugging, or one concrete topology/workload/parameter combination
- `experiment-group` for A/B comparisons, parameter sweeps, controlled-variable studies, and "which configuration is better" questions

`single-case` uses one case directory with `experiment-spec.md`.

When supported single-case formula-first validation is discussed, `experiment-spec.md` records `pre_run_theory`, preparation status, theory status, and the case-local formula artifact. Formula approval does not authorize simulation.

`experiment-group` uses a package root with:

- `experiment-plan.md`
- `matrix.yaml`
- `command-manifest.yaml`
- `run-ledger.md`
- `cases/<case-id>/experiment-spec.md`

After the user chooses which cases to run, the package also contains `execution-selection.yaml`. It partitions all matrix IDs into `run_case_ids` and `skip_case_ids`; the matrix and command manifest remain unchanged.

In experiment-group mode, Plan owns the matrix. Run executes only the selected commands from the planned manifest; analysis uses prediction-vs-actual and keeps failed, skipped, paused, negative, and inconclusive rows visible. Baseline comparisons use only a user-selected control. Parameter sweeps may instead use `absolute-sweep`, where every row has `role: sweep` and analysis compares absolute metrics without inventing a baseline.

Selection groups are defined by the experiment claim: only candidates with the same required fixed variables are ranked together. The workflow does not assume that topology, data size, or any other variable is always a grouping dimension. A TEN-selected case with no executed challenger remains `inconclusive` during ranking validation.

## References

Shared knowledge cards in `openusim-references/`:

- `controlled-experiment-method.md` - Controlled-variable design, experiment-group package contract, checkpoint policy, run ledger, and prediction-vs-actual analysis
- `trace-observability.md` - Trace/debug semantics
- `transport-channel-modes.md` - Transport channel semantics
- `throughput-evidence.md` - Throughput and line-rate interpretation
- `spec-to-toolchain.md` - Spec-to-toolchain mapping
- `topology-options.md` - Supported topology families and bounded `custom-graph` flow
- `workload-options.md` - Workload modes
- `spec-rules.md` - Experiment spec format rules
- `queue-backpressure-vs-topology.md` - Queue backpressure concepts
- `allreduce-theory-bounds.md` - Formula-only AllReduce bounds, model assumptions, and TEN boundary
- `theory-validation-report.md` - Formula theory-vs-simulation report fields and attainment definitions

Each knowledge card exposes a structured `<reference-hint>` block near the top so skills can route by `<use-when>`, `<focus>`, and `<keywords>` before reading the full card.

## Skill Discovery

These skills can be discovered via:
- `.codex/skills/` (canonical location)
- `.claude/skills/` (symlinks)

Each skill's `SKILL.md` defines its purpose and usage conditions.
