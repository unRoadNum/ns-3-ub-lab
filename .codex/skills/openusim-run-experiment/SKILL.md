---
name: openusim-run-experiment
description: Use when an approved OpenUSim experiment specification needs case generation, simulation execution, or explicit run-error handling.
---

# OpenUSim Run Experiment

## Overview

Use repo-native tools to turn an approved OpenUSim package into runnable case files and concrete runs. For `single-case`, this means one stable `experiment-spec.md`. For `experiment-group`, this means preparing or executing the planned matrix and command manifest without inventing new cases, predictions, or output directories. Keep generated Python bounded and explicit: topology scripts must write CSVs directly into each case directory, parameter validation must happen before run, and transport-channel expectations must follow the chosen `transport_channel_mode` (default `on-demand` unless the user explicitly wants precomputed TP mappings). `prepare-only` generates or verifies case inputs and records durable readiness without executing `./ns3 run`; it is the required input boundary before TEN ranking and remains available for an explicitly requested formula-first path. Run does not calculate TEN rankings or formula bounds.

## When to Use

- The experiment package is approved for generation or execution.
- The user wants to build a runnable case from the planned experiment.
- The user wants to run the case and understand explicit execution failures.
- The user wants to execute an approved OpenUSim experiment-group matrix.

Do not use this skill to define experiment intent or to perform final result interpretation.

## Input from Plan Stage

- `{planning_mode}`: `single-case` or `experiment-group`
- `{package_root}`: Full path to package root under `scratch/` (e.g., `scratch/20260322-flowcontrol-ablation/`)
- `{execution_mode}`: `prepare-only` or `execute`
- `single-case` packages contain `experiment-spec.md`
- `experiment-group` packages contain `experiment-plan.md`, `matrix.yaml`, `command-manifest.yaml`, `run-ledger.md`, and `cases/<case-id>/experiment-spec.md`
- `experiment-group` execution requires `execution-selection.yaml`; preparation does not

All generation and execution happen within `{package_root}/` or explicitly listed case directories.

## The Process

Completion criterion: in `prepare-only`, a single case or every matrix case has generated or verified inputs and a durable preparation result, and no `./ns3 run` command has executed. In `execute`, a single case has a recorded result or explicit failure, or every selected matrix case has a recorded result or explicit failure while every unselected case remains visible as `skipped`.

1. **Verify prerequisites:**
   a. **Accept `{planning_mode}` and `{package_root}` from plan stage**
   b. For `single-case`, read `{package_root}/experiment-spec.md`
   c. For `experiment-group`, read `{package_root}/experiment-plan.md`, `{package_root}/matrix.yaml`, `{package_root}/command-manifest.yaml`, `{package_root}/run-ledger.md`, and every listed per-case `experiment-spec.md`
   d. For `execution_mode: execute`, also read `{package_root}/execution-selection.yaml`
   e. **Check completeness:** verify all required sections and package artifacts exist
   f. **If package is incomplete:** return to `openusim-plan-experiment`
   g. For every AllReduce case, require explicit `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, `ar_rhd`, or a bounded custom algorithm with an approved reference `traffic.csv` or `custom-traffic-skeleton` schedule. If this is missing, return to Plan before generating any case CSV

2. Parse the package and extract execution parameters. For `experiment-group`, Plan owns the matrix: follow `matrix.yaml` and `command-manifest.yaml`; do not add or remove matrix rows.
3. Confirm overwrite risk, output collisions, checkpoint policy, and declared artifact contract before changing case artifacts or running any simulation.
4. **Generate topology script in each case directory:**
   a. Read topology family and parameters from spec
   b. Select code template from `../openusim-references/topology-options.md` Generation Patterns
   c. Generate `generate_topology.py` by substituting parameters and set `graph.output_dir` to that case directory
   d. Run the generated script
   e. Verify outputs: `node.csv`, `topology.csv`, `routing_table.csv`, and `transport_channel.csv` only when `transport_channel_mode = precomputed`; otherwise keep the default `on-demand` path
5. Generate `traffic.csv` through `scratch/ns-3-ub-tools/traffic_maker/build_traffic.py` when the workload is not a reference file.
6. Validate explicit overrides against the runtime parameter catalog before writing `network_attribute.txt`; stop early on unsupported keys.
7. Write a full `network_attribute.txt` snapshot through the thin query-based writer.
8. Run the light case-file gate before execution, passing the planned `transport_channel_mode`.
9. Record preparation status, input artifact inventory, and failure in `experiment-spec.md` for `single-case`, or in `run-ledger.md` for every `experiment-group` row. A group preparation failure does not remove the matrix row.
10. For `execution_mode: prepare-only`, stop here. Never invoke `./ns3 run`, even when case inputs already existed and passed the gate. For an algorithm-selection group, hand the prepared comparable case groups to Theory for TEN ranking. For an explicitly requested formula-first path, hand the prepared case to Theory for formula calculation. Do not start either calculation inside Run.
11. For `experiment-group` with `execution_mode: execute`, validate `execution-selection.yaml` before running:
    - `run_case_ids` and `skip_case_ids` contain only IDs from `matrix.yaml`
    - the two lists are disjoint and together cover every matrix row exactly once
    - every selected case is preparation-ready
12. For `experiment-group`, mark every `skip_case_ids` row as `skipped` in `run-ledger.md`; do not delete its matrix row, manifest command, ranking artifact, formula artifact, or status history.
13. For `single-case`, run the approved command recorded in `experiment-spec.md`. For `experiment-group`, run only manifest commands whose `case_id` is in `run_case_ids`; execute canary or checkpoint cases before later groups when declared. Do not synthesize or edit group commands from the selection.
14. If the user explicitly requested post-run formula validation and simulation outputs exist, use the case-level formula stage after execution; do not write shared formula artifacts.
15. Lightweight checks only: during run, perform only lightweight checks from `controlled-experiment-method.md`: artifact presence, metric availability, obvious prediction direction, repeated failure patterns, and output collisions.
16. Apply checkpoint policy. Stop for safety stops, `pause_for_user` triggers, or explicit `manual_approval_gate: true`.
17. Record only durable execution facts in `experiment-spec.md` or `run-ledger.md`.

## Stop And Ask

- **The experiment package does not exist or is incomplete** — return to plan stage.
- An AllReduce `experiment-spec.md` does not name `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, `ar_rhd`, or a bounded custom algorithm and schedule source — return to plan stage before case generation.
- **Repo startup facts block execution** — return to welcome stage.
- The `experiment-group` package has no matrix, command manifest, artifact contract, checkpoint policy, or initialized run ledger.
- `execution_mode: execute` has no `execution-selection.yaml`, contains an unknown or duplicate case ID, or does not partition the complete matrix.
- A case in `run_case_ids` has a preparation failure; fix it or ask the user to move that exact ID to `skip_case_ids`.
- The manifest would overwrite outputs or let parallel cases write the same summary/report artifact.
- The topology family in the spec has no mapped code template in `../openusim-references/topology-options.md`, and the bound facts are still insufficient for a bounded `custom-graph`.
- The explicit parameter overrides fail runtime-catalog validation — return to plan stage with the unsupported keys.
- Existing repo tools cannot express the requested case without a new bounded decision.

## Handoff

Stay in this skill when:

- the case is still being generated
- the simulation has not completed
- the current failure is an explicit execution problem
- an `experiment-group` matrix is partially complete and checkpoint policy says to continue

Hand off to `openusim-theory-validate` when:

- `execution_mode: prepare-only` completed for a single case or experiment group and the next requested action is TEN ranking or explicit formula validation
- no simulation command was executed

Hand off to `openusim-analyze-results` when:

- the simulation completed and output artifacts exist
- the simulation failed or stalled, and there are console messages, partial outputs, or error logs to interpret
- the user wants interpretation rather than more execution retries
- an `experiment-group` run has completed, paused, or failed with enough artifacts for subset analysis

Before handoff for `single-case`, record in `experiment-spec.md`:

- the actual case path
- the exact run command or runtime switches that materially affect interpretation
- the presence of key output artifacts
- explicit execution failures that remain unresolved

Before handoff for `experiment-group`, record in `run-ledger.md`:

- per-case status, exact command, return code, timing, artifact inventory, failure category, and retryability
- checkpoint policy confirmation and checkpoint decisions
- interim observations marked as interim
- skipped, failed, paused, and completed cases

Return to `openusim-welcome` when:

- repo startup facts are missing and block execution

Return to `openusim-plan-experiment` when:

- the experiment package is incomplete or contradictory
- the user changes the experiment definition instead of retrying execution

## Integration

- Called by: `openusim-plan-experiment`, `openusim-theory-validate`
- Hands off to: `openusim-theory-validate` after `prepare-only` when TEN ranking or explicit formula validation is requested; `openusim-analyze-results` after `execute`
- May return to: `openusim-welcome`, `openusim-plan-experiment`
- Tool entry points:
  - `scratch/ns-3-ub-tools/net_sim_builder.py`
  - `scratch/ns-3-ub-tools/traffic_maker/build_traffic.py`
- Required references:
  - `README.md`
  - `QUICK_START.md`
  - `scratch/README.md`
  - `scratch/ns-3-ub-tools/README.md`
  - `../openusim-references/spec-to-toolchain.md`
  - `../openusim-references/topology-options.md`
  - `../openusim-references/workload-options.md`
  - `../openusim-references/spec-rules.md`
  - `../openusim-references/transport-channel-modes.md`
  - `../openusim-references/controlled-experiment-method.md`

## Common Mistakes

- Copying or modifying `user_topo_*.py` scripts instead of generating new scripts from code templates.
- Forgetting to set `graph.output_dir` to the case directory, which leaves generated CSVs under a timestamped subdirectory instead of `{case_dir}/`.
- Treating `custom-graph` as unsupported just because it is not a named topology family.
- Writing unvalidated override keys into `network_attribute.txt` and discovering the mistake only at run time.
- Writing legacy override keys such as `ns3::UbQueueManager::ResumeOffset`, `ns3::UbSwitch::EnableCBFC`, `ns3::UbSwitch::EnablePFC`, or `ns3::UbApiThread::*`; use the migration table in `spec-to-toolchain.md`.
- Asking the user to precompute `transport_channel.csv` even though the default path should remain `on-demand`.
- Requiring `transport_channel.csv` even when the chosen `transport_channel_mode` is `on-demand`.
- Treating `--mtp-threads` as part of experiment intent instead of runtime execution.
- Turning the case checker into a heavy semantic validator.
- Designing a new matrix during run instead of returning to plan.
- Changing predictions after seeing outputs.
- Treating run-time mismatch notes as final causal analysis.
- Running parallel cases that write the same output artifact.
- Running TEN ranking or formula validation inside Run instead of stopping after `prepare-only`.
- Running formula validation into a shared output directory for multiple cases.
- Executing selected cases before TEN ranking and user selection when the experiment is an algorithm-selection group.
- Requiring `execution-selection.yaml` for single-case execution.
- Executing all manifest commands while ignoring `execution-selection.yaml`.
- Deleting skipped cases from `matrix.yaml` or `command-manifest.yaml`.
- Hiding explicit execution errors instead of surfacing them and using them to drive the next decision.
- Stating default parameter values (bandwidth, delay, etc.) from memory instead of querying the runtime catalog via `load_or_build_parameter_catalog()`. Always use the catalog; do not recite static values.
- Proceeding with generation when `experiment-spec.md` does not exist or is incomplete.
- Generating AllReduce traffic from a spec that names only the workload family and leaves the concrete algorithm implicit.
