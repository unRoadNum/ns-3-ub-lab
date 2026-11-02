# Port/Queue batches and shared resource accounting

Ticket 02 follows implementation `ac7bf277e` and closeout `11431c03f`. Main pre-refactor
commit: `11431c03f`; tools start: `2e107ba4910c3ad3689ff87797982306f1c67e0a`.
The detailed Batch Reuse Maps and retained failed attempts are in
`.scratch/protobuf-all-family-batch/task-brief-02.md`.

The writer's original append body was extracted before connecting a deferred caller. Its
existing writer and recorder suites passed before and after that extraction. The new encoder
uses that same pressure/file/failure path, with owner-locked opaque state, lazy packed columns,
Queue dictionaries, complete framing-size selection and raw singleton fallback. Stream owner
changes drain/unregister the old execution owner. No protocol or callback gates/timing changed.

`doc/protobuf-batch-development.md` fixes the explicit 3/3 development envelope, logical counters,
original body limit, allocation accounting, ownership/lock order and block recovery. Ordinary
Protobuf remains 1/1 and CSV remains default. Missing development families fail explicitly.
The copied Queue experiment definition and 2/2 reader retain the historical contract; the v1
proto, descriptor and frozen archives were not regenerated. Python adapts raw rows through the
characterized old field/shape validator and columns through whole-block validation.

All ticket checks passed. Paired tools commit: `400de0048c2d0ce5ca94bc1a8082568246ccda43`.
Implementation is ready for the separate local closeout commit.

- The 49 historical/current/QueueBatch Python tests passed after extracting the old field adapter,
  before connecting the new caller. New-reader red failed on unsupported schema3 as expected.
- The combined first green passed 54 tests, including C++ recorder → public reader → actual CSV
  export for 1/1024/1025 records and owner/pressure variants. Seven expanded boundary tests passed,
  adding a legal oversized UTF-8 label, quota/filter suffix validation, early close, truncation,
  staging, bad last-row rejection, presence/zero, time extremes and header/value independence.
- Writer and recorder integration suites passed. The deferred suite passed all four tests:
  combined pressure/ordered closure, 4 threads over 32 streams with owner migration/LRU and a
  256 KiB singleton, real deferred `/dev/full` failure latching/discard, and repeated long-label
  scratch reservation under a 64 KiB owner budget. Pressure process peak RSS: 39356 KiB.
- Five repetitions per real Port/Queue prefix (65536 rows each) matched every typed value and
  actual exported CSV byte. Port raw archive: 333243 bytes, median collection replay CPU
  0.003954 s; Queue: 584585 bytes, 0.006890 s. These are the final post-fix replay results.
- Five repetitions per small/high-entropy Port/Queue case selected explicit raw singleton frames,
  matched typed/CSV output and retained negative results. Including schema/manifest, single Port
  grew 8608→9729 bytes and high-entropy Port 15116→16749; single Queue 8736→9857 and high-entropy
  Queue 47251→48884. High-entropy median CPU grew 0.000096→0.000160 s (Port) and
  0.000130→0.000234 s (Queue). These are supplementary bounded cases, not simulation acceptance.
- Final validation passed the full ON build, isolated OFF build/link/capability rejection, actual
  OFF CSV smoke, all three OFF trace suites, 56 Python tests, 20 skill-doc checks and six runner
  tests (one ON-only capability skip, separately exercised on OFF). Frozen control reader rejects
  3/3. Final exact-set replays include five repetitions of CSV/v1/v3 for both real prefixes and
  five v1/v3 repetitions for each negative case. The final ledger records exact commands/results.

`doc/benchmarks/protobuf-all-family-batch/02/` keeps the measurements and compact source/evidence
snapshots. Every build/test/replay tree holds the shared exclusive resource lock. The reference
checkout and old outputs remain read-only; unrelated untracked three-way data is not staged.

Retained failures: invalid direct Ninja target (corrected to launcher resolution); missing ns-3
test macro (equivalent existing LT macro used); four active writers with a cap of two FD (the
existing explicit no-closable-sink error, successful LRU test uses cap four); writer admission
initially charged caller capacity instead of retained chunk capacity (corrected and old regression
passed). No failing oracle was used to change UB semantics or lower a release gate.

Independent Standards and Spec reviews each found one P2, both fixed and independently rechecked.
Edge replay now requires the exact five directories and log repetition IDs. The temporary-allocation
issue has a real red peak of 143438 bytes against 65536; packed-size output plus shared maximum
pending flush scratch reservation corrected it. The stricter declared-bound check exposed a fake
test adapter's missing SSO capacity; its bound was corrected. An expanded failure fixture initially
reused v1's output path, then dereferenced its empty state after initialization rejection. GDB located
that test defect; variants now have unique destinations and stop after a recorded init failure.
Both follow-up reviews reported no further concrete findings. All failed logs remain in evidence.

Subsequent family tickets, four-mode finalization, full Python processing and repeated
64-host acceptance are outside this ticket; no default or performance release claim is made.

Knowledge sources: ADR0033/0034, frozen control QueueBatch proto/reader and ticket01 anchors,
`trace-observability.md`, `spec-to-toolchain.md`, `throughput-evidence.md`. No new UB protocol
interpretation was needed; unavailable specification PDFs were not claimed as consulted.
