# Ticket 01: freeze evidence and establish the complete Python baseline

The complete QueueBatch production-Python baseline and bounded real-record replay
are verified. The [report](../benchmarks/protobuf-all-family-batch/01/report.md)
contains exact results, provenance, negative attempts and artifact boundaries.
New encoding, four-mode acceptance and collection CPU comparison belong to later tickets.

## Scope and reuse

Starting main/tools: `ca3bd5b44e5f6f0f2a2628bd7a6512d61495b576` /
`2e107ba4910c3ad3689ff87797982306f1c67e0a`. The current tools gitlink is unchanged.
Approved CONTEXT terminology and ADR0034 are included with this implementation.

The new baseline driver calls the frozen normal tools and reuses `benchmark.measured`,
`digest` and `save`. The replay extractor calls `open_trace` and the existing CSV
formatter; its C++ helper calls typed GetStream/Record/Finalize/PublishLocalManifest/
Release. Existing encoder validation, writer ordering and failure behavior are reused.
There is no new protocol parser/state machine or native offline decoder/exporter.

Measurement supervision adds an optional budget guard at the existing owned process
group seam. Existing callers keep their default behavior. New baseline runs use a
foreground inner timeout, check package/free-space budgets, terminate failed process
groups and retain failure state. The baseline's already-running old wrapper is
explicitly distinguished by a supplementary audit, without retroactive provenance claims.

## Validation and independent review

Executed serially under `/tmp/openusim-trace-split-20261101/resource.lock`:

- Frozen-tools `test_protobuf_trace`, `test_trace_recovery`, `test_historical_trace`,
  `test_queue_batch_experiment`: 49 passed.
- Complete normal Python parse, real full export, full-view legacy parse and final
  verifier: 736 streams / 265953028 records / 11736029548 CSV bytes, all hashes and
  both reports match. CPU/wall/RSS and source/input provenance retained.
- `test_measurement_resources.py`: 3 passed after correcting a test-only `/proc`
  teardown race; original failure retained. `test_benchmark_summary.py`: 2 passed.
- Final `run_typed_replay.py`: two real families, two formats, five repetitions each;
  exact CSV and typed comparison passed, helper warning-clean compilation passed.
- Frozen main/tools source patches apply-check against the starting source pair.
- `git diff --check`: passed.

Separate Standards and Spec reviews found harness defects in exact repetition counts,
budget/process-group termination and oracle/source binding. Those were fixed and
reviewed again. The final code pass found no remaining defects; stale documentation
status was updated before commit. No simulation build, OFF build, new-format acceptance
or collection-performance matrix is claimed by this ticket.

## Requirement evidence

R04/R21: exact control and full offline measurements established, with old single
collection timing excluded as a new denominator. R06: formal 1/1 and experimental
2/2 anchors and frozen tests preserved. R20: per-family historical anchors, full
views, initial interruption, failed assertion, challenge failures and measurement
boundaries remain visible. Every ticket-01 acceptance item has concrete evidence;
implementation/closeout commits are recorded in the local tracker.

## Knowledge Sources

The report's Knowledge Sources lists the frozen field/format contracts, QueueBatch
evidence and observation/experiment references. No protocol interpretation was added;
the unavailable `dev-knowledge/specification/` was not consulted.
