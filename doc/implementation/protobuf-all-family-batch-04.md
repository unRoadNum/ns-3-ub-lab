# Ordered AllPacket paths and TPG arrays

Main base85bd0adbd (ticket03 closeout), tools base6b01ab4. Ticket04 connects AllPacket and TPGPhase
to the existing deferred encoder/writer and normal Python reader/export/recovery path. Development
3/3 now supports six families; ordinary PB1/1 and CSV default remain unchanged.

AllPacket retains UID/scalars, TP optionals and type/ack dictionaries. Per-row lengths split ordered
flattened nodes and endpoint presence/dense port/ns-time columns. TPG retains scalar columns,
strategy dictionary and member arrays split by original counts. Empty ack/strategy strings have
real dictionary entries. Shared count/time/presence helpers and old shape validators check the
whole block before any row becomes visible. Raw selection uses original size estimates and old
typed encoders; no per-row double serialization or native archive reader was introduced.

Variable arrays enter append admission. Sparse zero-node paths reserve conservative native-hop
reconstruction scratch in the same execution-owner budget. Tests observe reservation, pressure,
normal peaks within1MiB and exact zero payload/reservation immediately after oversized records.
Owner movement, time boundaries, FD, release and failure paths remain shared. No caller vectors or
strings survive by reference. No callback, protocol parser, scheduler or algorithm was changed.

Old runner path cases were saved before edits. Actual TP/LDST cases pass CSV/v1/v3 equality of all
CSV bytes, canonical output and both automatic reports. Before/after CSV and canonical also match.
Existing private callback implementations are exercised through a narrow test friendship, following
the repository's existing fixture pattern:1025 rows each for PKT/ACK/CONTROL/TPG, all typed values
and actual CSV bytes match. Subscription gates remain in their old runtime locations; no fake
link-layer packet oracle is used. Disabled TPG callback materialization is checked separately.

Native boundary fixtures cover1/1024/1025, raw/columns, empty/single/multiple hops, missing endpoints,
0/max/absent, signed ns/ps extremes, Unicode quoting,40k-hop/member arrays, long strings, near-target
sparse paths and owner changes. Bad lengths, leftover elements, indexes, masks, domains and last-row
errors reject the whole block; recovery and quota validation use the public APIs.

Final complete ON/OFF builds, five batch tests, recorder/writer suites,66 Python tests,42 reference/
parameter checks and OFF recorder/batch suites pass. OFF dependencies contain no Protobuf library;
generated CMake/tools descriptor bytes match. Four real callback streams each pass five repetitions
of CSV/v1/v3 replay, strict typed equality and complete actual CSV equality. PKT/ACK bounded replay
CPU rises slightly versus v1; CONTROL/TPG falls. All archive byte totals fall. These descriptive
results do not claim formal whole-simulation improvement against QueueBatch.

[Evidence and measured results](../benchmarks/protobuf-all-family-batch/04/report.md) and
[independent reviews](../benchmarks/protobuf-all-family-batch/04/review.md) retain provenance and all
failed attempts. Review strengthened oversized-release assertions; a test-only CSV module shadow
was fixed and rechecked. Other retained errors were initial fixture path resolution, missing new
reader classes, private callback access, insufficient pressure stimulus, stdlib CSV field cap and
an overbroad ldd postcheck. Runtime contracts and release thresholds were not changed to pass.

Knowledge sources: old typed/proto/CSV encoders and validation, existing path/algorithm fixtures,
actual callback and CaptureTracePath code, ADR0033/0034 and updated observability/throughput/toolchain
references. No new protocol interpretation or consultation of unavailable specification PDFs.
Remaining12 families, four-mode acceptance, full new Python processing and formal release remain
later tickets. No push, merge, new worktree or delegated implementation occurred.
