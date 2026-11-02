# Four-mode recording and failure closure

Main baseb2171f25f, unchanged paired tools54a23217. Ticket07 extends the existing actual parallel
runner/fault fixtures and recorder budget/reopen/rank tests to all-family development3/3, keeping
the old1/1 call paths. No protocol, recorder/writer/encoder, rank coordination or teardown algorithm
is replaced. The only production adaptation aligns the runtime writer chunk lower bound with its
already supported positive-size API:1 instead of1024;64KiB default and zero rejection remain.

The user accepted a narrow legacy physical-order difference: independent CSV/1/1 owner chunks
can place main-thread lifecycle summaries before earlier worker events. V3 preserves reception
order by draining the previous owner first. All record fields/counts remain strict. Four-mode
cross-format exact CSV/report/canonical comparisons use commonchunk1 without sorting; independent
normal128KiB v3 tests verify full producer subsequences, owner movement, pressure and FD reopen.
The old writer and frozen archives are unchanged. ADR0034 and the observability card record this
boundary, including the legacy ordering limitation rather than promising global producer/rank order.

Real local/MTP/MPI/hybrid runs, zero-event ranks, shared schema/same-basename rank ownership,
all-rank-complete before exactly-one/disabled/failing analysis,28 actual I/O failure boundaries and
two configuration disagreement checks pass. Faults must hit the requested operation/rank/thread,
return nonzero before watchdog and leave no manifest/partial reports/orphans. Linux/libstdc++
test-only flush instrumentation reaches actual ostream.flush writes; no production fault flags
or new MPI calls were introduced. Actual OpenMPI4.1.6 reports level0 MPI and level2 hybrid.

Native/Python stress verifies32 streams/four threads,16385 complete rows, caller input reuse,
small and normal budgets including shared scratch, synchronous pressure, FD4, oversized singleton,
Finalize/Release and one-producer-per-stream1025-row reopen/concurrent order. Finalize still
requires stopped producers. Accounting snapshots are distinct from measured process RSS.

FullON/OFF builds, affected native suites,104 unique Python tests (including separately activated
12 optional native-helper cases),42 reference checks, preflight zero rejection and actual OFF
capability rejection pass. Earlier failed aggregates and fixture assumptions remain visible, with
separate selected retries and no rewriting of statuses. The original18-family coverage proof
continues from06. Full large-case offline processing and formal collection CPU/space release remain08/09.

[Results, limitations and exact evidence](../benchmarks/protobuf-all-family-batch/07/report.md),
[validation](../benchmarks/protobuf-all-family-batch/07/validation.json),
[reviews](../benchmarks/protobuf-all-family-batch/07/review.md) and provenance/inventory retain
source patches, commands, launch/fault ledgers, failures, environment and storage/RSS observations.
OrdinaryPB1/1 and CSV default remain. No push/merge/new worktree or delegated implementation.

Knowledge sources: original writer AppendOwned/FlushAll, recorder owner transfer, actual runner
runtime/Prepare/Finalize and communicator paths, public Python exporter/recovery, unchanged typed
replay helper, ADR0033/0034, controlled-experiment-method and trace-observability. No new UB
protocol interpretation or unavailable specification-PDF assumption.
