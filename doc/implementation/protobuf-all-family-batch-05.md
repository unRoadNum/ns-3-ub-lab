# Flow-control, congestion and TP debug scalar batches

Main base5a8d92f2b, tools base88fb077. Ticket05 connects nine families7–15 through the
existing deferred recorder/writer and normal Python reader/export/recovery paths. Fifteen
development families are supported; Lifecycle and both rerouting families remain ticket06.
Ordinary Protobuf1/1 and the project CSV default are unchanged.

Tagged scalar columns retain original frozen field numbers and types. Integer/bool columns are
packed, signed credits use zigzag, strings use bounded per-field dictionaries, and double columns
store exact IEEE64 bits. CBFC masks preserve optional zero/absence and empty reason text. A private
native field map with original-tag assertions drives size estimation, append and selected raw
reconstruction. No per-record candidate serialization, native archive decoder or protocol algorithm
was added. Python descriptor metadata and the old shape validators remain authoritative. Complete
columns, masks, dictionaries, ranges and time arithmetic are checked before exposing any block row.

The existing dictionary and normalization seams were minimally extracted and characterized before
new callers. Scalar nested-column scratch and the lazy third CBFC dictionary join the same owner
budget. Native tests observe reservation/pressure within1MiB, exact zero current payload/reserve
immediately after large records, and Finalize release. Strings remain owned; owner migration,
locks, FD pressure and failure latching reuse the earlier path.

Actual existing algorithm callbacks produce all nine nonempty families in CSV/v1/v3, including
category gates, CAQM suppression, actual credit-cell values and independent TP-debug master gate.
Default before/after CSV bytes match. Repeating the old callback body1025 times produces10 streams,
each with64 actual column blocks and1025–12300 rows. All typed fields and complete exported CSV
bytes match. TP/CTP/LDST cases retain canonical output and both automatic reports across formats.

Boundary fixtures cover1/1024/1025, raw/tail/columns, signed extremes, optional0/absence, open quoted
UTF8 labels, long singleton strings, time overflow and owner movement. Native double tests retain
negative zero, subnormals, extrema, infinities, signed NaN payloads and rounding-boundary neighbors.
Wrong storage, lengths, masks, dictionaries, ranges and truncated tails reject complete bad blocks;
public recovery stops before them. Public six-decimal double presentation remains unchanged.

Final ON/OFF targets, five batch tests, recorder/writer suites,76 Python tests,42 reference/parameter
checks, actual callbacks/runners, two replay-oracle regressions and OFF recorder/batch suites pass.
The generated descriptor matches tools exactly and OFF has no libprotobuf dependency. Nine real
1025-row prefixes each complete five repetitions in CSV/v1/v3, with exact CSV bytes, binary
presence and original double bits. The replay checker now respects legacy CSV empty-text collapse
and matching NaN presentation, while retaining strict binary presence and raw-bit checks.

[Measured results and retained failures](../benchmarks/protobuf-all-family-batch/05/report.md) and
[independent reviews](../benchmarks/protobuf-all-family-batch/05/review.md) include complete sources,
patches, logs and first-run archives. All nine archive totals decrease versus v1. TP-debug final
bounded replay CPU rises; initial Mark/CAQM negative samples also remain visible. Submillisecond
replay is descriptive and does not satisfy the final matched QueueBatch simulation performance gate.

Knowledge sources: original typed records/proto/CSV encoders, algorithm callbacks and fixtures,
original validators, ADR0033/0034 and updated observability/throughput/toolchain references. No new
UB protocol interpretation was introduced. Three families, four-mode acceptance, full new Python
processing and formal CPU/space release remain later work. No push/merge/new worktree/delegated
implementation occurred.
