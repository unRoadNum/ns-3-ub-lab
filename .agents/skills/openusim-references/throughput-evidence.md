# Throughput Evidence

<reference-hint>
<use-when>Use this reference when discussing throughput results, line-rate questions, or how to interpret `throughput.csv` and `task_statistics.csv`.</use-when>
<focus>Metric meaning, evidence boundaries, and safe wording for line-rate claims.</focus>
<keywords>throughput.csv, task_statistics.csv, line rate, Rx, Tx, utilization</keywords>
</reference-hint>

## Contents

- [Hard Facts](#hard-facts)
- [Non-Implications](#non-implications)
- [Safe Wording](#safe-wording)
- [Unsafe Wording](#unsafe-wording)
- [Authority](#authority)
- [Parser version baseline](#parser-version-baseline)
- [Protobuf input boundary](#protobuf-input-boundary)

## Hard Facts

- `throughput.csv` is produced from canonical `PortTrace_node_*_port_*.csv` files.
  The parser also accepts legacy `.tr` files so old runlogs remain replayable.
- `throughput.csv` records per-port-direction throughput with `type = Rx` or `type = Tx`.
- `task_statistics.csv` records per-task throughput using `traffic.csv` data size plus task start and end times.
- The current stage skills do not automatically normalize measured throughput against configured line rate.
- `python3 scratch/ns-3-ub-tools/ub_tools.py trace parse CASE --output-dir DIR` calls the existing
  task and port parsers directly and writes `task_statistics.csv` plus `throughput.csv` to the
  explicit output directory. It does not start ns-3; existing outputs require `--overwrite`.
- Lifecycle evidence (identity, ordering, terminal records) lives in the lifecycle artifacts with
  their C++-emitted schema metadata. It does not calculate throughput and must not be used as a
  throughput oracle.

## Non-Implications

- Do not treat `throughput.csv` as an end-to-end task metric; it is per-port-direction evidence.
- Do not treat `taskThroughput(Gbps)` as the same thing as per-port `Rx/Tx throughput(Gbps)`.
- Do not claim “close to line rate” unless the metric source and comparison target are both stated.
- Do not assume the current skill layer has already converted measured throughput into a line-rate ratio.

## Safe Wording

- `throughput.csv` tells us per-port Rx/Tx throughput; we still need to compare it against the configured port rate if the goal is line rate.
- `task_statistics.csv` is better for per-task completion and task-level throughput, while `throughput.csv` is better for port-level utilization evidence.
- Before saying whether the topology approaches line rate, pick which metric you mean: per-port Rx/Tx or per-task throughput.

## Unsafe Wording

- `throughput.csv` directly proves end-to-end line-rate efficiency for the whole workload.
- `task_statistics.csv` and `throughput.csv` are interchangeable throughput views.
- the current skill layer already knows the measured line-rate ratio.

## Authority

- `code/doc fact`: `scratch/ns-3-ub-tools/trace_analysis/cal_throughput.py` writes per-port `Rx/Tx throughput(Gbps)`
- `code/doc fact`: `scratch/ns-3-ub-tools/trace_analysis/task_statistics.py` writes per-task `taskThroughput(Gbps)`

## Parser version baseline

The tools gitlink `0fec3ae` includes the existing canonical CSV/CSV.gz trace parsers and
legacy traffic node-column compatibility. Task and port parsers prefer CSV over legacy `.tr`
for the same trace stream, avoiding double counting. Older tools at `2900917` only scanned
`.tr` and could report zero tasks/directions for valid canonical CSV runlogs.

The shared legacy discovery/CSV reading boundary is `trace_analysis/legacy_reader.py`.
Metric formulas and report rendering remain in the task/port statistics modules. This extraction
adds no optional Python dependency and does not change source-selection priority or metric meaning.

## Protobuf input boundary

Historical 2/2 QueueBatch and development 3/3 all18 families (Task through rerouting occupancy) expand through the same public rows and
existing metric adapters. A 3/3 block is fully validated before its first row is visible, including
filtered/quota reads. Recovery stops before a bad block, at most 1024 rows per block; unwritten
buffers are outside that bound. See `doc/protobuf-batch-development.md`. The ordinary writer remains
1/1 until final acceptance; bounded replay CPU is not whole-simulation CPU evidence.
Task/Packet dictionaries/presence preserve the old task and packet event extraction rules. Actual
TP/CTP/LDST callback tests compare native CSV,1/1 and development3/3 raw views, canonical output and
both automatic reports. The statistics formulas and event selection remain unchanged in ticket03;
normal parse still decodes and validates all selected streams.

The host-cost comparison in `doc/benchmarks/protobuf-trace/` is not a simulated network-throughput
claim: it keeps views/reports/canonical equal while measuring collection and offline costs
separately. PB collection improves on the two primary workloads, but direct analysis is slower.
See `doc/protobuf-trace-guide.md` for commands and `doc/protobuf-trace-acceptance.md` for coverage.

The tools `testdata/protobuf/schema-1-container-1/` fixes real C++ archives and paired
CSV-derived report expectations. Its tests read immutable input without regenerating it;
the parent README records tested runtimes and unsupported dependency APIs.

The shared API reads frozen v1 Task/Packet/Port Protobuf streams. `trace parse --format
protobuf` directly computes the same task join and port Rx/Tx formulas, after validating the
complete manifest and all streams; it does not stage raw CSV. `trace export` restores the CSV
view for inspection. Auto rejects mixed raw formats; explicit selection never fills missing
observations from the other format. Report preparation failure preserves existing reports;
handled publication failure rolls back, and an unfinished marker blocks subsequent analysis.
A complete footer or manifest proves archive completion, not line rate or task completion.

The Python statistics path consumes validated field batches. Task/Packet reuse their original
CSV metric coercion on the three actual inputs; port accumulation reuses the original endpoint
accounting with the same float conversion and Rx-first/Tx-last subtraction. Other families still
fully decode/validate and check footer/manifest counts. `iter_field_batches()` on a Protobuf reader
shares the row cursor and whole-frame validators; exhausting it validates the footer, while an
early stop stays unchecked. Export uses the same fields and original special-value formatter.
These host-side changes do not change report units, simulated throughput or completeness rules.

MPI manifests include every rank, including zero-event ranks, and each rank's exact file set.
The reader validates `rank_N/` ownership before combining Task/Packet/Port observations through
the existing metric functions. Rank directories do not add samples or change throughput units.
Automatic analysis runs once on rank 0 after all streams close and the manifest publishes;
analysis failure makes the job fail but does not invalidate that completed raw archive.
Local/MTP remains flat, and export preserves MPI rank directories and lifecycle rank suffixes.
Rank/path traversal is deterministic but is not global event-time ordering.

AllPacket, Queue and TPGPhase streams are also decoded and validated when present in the
archive. Their records do not enter the task/port metric formulas. AllPacket's five aligned
path arrays preserve ns hop observations separately from the ps event timestamp; Queue
occupancy and TPG membership are diagnostic evidence, not additional throughput samples.

Flow-control, congestion-control and TP debug streams are also validated without entering task
or throughput aggregation. DCQCN alpha/mark probability use the same six-decimal public values
as legacy CSV; CBFC signed credit bytes and CAQM encodings preserve their observation units.

Lifecycle streams retain nanosecond timestamps, numeric enum values and ownerSequence. They
are validated as diagnostic input but never contribute to task/port throughput aggregates.

Rerouting state/LastAck and occupancy event streams are diagnostic observations, validated but
excluded from metric formulas. The independent occupancy summary remains a CSV report; exporting
raw PB restores the exact CSV evidence used by existing recovery checkers.


Filtered `trace export` and explicit `trace recover` accept CASE or repeated `--file`, optional
`--schema`, integer `--start-ps` / `--end-ps` (half-open), and positive command-wide `--max-records`.
Lifecycle ns is converted only for selection. Quotas never skip remaining selected-input validation.
Recovery preserves only the valid prefix; actual partial files use `.partial.csv`, complete filtered
files use `.csv`. Header/schema/version/I/O errors fail the whole command. Expected partial recovery
exits 0 and reports partial; all outputs and `export-info.json` publish together after close.
Metadata distinguishes whole_case, selected_files and discovered_files; only ordinary manifest-backed
whole-case validation can claim input_set_complete=true. Recovered or filtered evidence must not be
presented as unfiltered throughput or task-completion evidence. Public `open_recovery_trace` and
`recover_trace` are available alongside `open_trace` / `export_trace`; see the trace format document.
