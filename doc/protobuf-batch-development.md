# Batched trace development contract

Tickets02–06 implement all18 families through the C++ `UbTraceConfig::batchedProtobuf`
option or temporary `UB_TRACE_BATCH_DEVELOPMENT=true`
runtime selector. The selector defaults to false and is rejected with CSV before old output
can be removed. Unknown development families fail explicitly. The MPI configuration fingerprint
includes the selector and actual selected schema hash. This temporary selector must be handled
explicitly at final release; ordinary users will not need it after acceptance.
Ordinary Protobuf recording still writes 1/1; CSV remains the project default.
This is an intermediate implementation; four-mode, full-processing and performance release gates remain.

The coordinated development container/schema pair is 3/3. Its authoritative schema is
`src/unified-bus/proto/ub-trace-batch.proto`, importing the unchanged v1 schema and the
frozen QueueBatch experiment definition. Generated descriptor bytes are embedded by CMake
and copied as `runlog/protobuf/schema.pb`. The tools retain matching
`trace_analysis/schemas/schema-3-development.pb`; this development contract stays unsealed
until all release gates pass and the final freeze occurs. Never replace the historical 1/1
or 2/2 descriptor/fixtures. Both historical pairs remain readable; older readers reject 3/3.

The existing fixed header, `TraceFileHeader`, basename/owner/rank layout, zero marker and
24-byte footer remain. Each nonzero frame has a canonical varint32 of payload length plus
one, then a representation byte, a canonical logical-count varint and one Protobuf body:

| Representation | Logical count | Body |
| --- | --- | --- |
| 0 | 1 | Original family record |
| 1 | 1–1024 | Family column block with the same inner count |

The original body limit of 2^31−1 bytes is preserved; the envelope adds at most three bytes.
Footer and manifest counts are logical rows. `payload_bytes` includes representation,
count and body, excluding the outer length. Total archive measurements include all framing,
schema and manifest bytes. Except for the restored independent Queue encoder, small/high-entropy
blocks can select raw singletons after comparing
complete framing sizes. No per-row double serialization is used: packed columns and original
wire-size estimates accumulate, and an original message is serialized only for selected raw rows.
Internal column-body parsing for raw selection is collection code; it never decodes archives.

Port batches use packed event/size columns, signed ps deltas and the actual constant port.
Queue restores the experiment's dedicated encoder, dictionaries, deltas, actual port and all six
optional columns. Its independent per-stream buffer emits column blocks directly, without raw
singleton selection or per-record deferred-writer admission. The old 1,024-row/64 KiB estimated
input thresholds, port-change and signed-delta-overflow boundaries remain. The estimate includes
repeated input labels; it is not a resident-memory cap. A legal oversized row is emitted immediately.
The encoder retains reusable Protobuf capacity after a flush; total independent state scales with
active streams and label sizes, and is freed on Release. All four execution modes are supported.
Task uses an event dictionary, packed task IDs, ps deltas and two dense optional columns.
Packet uses event/transport dictionaries, ps deltas and18 dense uint32 optionals in frozen
PacketRecord field order. Per-row masks preserve every optional zero/absence. Packet's extra
numeric columns allocate lazily and join the same ledger. Each V3 dictionary has at most the
block's logical count entries; historical2/2 expansion remains unchanged.
AllPacket uses type/ack dictionaries, all scalar/TP optionals and per-row hop lengths with
flattened node/presence/dense endpoint columns. Hop times stay signed ns; zero, missing endpoints,
empty paths, arbitrary order and optional empty ack strings are retained. TPG uses scalar columns,
a strategy dictionary and flattened member ports split by the original member counts. Original
member order, duplicates and initial-index/port relationship are preserved. Empty legal strategies
and optional ack strings have real zero-length dictionary entries. All arrays/lengths, dense masks
and old domain shapes are validated before any row is visible. AllPacket types retain the old
closed domain; other originally open labels remain open UTF-8 strings. Absent and zero remain distinct. A changed port, overflowing
signed subtraction, 1024 rows or a 64 KiB original-body target ends a block. A legal oversized
singleton bypasses the target and is emitted immediately. Shared-budget encoders retain no
oversized batch allocation; independent Queue state follows the capacity rule above.
Header owners never substitute for actual values.

Scalar families7–18 use `ScalarBatch` with original frozen field-number keys. Every non-time field
has exactly one `ScalarColumn`; missing, duplicate, extra or incompatible storage is rejected.
Unsigned/bool values are packed integers, signed credit values are zigzag, and doubles are packed
fixed64 IEEE bits (including negative zero, subnormals, infinities and NaN payloads). Per-field
string dictionaries retain empty legal action/reason values. CBFC presence bits use original
optional field numbers; zero and absence remain distinct, and actual `credit_cell_bytes` is stored.
The original descriptor supplies Python type/width metadata and the original shape validator
remains authoritative. C++ tag assertions tie one native field map to original schema1. Original
public double rounding stays six decimals; raw-bit tests are separate from that presentation.
Nested column framing has512B wire-bound slack. Scalar flush reservation covers uint64 parser-array
expansion even for one-byte values; the third CBFC dictionary is lazy and fully charged. These
changes reuse the same owner/failure/order paths as the first six families. Test/replay-only Python
raw-value probes validate the whole archive first and never participate in production analysis.
Lifecycle uses explicit first_time_ns/delta_ns columns and rejects ps column data; other scalar
families reject nonzero ns columns. Its original ownerNode/ownerSequence and enum validation stay
active. Signed before/delta/after retain INT64_MIN and full range. Rerouting uses the original
sentinel-to-presence mapping, preserving explicit0, ownership and LastAck values. Occupancy retains
all four stages/labels and counters. A private owned reconstruction row projects back into the
existing native serializer; production append continues to borrow only synchronously. Up to26
column slots and four independently owned label dictionaries join the same budget. Original
lifecycle and occupancy summaries, sampling and ledger code remain outside raw encoding.

Legacy native rerouting CSV does not escape delimiter-bearing labels. Its behavior is unchanged;
ordinary representable labels compare directly against native CSV, while comma/newline labels use
the existing v1 Python export as the exact CSV reference, with strict original binary fields.

Legacy CSV/v1 buffers chunks by execution owner. When a stream moves from a worker to the main
thread at teardown, flushing those chunks can put the main-thread summary ahead of earlier
worker events. V3 drains the previous owner before transfer and preserves reception order. This
specific physical-order difference was accepted on 2026-11-02; CSV/v1 behavior and frozen archives
are unchanged. Four-mode exact cross-format comparisons use `UB_TRACE_CHUNK_BYTES=1` in every
format, without sorting. Separate normal-budget v3 tests require every producer's actual ordered
subsequence, complete counts, owner transfer, pressure and FD reopen. No global ordering between
independent producers or ranks is promised.



For shared-budget encoders, the writer's execution-owner ledger includes retained chunk capacity plus terminator, the batch
state object, allocated column/string capacity, dictionary entries and buckets, and key-pointer
vector capacity. Dictionary nodes use a conservative eight-pointer overhead in addition to their
value and string allocation. Serialization/selection scratch and chunk-copy overlap contribute
conservative operation peaks; these are accounting bounds, not allocator or process RSS.
An owner also reserves the largest pending flush's additional scratch before callbacks run.
This reserve is shared because callbacks execute serially under the owner mutex; it is not
multiplied by stream count. `currentBufferedBytes`/owner watermarks include this reservation,
and `reservedTemporaryBytes` exposes its portion. `FlushBound` and `AppendBound` cover allocation
before the operation; an encoder exceeding its declared bound fails explicitly. Sparse zero-node
AllPacket paths reserve a larger conservative reconstruction bound, including native hop objects,
when raw fallback is selected. Incoming variable arrays are covered in append admission. Column output
reserves from packed columns and unique dictionary bytes, never from repeated uncompressed text.
The reservation is conservative and refreshed after pressure/owner drains; RSS is still measured
separately. A single operation whose bounded storage exceeds the configured owner budget drains
synchronously and is not retained after append, preserving legal oversized inputs.
Empty per-stream/registration metadata is proportional to stream count. Heap batch state is lazy
and destroyed at every flush, so an empty flushed stream has zero retained payload charge.

Queue encoding state, dictionaries, retained capacity and encoding scratch are outside this ledger.
Only its completed encoded writer chunks participate in owner pressure. Writer storage snapshots
therefore do not represent total Queue memory or process RSS. Measure peak RSS separately and do
not describe writer watermarks as a cap on total trace memory. This accepted rollback does not
change other families' shared-budget accounting or the original writer chunk budget.

Append handles pressure synchronously through the existing owner high/low watermarks. It drains
older same-file chunks before a pending block and commits returned older frames before flushing
a newly begun block. A shared-budget stream changing execution owner drains and unregisters its
old owner first. Queue instead flushes its pending block to the previous execution owner and drains
that sink's encoded chunks before recording under the new owner. Final Queue tails use their actual
last owner. The existing per-stream mutex serializes both operations; rank-local stream isolation
is unchanged. No single-rank or owner-zero restriction is imposed.
Lock order is stream → owner → registry/file. Owner callbacks only mutate their own encoders and
never acquire stream locks. Caller records are borrowed synchronously, and no caller-owned string
or array references survive `Record`. Finalize requires stopped producers, drains blocks/chunks,
then writes footers, closes files and permits manifest publication. Release discards unfinished
state without publishing success. I/O and encoding failure latching reuse the existing writer.

The Python public reader/export/recovery APIs are unchanged. They validate the complete envelope,
column lengths, enum values, dictionaries, optional counts, shapes and time arithmetic before
exposing the first row of a block. Recovery stops at the start of the first bad block; quota/time
filters still validate the entire selected input. Early close stays unchecked. Export retains
staged publication and the existing manifest/footer checks. No checksum or durability guarantee
is added. Exact v1/CSV bytes remain stable; 3/3 binary block boundaries can vary with pressure.

Validation and measured limits are recorded per ticket under
`doc/implementation/protobuf-all-family-batch-02.md`, `protobuf-all-family-batch-03.md`, `protobuf-all-family-batch-04.md`, `protobuf-all-family-batch-05.md`, `protobuf-all-family-batch-06.md`, `protobuf-all-family-batch-07.md` and
`doc/benchmarks/protobuf-all-family-batch/`. Four-mode correctness and failure evidence are in
ticket07. Full Python processing and the final collection CPU/space comparison remain pending.
