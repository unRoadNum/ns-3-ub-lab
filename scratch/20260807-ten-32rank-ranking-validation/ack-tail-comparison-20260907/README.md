# Default Transaction ACK: 32-Rank Before/After Comparison

The default 1ns evaluation passes the zero-overestimate gate on all 98 cases
with completed UB timing. All 98 cases are closer to UB after the change.
The 10ns sensitivity evaluation improves absolute error but fails the gate:
19 cases exceed UB. No output was clipped or fitted to UB timing.

## Results

| Metric | Before 1ns | After 1ns | Before 10ns | After 10ns |
|---|---:|---:|---:|---:|
| Completed TEN cases | 100 | 100 | 100 | 100 |
| Comparable completed UB cases | 98 | 98 | 98 | 98 |
| Mean absolute relative time error | 10.9265% | 2.9393% | 9.4242% | 2.5518% |
| TEN/UB strictly below 90% | 34 | 3 | 26 | 3 |
| TEN greater than UB | 0 | 0 | 0 | 19 |
| Maximum TEN/UB | 98.0283% | 99.6292% | 98.0367% | 107.4444% |
| Matched algorithm pairs | 184/193 | 187/193 | 184/193 | 187/193 |

At each time step, all 98 comparable cases have smaller absolute relative
error after the change. Being closer to UB does not imply remaining below UB.
The aggregate `zero_overestimate_gate_passed` in `summary.json` is false because
it includes both time steps. The default 1ns configuration passes separately.

Two original UB timeouts remain incomparable, while TEN evaluates both:

- `ring32__ar_fullmesh__4MB`
- `ring32__ar_rhd__4MB`

The three remaining cases below 90% at 1ns are:

| Case | Before (ns) | After (ns) | UB (us) | After TEN/UB |
|---|---:|---:|---:|---:|
| ndfm4x8__ar_fullmesh__64KB | 1045 | 1091 | 1.23164 | 88.5811% |
| ndfm4x8__ar_nhr__64KB | 4374 | 4561 | 5.23234 | 87.1694% |
| ndfm4x8__ar_nhr__256KB | 16910 | 17097 | 20.02252 | 85.3889% |

## Implemented Model

Each nonlocal RTP WRITE action receives one ideal transaction-ACK return tail.
ACK serialization uses 79 bytes: one carrier byte plus the RTP data-packet
header stack used to transport a transaction response. The reverse route
reuses the original endpoint ports and the existing HASH policy. Its cost is
serialization plus propagation plus intermediate-node forwarding delay.

ACKs have no queue, credit, allocation, or competing-link occupancy in this
minimal model. Intermediate segment responses and packet-level TP ACKs are
not simulated. The maximum data arrival time plus the ideal return delay is
rounded once to the completion layer. Each dependent phase waits for that
completion layer. Data fragment and logical byte accounting are unchanged.

No ACK mode CLI flag was added. The new summary and group contract identify
model version 2 and `data_plus_ideal_transaction_ack`. Case evaluation rejects
transport/workload combinations other than RTP + URMA_WRITE rather than
silently applying the 79-byte layout to other protocols.

## Why 10ns Can Overshoot

The endpoint ACK tail and existing discrete phase scheduling can exceed UB
timing despite omitting ACK queueing. For example, FullMesh-32, FullMesh
AllReduce, 64KB sends a 2048-byte slice per action over a direct 400Gbps link.
With 10ns propagation in each direction:

```text
data + ideal ACK per phase = 2048/50 + 10 + 79/50 + 10 = 62.54ns
1ns completion layers: 2 * ceil(62.54 / 1) * 1 = 126ns
10ns completion layers: 2 * ceil(62.54 / 10) * 10 = 140ns
UB task makespan: 131.92ns
```

Thus this case is below UB at 1ns and above UB at 10ns. The largest observed
10ns excess is `ndfm4x8__ar_ring__64KB`: 8.680us versus UB 8.0786us,
or 7.4444%. This example proves a quantization contribution; the remaining
cases are not claimed to have individually verified unique root causes.
Changing the scheduler to eliminate those effects is outside this ACK-only
implementation. Passing 1ns here is an empirical result, not a universal bound.

## Reproducibility and Controls

- 100 matrix cases x 2 frozen source versions x 2 time steps = 400 serial calls.
- All 400 calls completed successfully. No ns-3 simulation or build was run.
- The original `matrix.yaml` supplies algorithm, rank count and payload because
  the legacy Markdown payload format cannot be inferred by the current CLI.
- Both source versions use the same inputs, mapping, MTU and original seeds.
- Historical seeds are 0/0 for 98 cases and 2/2 for
  `ndfm4x8__ar_fullmesh__1MB` and `ring32__ar_rhd__1MB`, at both time steps.
  These are preserved historical settings, not newly fitted parameters.
- All 200 before-version times match the archived TEN times exactly.
- Input files, original UB records and task CSVs were verified unchanged.
- UB time is `max(taskCompletesTime(us))`; every comparable case starts at zero.
- Comparisons use raw CSV/JSON precision, not rounded times from the old report.

## Files

- `sources/ten_before.py`, `sources/ten_after.py`: frozen executable sources.
- `before/`, `after/`: summaries, commands, exit codes, wallclock and process logs.
- `manifest.json`: source/input hashes, reference seeds/times, UB provenance.
- `comparison.csv`: all 200 case/time-step comparisons, including UB timeouts.
- `overestimates.csv`: all 19 final overestimates, all at 10ns.
- `ranking_comparison.csv`: 40 topology/payload/time-step block comparisons.
- `summary.json`: aggregate results and the combined zero-overestimate gate.
- `group-smoke/`: successful two-candidate CLI ranking with the new contract.
- `verification.json`: unit test and artifact verification results.
- `run_comparison.py`: serial reproducibility driver; refuses existing run dirs.

Earlier attempts are preserved separately and are not the final comparison:

- `attempt-01-spec-inference-failed/`: legacy payload auto-inference failures.
- `attempt-02-uniform-seed0/`: all-zero-seed diagnostic run, not historical controls.
  It already overshot two UB cases before ACK; restoring historical seeds
  resolved the baseline discrepancy in the final controlled comparison.

## Tests and Deferred Documentation

`python -m unittest discover -s tests/openusim_skills -p test_ten_theory_bound_ranker.py -v`
passed all 13 tests. Checks include ACK timing, phase dependencies, multi-MTU
actions, local communication, time rounding, horizon overflow, bound reverse
ports, missing return routes and rejection of legacy group model metadata.
`git diff --check` passed. Artifact checks verified 400 successful summaries,
valid contributor states/routes/byte conservation, unchanged data counts,
ACK metadata, unchanged UB evidence and zero task start times.

No documentation under `.codex` was changed, as requested. Its TEN skill and
reference descriptions should later be synchronized with the new default
completion semantics, RTP WRITE support boundary, output metadata and the
observed 10ns limitation. The root historical report was not overwritten.
