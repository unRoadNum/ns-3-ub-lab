# AllReduce Theory Bounds

<reference-hint>
<use-when>Use this reference when computing formula-only AllReduce bounds or interpreting theory-vs-simulation gaps.</use-when>
<focus>FullMesh, Ring, Halving-Doubling, Recursive Halving-Doubling, NHR, and NHR Oneshot alpha-beta formulas, units, inputs, and assumptions.</focus>
<keywords>allreduce, ar_fullmesh, ar_ring, ar_nhr, ar_nhr_oneshot, ar_rhd, alpha, beta, formula, N, S, completion time, bandwidth</keywords>
</reference-hint>

## Contents

- Scope
- Inputs and units
- Alpha-beta model
- FullMesh
- Ring
- Halving-Doubling and Recursive Halving-Doubling
- NHR
- NHR Oneshot
- Case input mapping
- Multiple communication domains
- Bound semantics and assumptions
- Post-run comparison

## Scope

Use a formula-only algorithm model for `ar_fullmesh`, `ar_ring`, `ar_rhd`, `ar_nhr`, and `ar_nhr_oneshot`. The model does not resolve routes, phase DAGs, hop counts, multipath allocation, physical-link contention, or bottleneck resources.

These formulas provide explicit alpha-beta bounds and are not a topology-aware algorithm-ranking model. When the experiment asks which AllReduce algorithm to select for a prepared topology-aware case, use TEN for the ordinal ranking and keep formula results as separate, explicitly requested evidence. MTU/time-step settings, sparse advancement metadata, and TEN endpoint-injection seeds are outside this formula model and must not be treated as additional alpha-beta inputs.

## Inputs and units

| Symbol | Meaning | Unit |
|---|---|---|
| `N` | Ranks/cards participating in one AllReduce communication domain | count |
| `S` | AllReduce input payload held by each rank before the collective | Byte/rank |
| `alpha` | Scalar startup latency paid by one serialized algorithm step | seconds or converted time unit |
| `beta` | Scalar one-direction bandwidth available to a modeled exchange | Byte/s |

`S` and `beta` use matching Byte units, so transferring a message of `m` Byte contributes `m / beta` seconds. `S` is neither `N * S` nor the post-AllReduce data volume. AllReduce preserves the per-rank tensor size.

## Alpha-beta model

One communication exchange carrying `m` Byte is modeled as:

```text
T_exchange(m) = alpha + m / beta
```

Here `m` is only the message size of the exchange being modeled; it is not an output field. An algorithm's completion time is the sum of the exchanges that are serialized on its critical path. Exchanges in the same round are concurrent and are not added together. Reduction changes values but does not concatenate tensors.

## FullMesh

`ar_fullmesh` performs one ReduceScatter phase followed by one AllGather phase. Within each phase, the `N - 1` exchanges of a rank run concurrently over independent one-way links, and each exchange carries an ideal `S / N` slice. Therefore:

```text
T_FullMesh = 2 * alpha + 2 * (S / N) / beta
```

The formula assumes ideal equal slicing and that `beta` is the bandwidth of one independent link. It ignores reduction compute and byte-level slice-remainder effects. For `N = 1`, use `T_FullMesh = 0`.

## Ring

Ring Reduce-Scatter and Ring AllGather each execute `N - 1` steps. Every step transfers one `S / N` chunk per rank.

```text
T_Ring = 2 * (N - 1) * alpha + 2 * ((N - 1) / N) * (S / beta)
```

## Halving-Doubling and Recursive Halving-Doubling

For power-of-two `N > 1`, Halving-Doubling ReduceScatter and AllGather each execute:

```text
k = log2(N)
```

Across the `k` stages, each rank sends `(N - 1) * S / N` in ReduceScatter and the same amount in AllGather. Therefore:

```text
T_HD = 2 * k * alpha + 2 * ((N - 1) / N) * (S / beta)
```

For non-power-of-two `N > 1`, let:

```text
k = floor(log2(N))
```

The Halving-Doubling core operates on `2^k` active ranks, with one FoldIn stage before it and one FoldOut stage after it. Therefore:

```text
T_RHD = (2 + 2 * k) * alpha + 2 * (2 - 1 / 2^k) * (S / beta)
```

For `N = 1`, use `T_RHD = 0`.

## NHR

NHR Reduce-Scatter and AllGather each execute:

```text
k = ceil(log2(N))
```

Each stage communicates a subset of the rank's `S / N` slices. Across all stages, each rank sends `(N - 1) * S / N` in Reduce-Scatter and the same amount in AllGather. Therefore:

```text
T_NHR = 2 * k * alpha + 2 * ((N - 1) / N) * (S / beta)
```

This formula applies to both power-of-two and non-power-of-two `N > 1`. It uses ideal `S / N` slicing and ignores reduction compute and implementation-level slice-alignment differences. For `N = 1`, use the zero-communication result `T_NHR = 0`.

## NHR Oneshot

`ar_nhr_oneshot` performs a full-buffer reduction over a binomial tree rooted at logical rank 0 and then broadcasts the full result over the same tree in reverse. Reduce and Broadcast each execute:

```text
k = ceil(log2(N))
```

The modeled critical path transfers the full per-rank payload `S` in every round. Therefore:

```text
T_NHR_Oneshot = 2 * k * alpha + 2 * k * (S / beta)
```

This formula applies to both power-of-two and non-power-of-two `N > 1`. It assumes local reduction after each Reduce receive, ignores reduction compute, and does not model slice alignment because every transfer carries the full `S`. For `N = 1`, use the zero-communication result `T_NHR_Oneshot = 0`.

## Case input mapping

For a prepared OpenUSim case, resolve:

- algorithm from `experiment-spec.md`
- `N` from `comm_domain_size`
- `S` from per-rank `data_size`
- `beta` from uniform `topology.csv` `bandwidth`, converted from bit/s to Byte/s
- `alpha` from uniform `topology.csv` `delay`

`topology.csv` is only a source for scalar proxies. Its `delay` is a static-latency proxy for `alpha`, not measured communication-library startup overhead, and its `bandwidth` is a line-rate proxy for `beta`, not a computed bottleneck bandwidth. If either column is nonuniform, require the corresponding `--latency` or `--bandwidth` override rather than averaging or selecting a path.

## Multiple communication domains

Apply the formula to one communication domain. For several equal, independent domains that run concurrently, the ideal whole-case completion time is the maximum domain time. Because their `N/S/alpha/beta` inputs are equal, this equals one formula result. Do not multiply by `domain_count`.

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

If simulation is faster than the bound, first check `N/S/alpha/beta`, bandwidth-unit conversion, time units, and task makespan extraction. A slower simulation establishes a gap but does not identify its cause.
