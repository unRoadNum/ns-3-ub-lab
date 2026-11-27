# A Single Run Shows One Schedule, Not a General Ranking

<reference-hint>
<use-when>Use this reference when a small completion-time gap or one seed, phase, or offset setting decides an ordering.</use-when>
<focus>How to interpret one scheduled outcome, test ordering sensitivity with paired perturbations, and report the scope of the resulting claim.</focus>
<keywords>deterministic simulation, schedule, same-time event order, seed, phase, timing offset, ordering, paired comparison, distribution</keywords>
</reference-hint>

## Contents

- Core judgment
- Where schedule sensitivity comes from
- Choosing a perturbation
- Testing an ordering
- Reporting evidence
- Worked example
- Scope

## Core judgment

A deterministic run reports the outcome for one fully specified schedule. That schedule can depend on same-time event ordering, the initial state of a stateful selector or arbiter, shared state across traffic classes, and synchronized task or flow releases.

A single run supports a conclusion about that schedule. A broader performance ordering requires evidence across plausible schedule variations that preserve the comparison being studied.

If paired differences keep the same sign across a stated perturbation set, report that the ordering persisted over that set. If signs differ, report that the configurations were not separated by that experiment. Mixed signs do not establish equal performance.

## Where schedule sensitivity comes from

Schedule sensitivity is more likely when:

- a small end-to-end gap is comparable to run-to-run variation across schedule settings
- many tasks or flows start at the same simulated time
- a selector, arbiter, timer, or credit mechanism retains state that later events can change
- the claimed ranking comes from one seed, one initial phase, or one timing setting

A schedule setting is a model input. A seed or offset window does not represent calibrated physical randomness unless the model was specifically designed and validated for that purpose.

## Choosing a perturbation

Choose a perturbation that can reach the state involved in the claim.

- A round-robin phase setting can change the starting point of a cyclic selector.
- A task-release offset can change which event reaches a shared decision point first.
- A link-delay offset can change when traffic converges later in a run.
- A seed for a stateless hash selector does not perturb a phase that the selector does not have.

Check decision-level traces or intermediate state to verify that the perturbation changed the intended choice. An unchanged final metric does not prove that internal state was unchanged. It shows only that the observed metric did not change.

Offsets can also change the model trajectory and absolute completion time. Treat them as schedule interventions and describe their effect, rather than assuming a small offset is harmless.

## Testing an ordering

1. State the claim, the measured metric, and its exact completion boundary.
2. List the schedule choices that could affect the mechanism.
3. Select a perturbation that can reach those choices and verify the effect using relevant trace or state evidence.
4. Run both configurations with the same perturbation setting for each pair.
5. Choose the number of pairs to match the precision needed for the decision. There is no universal seed count.
6. Report the paired differences and the result over the tested perturbation set.

A zero-offset run is a particular schedule. It should be located in the observed distribution, not assumed to represent its center.

## Reporting evidence

For each pair, record the seed or perturbation setting, each arm's metric, and the signed difference. Summarize the number of positive, negative, and tied differences, along with a suitable distribution summary such as median, range, or interval.

Describe these evidence dimensions independently:

- Coverage, such as one schedule, paired seeds, or multiple layouts
- Observation, such as a final metric, a trace-derived event count, or a direct decision log
- Provenance, such as the normal working build or a diagnostic build

These describe different properties and are not interchangeable confidence levels. State which conclusion each observation supports and which parts remain unmeasured.

## Worked example

One large-flow pilot used a diagnostic per-flow start offset across all phases and compared three primary modes: magic, small-packet, and OKDSL. Magic included global and peer-wise variants. The target order magic < OKDSL < small-packet appeared in 11 of 15 paired seeds. Four seeds produced a different order. The OKDSL-to-magic and OKDSL-to-small-packet gaps stayed below 0.8 percent, while the absolute time shifted by about 0.5 ms from the zero-offset run. The result supports schedule sensitivity in that setup, not a general ranking.

A separate small-flow check used a 4 KiB workload with a zero-offset control and three offset seeds. The observed order stayed the same and the timing changes were 5–18 ns. This is a separate workload and sample, not more seeds from the large-flow pilot.

The per-flow, all-phase offset was a diagnostic extension. The built-in initial-task offset in the working tree is per source and applies only to tasks without phase dependencies. Record the build and exact offset mechanism when using a diagnostic extension.

## Scope

These practices apply to deterministic simulations with same-time ties or shared state, including path selection, arbitration, timers, credits, and synchronized releases. Results describe the tested model schedules. They do not by themselves establish physical-device behavior.
