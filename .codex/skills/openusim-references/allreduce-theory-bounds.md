# AllReduce Theory Bounds

<reference-hint>
<use-when>Use this reference when computing formula-only AllReduce bounds or interpreting theory-vs-simulation gaps.</use-when>
<focus>Ring, Halving-Doubling, Recursive Halving-Doubling, and NHR formulas, units, inputs, and assumptions.</focus>
<keywords>allreduce, ar_ring, ar_nhr, ar_rhd, formula, N, S, B, L, completion time, bandwidth</keywords>
</reference-hint>

## Contents

- Scope
- Inputs and units
- Unified model
- Ring
- Halving-Doubling and Recursive Halving-Doubling
- NHR
- Case input mapping
- Multiple communication domains
- Bound semantics and assumptions
- Post-run comparison

## Scope

Use a formula-only algorithm model for `ar_ring`, `ar_rhd`, and `ar_nhr`. The model does not resolve routes, phase DAGs, hop counts, multipath allocation, physical-link contention, or bottleneck resources.

## Inputs and units

| Symbol | Meaning | Unit |
|---|---|---|
| `N` | Ranks/cards participating in one AllReduce communication domain | count |
| `S` | AllReduce input payload held by each rank before the collective | Byte/rank |
| `B` | Scalar bandwidth available to a modeled exchange | bit/s |
| `L` | Scalar static latency paid by one algorithm communication step | seconds or converted time unit |

Because `S` is Byte and `B` is bit/s, every data-transfer term is `8 * S / B`. `S` is neither `N * S` nor the post-AllReduce data volume. AllReduce preserves the per-rank tensor size.

## Unified model

Write every supported formula as:

```text
T = K_L * L + K_S * (8 * S / B)
```

`K_L` counts serialized algorithm steps. `K_S` is the normalized per-rank communication-volume factor. Reduction changes values but does not concatenate tensors.

## Ring

Ring Reduce-Scatter and Ring AllGather each execute `N - 1` steps. Every step transfers one `S / N` chunk per rank.

```text
T_ring = 2 * (N - 1) * L + 2 * ((N - 1) / N) * (8 * S / B)
K_L = 2 * (N - 1)
K_S = 2 * (N - 1) / N
```

## Halving-Doubling and Recursive Halving-Doubling

For power-of-two `N > 1`, `ar_rhd` uses the Halving-Doubling branch.

```text
k = log2(N)

T_HD = 2 * k * L + 2 * ((N - 1) / N) * (8 * S / B)
K_L = 2 * k
K_S = 2 * (N - 1) / N
```

For non-power-of-two `N > 1`, `ar_rhd` uses the Recursive Halving-Doubling branch.

```text
p = floor(log2(N))

T_RHD = (3 + 2 * p) * L + 2 * (2 - 1 / 2^p) * (8 * S / B)
K_L = 3 + 2 * p
K_S = 2 * (2 - 1 / 2^p)
```

The algorithm label remains `ar_rhd`; `effective_variant` records which branch was evaluated. For `N = 1`, use the zero-communication result `T_RHD = 0`.

## NHR

NHR Reduce-Scatter and AllGather each execute:

```text
k = ceil(log2(N))
```

Each stage communicates a subset of the rank's `S / N` slices. Across all stages, each rank sends `(N - 1) * S / N` in Reduce-Scatter and the same amount in AllGather. Therefore:

```text
T_NHR = 2 * k * L + 2 * ((N - 1) / N) * (8 * S / B)
K_L = 2 * k
K_S = 2 * (N - 1) / N
```

This formula applies to both power-of-two and non-power-of-two `N > 1`. It uses ideal `S / N` slicing and ignores reduction compute and implementation-level slice-alignment differences. For `N = 1`, use the zero-communication result `T_NHR = 0`.

## Case input mapping

For a prepared OpenUSim case, resolve:

- algorithm from `experiment-spec.md`
- `N` from `comm_domain_size`
- `S` from per-rank `data_size`
- `B` from uniform `topology.csv` `bandwidth`
- `L` from uniform `topology.csv` `delay`

`topology.csv` is only a source for scalar proxies. `L` is not a route end-to-end delay and `B` is not a computed bottleneck bandwidth. If either column is nonuniform, require an explicit scalar override rather than averaging or selecting a path.

## Multiple communication domains

Apply the formula to one communication domain. For several equal, independent domains that run concurrently, the ideal whole-case completion time is the maximum domain time. Because their `N/S/B/L` inputs are equal, this equals one formula result. Do not multiply by `domain_count`.

This assumption does not model inter-domain contention. Any observed contention belongs to the simulation comparison, not the formula.

## Bound semantics and assumptions

The result is an optimistic algorithmic completion-time lower bound under its stated scalar communication assumptions. The derived per-rank bandwidth is an upper bound:

```text
per_rank_effective_bandwidth_upper_bound = 8 * S / T
```

Always state that the model ignores:

- topology path length, routing, multipath, and link sharing
- reduction compute cost
- packet headers and control traffic
- queueing and scheduling
- flow-control and congestion-control waiting
- retransmission
- overlap imperfections and implementation overhead

Do not report a bottleneck phase/resource from this model.

## Post-run comparison

Use the same per-rank payload definition for theory and simulation:

```text
completion_time_attainment = T_theory / T_simulation
bandwidth_attainment = BW_simulation / BW_theory
```

If simulation is faster than the bound, first check `N/S/B/L`, Byte-to-bit conversion, time units, and task makespan extraction. A slower simulation establishes a gap but does not identify its cause.
