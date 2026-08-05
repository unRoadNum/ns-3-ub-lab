---
name: openusim-plan-experiment
description: Use when the user wants to design, refine, generate, or run one OpenUSim experiment whose definition is still incomplete.
---

# OpenUSim Plan Experiment

## Overview

Turn a natural-language OpenUSim goal into a runnable single-case package or an experiment-group package. Only solve one blocking planning decision per turn, but choose the planning mode early: use `single-case` for a smoke, reproduction, or one concrete simulation; use `experiment-group` for comparisons, parameter sweeps, controlled-variable studies, or "which is better" questions. Unless the user explicitly asks to precompute TP mappings, default `on-demand` `transport_channel_mode` behavior is acceptable. Use `absolute-sweep` when no baseline is selected; use `baseline` only with a user-selected control. Treat `AllReduce` as unresolved until the user selects `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, `ar_rhd`, or a bounded custom algorithm; never infer Ring. Pre-run theory is optional: offer it after an experiment-group matrix, or for a supported single case only when requested or the next action is ambiguous. Theory approval covers preparation and calculation, never simulation.

## When to Use

- The user wants to design a new experiment or experiment group.
- The user wants to refine an old case into a new experiment.
- The user asks to generate or run, but the experiment definition is still incomplete.
- The user wants to create a new single case whose inputs will feed pre-run theory.

Do not use this skill for a symbolic formula explanation, a direct calculation from user-provided `algorithm/N/S/alpha/beta`, repo startup verification, or completed-run interpretation.

## The Process

Output one line (using user's language) telling the user about the planning process, then bind the user-provided facts and ask for the next input. Follow the steps below:

Completion criterion: the chosen package root exists, all required artifacts for its mode exist (`experiment-spec.md` for `single-case`; `experiment-plan.md`, `matrix.yaml`, `command-manifest.yaml`, `run-ledger.md`, and per-case specs for `experiment-group`), and the next handoff has explicit user approval. For an experiment group, the pre-run theory decision is recorded before handoff. For a supported single case, any discussed pre-run theory decision is recorded before handoff.

1. Bind the user-provided facts before asking for more input.
2. Classify the first meaningful request as `broad`, `semi-specified`, or `reference-based`.
3. Choose `planning_mode`:
   - `single-case` for a smoke, reproduction, debug run, or one concrete topology/workload/parameter combination
   - `experiment-group` when the user asks to compare, A/B, validate impact, sweep parameters, use a baseline, or manage control/treatment cases
4. For `experiment-group`, apply `controlled-experiment-method.md` before case artifact generation:
   - define `claim`
   - choose `comparison_mode: baseline` with a user-selected `control`, or `comparison_mode: absolute-sweep` with `role: sweep` cases
   - define treatments or sweep cases with one main `changed_variable` per block
   - list `fixed_controls`, including the concrete workload algorithm
   - pre-register `prediction`, `reason`, `falsification_signal`, and `evidence_plan`
   - choose `checkpoint_policy`
5. Resolve the first unstable OpenUSim case slot in this order:
   - `goal`
   - `topology_shape` — validate parameter constraints from `topology-options.md` immediately (e.g. `host_num % leaf_sw_num == 0` for Clos or `group_num == routers_per_group * global_links_per_router + 1` for canonical Dragonfly); reject invalid values before proceeding
   - `routing_intent`
   - `workload` — if the user says AllReduce without a concrete algorithm, ask one bounded question with the three most relevant choices among `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, and `ar_rhd`, plus user-provided/custom as the fourth choice; never infer the algorithm from topology, scale, an example case, or theory support level. For non-builtin workloads, follow the `custom-traffic-skeleton` decomposition steps in `workload-options.md`
   - `network_overrides` — verify parameter keys exist in the runtime catalog; for enum parameters, verify values against the catalog description or C++ source (see `spec-to-toolchain.md` "Parameter value validation boundary"); warn the user if a value cannot be confirmed
   - `observability`
   - `approval_ready`
6. Ask only one smallest blocking question per turn.
7. Use bounded `1/2/3/4` choices only when they help the user decide.
8. **When all slots are resolved and user approves generation/execution:**
   a. **Apply the AllReduce algorithm gate:** built-in AllReduce requires explicit `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, or `ar_rhd`; custom AllReduce requires an approved reference `traffic.csv` or `custom-traffic-skeleton` schedule. If the algorithm is missing, do not create the package directory or case artifacts
   b. **Determine package root:** Propose semantic package name with timestamp: `YYYYMMDD-<semantic-name>` (e.g., `20260322-clos-32hosts-bw-test`), form path as `scratch/{package_name}/`
   c. **Create package root if not exists**
   d. For `single-case`, create `{case_dir}/experiment-spec.md` from `../openusim-references/spec-rules.md`
   e. For `experiment-group`, create `{package_root}/experiment-plan.md`, `{package_root}/matrix.yaml`, `{package_root}/command-manifest.yaml`, `{package_root}/run-ledger.md`, and `cases/<case-id>/experiment-spec.md` files
   f. Verify package completeness by mode
   g. Announce handoff readiness with the package root and planning mode
9. **After a single-case package is generated:**
   a. If the user explicitly requested pre-run theory for `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, or `ar_rhd`, record `pre_run_theory: enabled`, request approval for `execution_mode: prepare-only`, and do not treat that approval as permission to simulate.
   b. If the user explicitly requested direct simulation, do not delay it with an unsolicited theory question; request normal simulation approval and hand off with `execution_mode: execute`.
   c. If the next action is genuinely ambiguous for a supported AllReduce case, ask one question: whether to prepare inputs and calculate theory first or proceed directly to simulation.
   d. If the user declines an offered theory calculation, record `pre_run_theory: declined` and continue through the normal simulation-approval path.
   e. Do not offer this branch for smoke, reproduction, debug, custom, unsupported, or non-AllReduce workloads.
10. **After an experiment-group matrix is generated:**
   a. Present its rows in matrix order using `case_id`, `display_name`, `topology_summary`, role, and the changed variable so the user can identify every topology without opening YAML.
   b. Ask whether the user wants pre-run theory validation.
   c. Record `pre_run_theory: enabled | declined` in `experiment-plan.md` and `run-ledger.md`.
   d. If enabled, request approval for `execution_mode: prepare-only` and hand off to Run. Do not treat this approval as permission to execute `./ns3`.
   e. If declined, ask separately for simulation approval. After approval, write `execution-selection.yaml` with every matrix case in `run_case_ids` and an empty `skip_case_ids`, then hand off to Run with `execution_mode: execute`.

## Stop And Ask

- The user wants a baseline comparison but the user-selected control, changed variable, or success metric is unclear.
- The experiment group would change multiple variables but the user has not accepted an `interaction-study` interpretation.
- The checkpoint policy for an experiment group is not chosen.
- The requested topology facts are still too incomplete to express as a bounded `custom-graph` or a supported family.
- The requested routing intent cannot be expressed through repo-native route generation or a bounded manual route table.
- The user selected the AllReduce workload family but has not selected `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, `ar_rhd`, or a bounded custom algorithm.
- The user asks for a parameter that is not in the current project parameter surface and cannot be confirmed from the runtime catalog or documented UB globals.
- The user asks to generate or run before the planning gate is satisfied.
- The experiment-group matrix exists but the user has not decided whether to calculate pre-run theory bounds.
- A supported single-case theory choice was offered because the next action was ambiguous, but the user has not chosen theory-first or direct simulation.
- Startup facts are missing and block execution decisions.
- Repo startup facts have not been verified for this session and the user is approaching generation approval.

## Case Directory Naming

All experiment packages are created under `scratch/` with the following naming convention:

```
scratch/YYYYMMDD-<semantic-name>/
```

- `YYYYMMDD`: Date stamp (e.g., `20260322`)
- `<semantic-name>`: Short semantic description (e.g., `clos-32hosts-bw-test`, `ring-8nodes-a2a`, `flowcontrol-ablation`)

**Examples:**
- `scratch/20260322-clos-32hosts-bw-test/`
- `scratch/20260322-ring-8nodes-a2a/`
- `scratch/20260322-flowcontrol-ablation/`

For `single-case`, `experiment-spec.md` is written inside this directory: `scratch/YYYYMMDD-<name>/experiment-spec.md`. For `experiment-group`, shared artifacts are written at the package root and per-case specs are written under `scratch/YYYYMMDD-<name>/cases/<case-id>/experiment-spec.md`.

This `{package_root}` is passed to `openusim-run-experiment` for generation and execution.

## Handoff

Stay in this skill when:

- the experiment goal is still ambiguous
- topology shape, routing intent, or workload is still unresolved
- `experiment-group` claim, comparison mode, treatment or sweep cases, prediction, falsification signal, evidence plan, or checkpoint policy is unresolved; in baseline mode this also includes the user-selected control
- the user has not explicitly approved generation or execution

Hand off to `openusim-run-experiment` when:

- the applicable `prepare-only` or `execute` conditions below are satisfied

Hand off to `openusim-run-experiment` in `prepare-only` mode when:

- Step 8 of The Process is complete (package written and verified, `{package_root}` determined)
- The experiment goal is stable
- Topology, workload, network parameters, and observability are concrete enough to run
- For `experiment-group`, `matrix.yaml`, `command-manifest.yaml`, artifact contract, and checkpoint policy are concrete enough that run-stage does not invent cases
- The user enabled pre-run theory and explicitly approved case-input preparation
- **Handoff data:** `{planning_mode}`, `{package_root}`, `execution_mode: prepare-only`, and case directories under `scratch/`

Hand off to `openusim-run-experiment` in `execute` mode when:

- For `single-case`, the user explicitly approved simulation execution; no `execution-selection.yaml` is required.
- For `experiment-group`, the user declined pre-run theory, explicitly approved simulation, and `execution-selection.yaml` partitions every matrix case into `run_case_ids` and `skip_case_ids`.
- **Handoff data:** `{planning_mode}`, `{package_root}`, and `execution_mode: execute`

Before handoff for `single-case`, ensure `{case_dir}/experiment-spec.md` exists on disk with all required sections from `../openusim-references/spec-rules.md`. The file must contain:

- the confirmed experiment goal
- the chosen topology path or `custom-graph` realization facts
- the chosen routing intent
- the chosen workload path
- for AllReduce, the explicit `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, `ar_rhd`, or bounded custom algorithm and its schedule source
- the chosen network parameter overrides
- the chosen transport channel mode (default `on-demand`, unless the user explicitly asked for precomputed TP mappings)
- the chosen observability mode
- any assumptions needed to make execution concrete
- when pre-run theory was discussed, `pre_run_theory: enabled | declined` and its approval scope

Before handoff for `experiment-group`, ensure the package root contains:

- `experiment-plan.md` with claim, simulator boundary, comparison mode, optional user-selected control, treatments or sweep cases, fixed controls including the concrete workload algorithm, prediction, falsification signal, evidence plan, and checkpoint policy
- `matrix.yaml` with one row per case
- `command-manifest.yaml` with commands or command templates for each case
- `run-ledger.md` initialized with preparation, theory, and run status for every case
- `cases/<case-id>/experiment-spec.md` for every matrix row

Return to `openusim-welcome` when:

- repo startup facts are missing and block execution

## Integration

- Called by: user requests for experiment design, `openusim-welcome`, `openusim-analyze-results`
- Hands off to: `openusim-run-experiment` (`prepare-only` or `execute`)
- May return to: `openusim-welcome`
- Required references:
  - `../openusim-references/topology-options.md`
  - `../openusim-references/workload-options.md`
  - `../openusim-references/spec-rules.md`
  - `../openusim-references/spec-to-toolchain.md`
  - `../openusim-references/controlled-experiment-method.md`

## Communication-Domain Matrix Entry

Use `scripts/domain_experiment_matrix.py` after the physical base case and sweep inputs are approved. It generates one complete runnable case per communication-domain size. Every case contains all equal-sized, non-overlapping domains over the host set; it never creates one case per individual domain.

`--rank-mapping`, algorithm, data size, phase delay, topology, routes, attributes, transport mode, and observability remain fixed. `--baseline-size` is optional and user-selected. When omitted, the matrix uses `comparison_mode: absolute-sweep` and `role: sweep`; when supplied, it uses `comparison_mode: baseline` with `control` and `treatment` roles.

```bash
python .codex/skills/openusim-plan-experiment/scripts/domain_experiment_matrix.py \
  --base-case scratch/clos_32hosts-4leafs-8spines_pod2pod \
  --package-dir scratch/20260720-clos-domain-size-sweep \
  --host-count 32 \
  --comm-domain-sizes 4 8 16 32 \
  --rank-mapping linear \
  --algo ar_ring \
  --data-size 1GB
```

## Common Mistakes

- Ignoring already-provided facts and falling back to a generic intake.
- Asking a full questionnaire when one missing decision is enough.
- Forcing an innovative topology back into a template family when the user already gave enough facts for a bounded `custom-graph`.
- Leaving routing intent implicit and hoping run-stage defaults match the user's goal.
- Treating `AllReduce` as a complete workload definition or silently defaulting it to `ar_ring`.
- Prompting the user to configure `transport_channel.csv` even though the default path should stay `on-demand` unless they explicitly want precomputed TP mappings.
- Treating runtime switches such as `--mtp-threads` as core experiment-definition slots.
- Treating a comparison as a single case and losing the control/treatment relationship.
- Selecting the first or smallest communication-domain size as a baseline without user input.
- Treating one individual communication domain as a complete domain-size sweep case.
- Letting run-stage invent `matrix.yaml`, predictions, commands, or output directories.
- Adding predictions after seeing results.
- Starting generation or backend inspection before the planning gate is satisfied.
- Starting theory or simulation immediately after matrix generation without the corresponding explicit user decision.
- Treating optional theory approval as simulation approval.
- Removing matrix rows because their predicted theoretical result looks weak.
- Accepting topology parameters without checking constraints (e.g. `host_num % leaf_sw_num == 0` for clos-spine-leaf).
- Treating `DF` and `DF+` as interchangeable, or accepting a classic Dragonfly without confirming `hosts_per_router`, `routers_per_group`, `global_links_per_router`, and `group_num` or validating their canonical constraint.
- Hardcoding parameter enum values from memory instead of verifying against the runtime catalog description or C++ source. Always check the actual source before telling the user a value is valid or invalid.
- Rejecting a non-builtin workload pattern when `custom-traffic-skeleton` in `workload-options.md` provides a concrete decomposition path.
- Sending a symbolic formula question or direct-input calculation through case planning.
- Forcing a theory question after the user explicitly requested direct single-case simulation.
