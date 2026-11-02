# Task/Packet blocks and unchanged statistics

Main base: `2cc3d1bf4d071cdb395e0d8497dafb4345767c64`; tools base:
`400de0048c2d0ce5ca94bc1a8082568246ccda43`. Ticket02 is implemented and closed.
The detailed reuse map and command ledger are under `.scratch/protobuf-all-family-batch/`.

Task/Packet now share the established deferred encoder/writer path. Task adds an event dictionary,
packed task IDs and two dense optional columns; Packet adds event/transport dictionaries and all18
optional uint32 fields. Native members, new column tags and original-message fallback use one map;
compile-time assertions anchor original tags to frozen schema1. Lazy Packet-only extra columns join
the same retained/scratch ledger. Existing time-overflow, raw selection, limits, owner transfer,
failure and closure mechanisms are reused. Caller labels/values are copied before Record returns.

The temporary runtime selector `UB_TRACE_BATCH_DEVELOPMENT` defaults false, requires Protobuf and
fails before prior runlog removal when misused with CSV. It drives the existing recorder option.
MPI configuration agreement includes the selector and actual selected schema hash; mode acceptance
remains ticket07. Presets/fallback keys are synchronized. Runtime catalog freshness now also watches
the query executable/module, because an in-place rebuild can leave build-directory mtime unchanged
and hide the new global. The real timestamp regression failed before the fix and passed afterward.

Development3/3 adds TaskBatch/PacketBatch without rewriting historical1/1 or2/2. All V3 dictionaries
are bounded by logical count. Whole-block validation precedes row exposure; old shape validators,
field adapters, recovery/selection, manifest checks and staged publication remain shared. Source
task/packet filters, metric formulas and report writers are unchanged. A typed statistics fast path
is intentionally deferred to08. Ordinary Protobuf remains1/1 and CSV remains project default.

Completed evidence before final review:

- Original TP/CTP/LDST CSV/v1 production cases passed before editing. The column accessor and Python
  time-loop prefactors passed old Port/Queue callers before Task/Packet connected.
- New reader red failed as expected on unsupported families; reader green covers raw/columns,
  1024+tail, open Unicode, every optional0/absent/max, time overflow, bad last-row shapes/indexes/
  presence/dense columns and quota suffix validation. A dictionary-cardinality red is retained.
-60 combined Python tests passed, including production-linked C++ native CSV/v1/v3/owner-changing
  fixtures for1/1024/1025 records. Every typed field and actual CSV byte matches expected data.
- Actual TP/CTP/LDST callbacks passed CSV/v1/v3 comparison, with explicit3/3 selection asserted.
  Raw CSVs, canonical output and both automatic reports match. Existing callbacks/MEM subscription,
  CTP lazy recording and final-event timing were not modified.
- Four batch tests and the existing recorder suite pass. Seven runner tests pass with one ON-only
  capability skip.42 parameter/reference tests pass, including cache freshness and false presets.
- Real8193-row Task/Packet prefixes passed five repetitions each of CSV/v1/v3. Initial Task v1/v3
  archives:276893/74350B; Packet:362444/113923B. These include schema/manifest and are descriptive
  replay evidence, not QueueBatch whole-simulation CPU acceptance.

Final ON/OFF builds, all final checks above and the fresh five-repetition replay passed. The runtime
catalog was refreshed through the executable:146 entries include the new selector with false default.
OFF CSV works; unsupported Protobuf and development-with-CSV fail before removing prior evidence.
Before/after production CSV, canonical output and both automatic reports remain byte identical.
Independent Standards/Spec reviewers both found the same catalog invalidation gap for profile-
suffixed libraries. The additional default/debug/optimized timestamp cases failed before the fix;
all42 checks passed after broadening the artifact match. Both focused re-reviews have no remaining
findings. One earlier isolated test invocation lacked PYTHONPATH; its import error is retained
separately from the actual red. [Evidence](../benchmarks/protobuf-all-family-batch/03/report.md)
records final replay timings, source hashes and retained failures.
The first launcher invocation built the new implementation, then misresolved test-runner as
utils_test-runner; direct canonical Ninja target succeeded. Formatting-only unrelated churn was
removed and both configurations rebuilt. Failed attempts remain visible.

No protocol builder, ACK/RTO, scheduler, CC or lifecycle accounting changed. Remaining14 families,
parallel finalization, full Python processing and whole-simulation release acceptance stay pending.
No default switch, push, merge, new worktree or delegated implementation occurred.

Knowledge sources: original typed record/proto/encoder/shape validators, existing Task/Packet
callback tests and statistics extractors, ADR0033/0034, trace observability, throughput evidence and
spec-to-toolchain references. No new UB protocol interpretation or unavailable PDF consultation.
