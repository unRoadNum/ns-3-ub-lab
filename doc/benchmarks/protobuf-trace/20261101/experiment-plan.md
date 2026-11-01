# Trace collection benchmark (formal)

## Claim and simulator boundary
PB reduces host collection time and raw bytes relative to original CSV with identical observations.
This is measured host execution cost, not network hardware performance or a change in simulated throughput.
Control: main c7f3253ed3f26232702ab40f7991d5879a3794d0, tools 0fec3aedb7fe778b8282a5a1257a262a80d3029d, independently archived and built.
Treatments: current CSV and PB. Same release compiler/profile, enabled MPI/MTP, topology, routes,
reference traffic (common byte multiplier 64), seed10, preset, buffer/FD defaults, no auto-analysis.
Full resolved catalog snapshots and input hashes are in each case and matrix.yaml. Only baseline
omits the newly introduced format global. Precomputed transport mappings are retained when present.

## Prediction and falsification
PB should reduce formatting/label costs and both primary metrics. Event/view/report/canonical mismatch
invalidates the comparison. For five formal repetitions, claim robust time improvement only if PB's
maximum full collection wall time is below baseline's minimum; otherwise overlapping ranges are
inconclusive (report medians, all values and paired ratios). Raw bytes must decrease in both main
balanced/detailed blocks. Analysis cost is reported independently and need not improve.

## Checkpoint policy
continue_full_matrix for performance mismatch; no automatic extra repeats. Stop and retain ledger
on semantic mismatch, failed/timeout command, raw pilot >256MiB, or available disk <20GiB.
One bounded baseline-balanced pilot each at x1,x8,x64, stopping after first run phase >=1s; later
pilot rows are marked skipped. The chosen common scale is sealed into a separate formal package.
If the cap/last pilot cannot provide stable timing, report inconclusive; never mix pilot/formal data.
Main balanced/detailed each have one warmup and five formal repetitions of all three treatments,
rotated order. Small minimal/balanced and MPI/hybrid support blocks have one run per treatment.
All operations are serial; no source/protocol/sampling changes to obtain gains.

## Artifact and measurement contract
Before execution, matrix/manifest/per-case specs/full attributes/input hashes and pending ledger exist.
Each process is timed externally from launch through exit, including output cleanup, simulation,
final callbacks, footer/schema/manifest and process shutdown. GNU time records CPU and peak RSS;
RSS for MPI is launcher/descendant maximum, not simultaneous aggregate rank memory. Existing runner
config/run/trace/total phase lines are retained; total-config-run-trace is a derived teardown gap.
No phase timer is relabeled as full collection time. Offline analysis and PB export are separately timed.
Raw bytes include all runlog trace/metadata files and the two legacy raw rerouting files in output;
ordinary console logs, canonical files and derived reports are excluded. Whole-case size is reported
separately. Fixed old CSV hashes/row counts, both reports and canonical hashes form the oracle;
PB's complete exported view must match. No row sort, field omission or timestamp normalization.

## Script contract and authority
`tests/protobuf_trace/benchmark.py prepare` only creates a new package and refuses existing roots.
`run` consumes its manifest, validates input hashes, refuses previously attempted rows, records
pending/running/success/failed/skipped states and never generates new cases or rebuilds sources.
The user authorized all ticket implementation and controlled benchmarks. Evidence11 baseline-src is
an explicitly permitted external build path; original cases are read-only. Analysis never overwrites
raw input. Raw archives and all failures remain available; retries require new named case rows.
