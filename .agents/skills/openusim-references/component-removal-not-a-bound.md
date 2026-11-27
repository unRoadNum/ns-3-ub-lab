# Component Removal Is Not a Performance Bound

<reference-hint>
<use-when>Use this reference when a component-removed baseline is treated as a guaranteed lower or upper performance bound.</use-when>
<focus>How removing a component changes direct cost and shared state, and what evidence is needed to interpret the resulting comparison.</focus>
<keywords>control traffic, ablation, shared state, path selector, retransmission timer, component removal, performance bound, comparison</keywords>
</reference-hint>

## Contents

- Core judgment
- Why removal can change the sign
- Worked example
- How to evaluate an ablation
- Evidence and scope
- Safe and unsafe conclusions

## Core judgment

Removing a component can reduce its direct cost while also changing the state transitions of the remaining system. When the removed component influences a selector, queue, timer, credit, or release schedule, the measured effect can have either sign.

A component-removed baseline is a reference for the tested configuration. It is a mathematical performance bound only when the system provides a monotonic relationship: adding the component must add nonnegative cost and must not improve or otherwise alter the behavior of the remaining work. Shared state and feedback often invalidate that assumption.

## Why removal can change the sign

Consider a treatment that sends data and a small control class, while a baseline sends only data.

- A control packet that traverses a shared cyclic selector can change the path assigned to later data.
- Control traffic can affect when cumulative ACK progress reaches a retransmission timer.
- Added packets can change queue order, credit use, or the start time of a later phase.
- Removing packets can reduce serialization and contention.

Each mechanism can improve or worsen completion. Packet count alone does not determine the sign.

## Worked example

In one matched 16-flow, one-rail, one-step comparison using the same DDIE entry, explicit peer-sync completed about 1.256 ms earlier than DATA-only under a 25.6 us base timeout. Under a 100 us timeout, the two arms recorded no duplicate-PSN DATA records and peer-sync completed about 28 us later. The sign changed with the timer regime in this case. The DATA-only result is a comparison reference for these settings, not a bound for other settings or workloads.

A separate single-flow trace connected an early timeout to ACK timing. It provides event-level evidence for that flow and should not be blended with the aggregate counts or completion comparison above.

## How to evaluate an ablation

1. State exactly which behavior the treatment adds or removes.
2. Match workload, topology, runtime path, parameters, and completion boundary where possible.
3. Measure both direct work, such as packet bytes or service demand, and the system outcome.
4. Trace the shared state that the component can affect, such as selector decisions, ACK progress, queueing, or credit return.
5. Use a second intervention on the suspected mechanism when causal attribution matters.
6. Interpret an unchanged final metric narrowly. It means no change was observed in that metric under those settings. Internal state may still have changed.

An ablation can estimate the total effect of removing a component in a matched setup. It does not automatically isolate the component's direct cost from the state changes caused by its removal.

## Evidence and scope

Describe evidence along independent dimensions:

- Coverage, such as one run, paired seeds, or multiple layouts
- Observation, such as a final metric, a trace-derived event count, or a direct event log
- Provenance, such as the normal working build or a diagnostic build

State what each observation supports. A final-time difference supports a configuration-specific effect. A direct event log can support a mechanism claim. Neither alone proves a universal bound.

## Safe and unsafe conclusions

Safe:

- A component-removed baseline is a reference unless monotonicity has been established.
- Adding or removing a packet class can change the sign through shared state.
- The observed sign belongs to the workload, parameters, runtime path, and completion boundary that were tested.
- An unchanged output metric supports only an unchanged result at that observation boundary and configuration.

Unsafe:

- A DATA-only baseline is always faster or always slower than the protocol.
- A smaller packet count is automatically a lower performance bound.
- A final-time difference identifies the exact shared-state mechanism.
- One single-seed ordering proves a component's universal effect.
