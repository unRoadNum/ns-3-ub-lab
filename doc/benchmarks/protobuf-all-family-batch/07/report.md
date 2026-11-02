# Four-mode recording, bounded buffering and failure closure

Ticket07 verifies local1x1, MTP1x2, MPI2x1 and hybrid2x2 through the actual runner. Every mode
compares CSV, frozen1/1 and development3/3 using complete production Python export, exact CSV
bytes, both task/throughput reports and canonical files. No post-sort or deduplication is used.
Empty ranks, rank-local same basenames, shared schema and exact manifest ownership also pass.
This is correctness evidence; no parallel-mode performance claim is made.

The user accepted one narrow ordering exception on2026-11-02: legacy CSV/v1 execution-owner
chunks put main-thread lifecycle summaries before earlier buffered worker events. The retained
MTP example is1,2,28..111,3..27 versus v3 reception order1..111. All111 rows match in every field
by unique ownerSequence (diagnosis only). Legacy writers/archives stay unchanged. Exact four-mode
comparison uses chunk=1 for every encoding, while independent normally buffered v3 fixtures
strictly verify actual within-producer subsequences. No global order is asserted across producers
or ranks. The public chunk checker now accepts the writer's existing positive-size lower bound1;
default64KiB and zero rejection remain. No recorder/writer/encoder/protocol/MPI algorithm changed.

The existing deferred/budget fixture now retains its old16KiB case and adds a normal128KiB case:
four threads,32 streams, owner changes, real retained columns and scratch reservations, synchronous
pressure, FD cap4, a256KiB legal oversized label, caller storage reuse, Finalize and Release.
All16,385 rows export completely; original per-producer sequences are compared without sorting.
Normal budget is sampled per owner including reserve; reported accounting peaks are not RSS.
The normal case records30 pressure flushes,277 LRU closes and at most4 open files in the final run.
The former256KiB fixture sometimes did not need pressure and is retained as a failed assertion.
Separate Port fixtures verify serial FD reopen and concurrent one-producer-per-stream order through
1025-row column/tail boundaries; rank0/2 use the same basename and rank1 has no events.

All11 main I/O boundaries on both1/1 and3/3 pass: root/peer preparation, schema publish/read,
root/peer record, root/peer flush, root/peer close and manifest publish (22 launches). MTP and
hybrid root/peer worker writes pass in both codecs (six launches). Each must observe the requested
real operation/rank/thread, exit nonzero before its30s watchdog, leave no processes, publish no
manifest/automatic reports and preserve explicit failure. Different case/configuration and same-case
codec disagreement reject before deleting previous output. Existing runtime MPI diagnostics prove
Open MPI4.1.6 with SINGLE(level0) for MPI and SERIALIZED(level2) for hybrid on every rank.

Test instrumentation interposes actual Linux/libstdc++ file I/O. C fflush alone did not reach
ofstream.flush; an ostream-flush scope now tags its underlying write without production switches
or extra MPI calls. Default/128KiB worker cases could defer all target-worker blocks until main
teardown; their failed attempts remain. The final worker fault fixture uses16KiB/8KiB in both
codecs so the below-append-bound singleton drains synchronously on the requested worker. This
is a fault-boundary fixture, separate from the normal128KiB buffered-pressure acceptance.

The automatic-analysis probe first uses the normal public exporter to validate every rank/footer
and complete manifest, then records its invocation. Enabled analysis starts exactly once; disabled
analysis never starts. Analysis subprocess failure propagates while its already complete raw
archive stays readable. Any rank failure prevents overall success and partial report publication.
Finalize requires stopped producers; concurrent live-producer Finalize is not a supported API.

ON/OFF full builds pass after the chunk checker adaptation. Writer, recorder/batch, parallel
lifecycle, lifecycle and lifecycle-trace suites pass. The Python suite covers104 unique tests:
12 optional native-helper tests were skipped in the first invocation and then explicitly passed
with the existing typed helper;92 other tests passed in that invocation. All42 reference/parameter
checks pass. ON preflight includes the OFF-only skip; the same old rejection helper against the
real OFF runner separately proves unavailable-Protobuf rejection and preservation of previous
runlog/raw files. A new zero-chunk case rejects before deleting previous outputs.

All negative attempts remain visible: missing flush interposition, non-triggered normal pressure,
retained worker buffers, the legacy MTP order difference, and initial chunk1 global rejection.
The failed final-real-io-faults aggregate command is never relabeled PASS: its22 main and two
configuration checks passed, while its missed worker check is superseded by an independently
recorded six-case retry. Final accepted gates are listed in validation.json with their exact log
and ledger sources. Both independent review axes report no actionable defect after the approved
exception and minimum adaptation. Ordinary Protobuf remains1/1; project default remains CSV.

The evidence archive retains before/seam/current/failed/final cases and launch/fault ledgers,
commands, resource measurements, storage snapshots and source hashes. Source patches apply to
their recorded bases; unchanged tools54a23217 is explicitly paired with this main change.
Full265M-record new-format Python processing and formal matched CPU/space/default release remain
tickets08/09. Historical/control/unrelated case data are unchanged. No push/merge/new worktree or
delegated implementation occurred.
