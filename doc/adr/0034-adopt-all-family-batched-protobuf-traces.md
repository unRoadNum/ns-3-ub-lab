# Adopt all-family batched Protobuf traces

Status: Accepted. The user confirmed the consolidated scope, validation boundaries, and nine-ticket
breakdown and authorized the specification and repository-local tickets. Implementation is in
progress; encoding and collection-performance acceptance are not complete. This decision does
not claim measured success.

The QueueTrace-only batch experiment reduced total raw output, but left the other trace
families on per-record encoding. Extend lossless encoding optimization to all 18 structured
raw trace families, using batching and suitable field transformations. Coverage is mandatory
for every family; measured size reduction is assessed for the complete archive, with each
family's results reported separately. Small blocks may select an untransformed representation
when it is smaller. Preserve every logical record, field value and presence, time precision,
and existing ordering semantics.

After acceptance, the new encoding becomes the default for `UB_TRACE_FORMAT="protobuf"`,
rather than remaining behind a separate experiment flag. CSV remains the project default.
Publish the changed schema/container contract explicitly and retain historical reader
compatibility. The new format supersedes ADR0033's first-version restrictions on per-record
framing and immediate per-record serialization; it does not rewrite historical contracts or
change the caller's right to release or reuse submitted data after recording returns.

The acceptance direction requires both total raw archive size and collection CPU time to
decrease relative to the QueueBatch experiment under matched conditions and repeated timing.
There is no minimum percentage space-reduction requirement; a measured decrease is sufficient.
Collection CPU improvement must be reproducible rather than inferred from one faster run.
Include production reading, analysis, and export in the work, keeping their implementation in
Python with the existing Protobuf runtime and no new custom C++ acceleration kernel. Complete,
lossless processing is mandatory. Measure a complete offline baseline before fixing speedup
targets; 300 seconds per full analysis/export is a challenge target, not a release gate.

Cover all existing execution modes: local single-thread, MTP, MPI, and MPI+MTP. Validate
correctness, successful finalization, and reader compatibility in every mode. Use the original
64-host single-thread workload as the primary space/collection-CPU acceptance comparison;
do not extrapolate its performance results to the parallel modes.

Accept block-level recovery, with at most 1,024 logical records per block. Validate a whole
block before exposing its rows; recovery stops before the first incomplete or structurally
invalid block in each stream. This changes recovery granularity, not successful-run record
content. Unwritten in-memory buffers are outside the single-block bound; no new checksum,
fsync, or crash-durability guarantee is implied.

Include retained batch state, dictionaries, columns, and existing writer buffers in a bounded
resource budget, with synchronous pressure handling, except for the accepted independent Queue
rollback described below. Measure process RSS separately. The single-block row limit is not a
process-memory limit. Shared-budget encoders drain legal oversized records without retaining
oversized allocation; Queue's independent reusable capacity follows its documented exception.

The trade-off is broader implementation and validation work in exchange for making the
optimization available to every Protobuf user. All-family coverage does not imply that every
small file shrinks, that every workload gets faster, or that the experiment has established
support for additional execution modes. The confirmed engineering specification, format/resource
contract, validation plan, and nine sequential tickets are recorded in the repository-local
tracker under `.scratch/protobuf-all-family-batch/`.

Reference: `codex/protobuf-queue-batch-experiment` at `87d6a74589365d207f16601d8e2dbb0227f7a3b5`,
`doc/benchmarks/protobuf-queue-batch-experiment/20261101/report.md`.

On 2026-11-02 the user accepted a narrow legacy ordering exception: CSV/v1 execution-owner
chunks may put main-thread teardown summaries before earlier buffered worker events in the same
stream. V3 retains reception order by draining the previous owner first. Legacy writers and
frozen archives stay unchanged. Exact four-mode cross-format comparisons use a common immediate
writer chunk size of1; normal-budget v3 order, pressure and complete counts are independently
verified without sorting. The runtime chunk lower bound is aligned with the writer's existing
positive-size contract (1 rather than1024); its64KiB default and zero rejection are unchanged.
This adds no ordering guarantee between independent producers or ranks.

## Queue rollback integration (2026-11-03)

The user accepted restoring the original Queue encoder and independent per-stream buffering,
while preserving sequential, MPI, MTP and hybrid support without new rank/owner restrictions or
configuration requirements. Queue encoding state is outside the shared owner budget; completed
encoded chunks still use the existing writer budget. Writer snapshots exclude independent Queue
state, so peak process RSS is reported separately. Preserve order by draining the old Queue batch
and writer sink chunks before owner transfer, and drain final tails before footers.

The change stays within the explicit 3/3 development path. CSV/1/1, other families and public
reader/export contracts are unchanged. The agreed integration gate covers all four modes,
logical equality and failure closure, plus one descriptive matched A/B pair on the original
64-host case. This does not close ticket09, freeze the schema or authorize default release.
Implementation and validation: [Queue rollback](../implementation/queue-trace-rollback.md).
