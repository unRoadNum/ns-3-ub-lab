# Integrate the Queue trace rollback

The user approved restoring the measured Queue encoder and independent buffering while
preserving sequential, MPI, MTP and hybrid operation. Queue encoding state is outside the
writer's shared owner budget; encoded writer chunks remain subject to that budget. Memory
statistics must describe this boundary honestly. CSV and ordinary Protobuf 1/1 stay unchanged;
the rollback applies to the existing explicit 3/3 development selection, without a new selector.
The default-release hold and its original requirements remain in effect.

## Batch Reuse Map

- Pre-refactor commit: `aca8b426608a855d145d61ee233f679f07f0fd62`.
- Semantic batch: restore Queue encoding and independent buffering, adapting stream ownership
  and failure closure to the existing parallel recorder contract.
- Old active symbols: `UbQueueBatchEncoder::{Append,Flush}`, Queue `RecordImpl` branch,
  `FlushQueueBatch` from the saved `20261102-queue-rollback-one-pair/queue-rollback.patch`;
  existing writer `FlushTraceFile`, `AppendBytes`, and recorder stream mutex/finalization.
- Continuous blocks reused: the experimental encoder and 3/3 framing, original Queue options,
  recorder tail drain; expose the existing per-file writer chunk drain for owner transfers.
- Reuse mode: apply the saved patch, remove its single-rank/owner-zero restrictions, and adapt
  only owner transfer, failure propagation and truthful resource-contract documentation.
- Lifecycle adaptations: drain old Queue batch and writer chunks before changing owner;
  finalize tails on their actual execution owner before footers; retain lazy empty streams.
- Preserved behavior: all fields, optional presence, record order/count, schema, public reader,
  exports, callbacks, protocol algorithms, rank isolation, release and failure semantics.
- Explicit changes: Queue no longer participates in deferred encoder admission/shared scratch
  accounting or raw-singleton size selection. Its old per-stream batching thresholds remain.
  Independent encoder capacity is not represented by writer snapshots; process RSS is measured.
- Excluded changes: other encoders, network algorithms, workload, observability, format defaults,
  schema freeze, release gates and historical evidence. No new rank/thread/input restrictions.
- Existing characterization: real 65,536-row Queue/Port prefix equality and complete ordered
  736-file/265,953,028-record CSV proof from the isolated rollback experiment.
- Focused validation: regression for independent Queue buffering, owner 7→0→7 order and tail
  failure; existing writer/recorder/batch suites; public reader/export boundary cases; real
  sequential/MPI/MTP/hybrid integration and runtime I/O faults, ON/OFF build compatibility.
- Re-approval triggers: protocol or other-family semantic changes, reduced supported modes,
  changed logical output, or a different rollback/acceptance objective.

## Acceptance and evidence

Run builds/tests serially under `/tmp/openusim-trace-split-20261101/resource.lock`.
Commands and results will be recorded below. The agreed performance check is one fresh A/B pair
on the original 64-host inputs, with CPU, raw space and peak RSS, plus complete logical proof.
It is descriptive evidence, not five-pair performance acceptance or a default-release decision.

Initial state: tracked main and tools sources clean; four unrelated untracked experiment packages
retained. README/Quick Start and launcher/tools/build/smoke prerequisites were checked. Existing
release build enables Protobuf, MPI, MTP and tests. No builds/tests were running at inspection.

## Validation log

Integration validation is complete. Detailed results and retained artifacts are linked below.

- Red: the new first-row independence regression failed on the pre-change implementation:
  writer `currentBufferedBytes=19968`, `ownerCount=1`, versus zero expected before a Queue block.
- Applied the saved encoder/framing/recorder patch, removed both private parallel restrictions,
  and reused `FlushTraceFile` through a validated, failure-latching `FlushBytes` wrapper.
  Queue owner changes drain pending encoded data before new-owner admission; final tails use the
  actual prior owner. A per-stream mutex protects encoding/transfer throughout.
- Full configured ON build passed (`ninja -C cmake-cache -j 4`), including the affected public
  headers. Seven native batch cases passed, including independent buffering, owner transfer,
  block/transfer/tail I/O failures and retained shared-budget coverage for other encoders.
- Existing writer, Protobuf recorder and lifecycle trace suites passed. The expanded integration
  command `PYTHONPATH=tests/protobuf_trace:scratch/ns-3-ub-tools python3.12 -m unittest -v
  test_batch_parallel test_paths test_parallel test_parallel_failures` passed all 13 tests.
  Unlike the original four-mode fixture, Queue is explicitly enabled and required in the exact
  raw CSV export comparison. Fault injection includes Queue rank/main and MTP/hybrid workers.
- With the production-linked `typed-record-replay` helper enabled, 10 existing reader/Queue
  boundary tests passed (including 1/1024/1025 records, owner changes, signed time extremes,
  optional zero/absence, unknown labels and legal oversized strings). All 20 skill-doc tests passed.
- Test budget assertions were updated only for the explicitly accepted Queue accounting change:
  independent state is excluded from writer scratch, encoded chunks still respect the writer
  watermarks. Generic deferred pressure/failure and non-Queue variable-array budget tests remain.
- Final ON rebuild includes formatting-only adjustments. OFF and matched A/B results follow below.
  Local detailed logs: `.scratch/queue-rollback-integration-20261103/`.
- Full configured OFF build passed using the existing isolated off-cache/off-build directories;
  three native trace suites passed. An actual copied two-node CSV smoke passed, and both
  ordinary/development Protobuf were correctly rejected by the OFF runner.
- Parallel failure ledgers contain 22 existing main/rank cases, 6 existing worker cases and
  10 new Queue-specific cases, all passed; no watchdog or surviving-process exception was used.
- Matched package: `scratch/20261103-queue-rollback-integration/`. One preparation attempt failed
  before simulation because Git escaped a Chinese documentation filename in source hashing.
  NUL-delimited file inventory fixed it; all failed preparation files/logs are retained. No timed
  case was retried. Input/source/build/tool/oracle bindings were sealed before starting A.

## Matched result and integration outcome

Both fresh cases completed and passed the complete ordered public-CSV proof: 736 files,
265,953,028 records and 11,736,029,548 CSV bytes each, with identical canonical hashes and
unchanged raw file inventories before/after export. All source/input/build/tool/oracle bindings
remained intact. Current production sources, executable and ns-3 libraries match the measured
candidate exactly. The complete result is `matched` for the preregistered prediction.

| Measured value | A: before rollback | B: integrated rollback | Change |
| --- | ---: | ---: | ---: |
| Collection CPU (s) | 334.01 | 274.39 | -17.85% |
| Total raw archive bytes | 2,779,521,076 | 2,423,001,025 | -12.83% |
| Queue bytes | 2,205,649,640 | 1,882,988,755 | -14.63% |
| Peak process RSS (KiB) | 147,140 | 154,556 | +5.04% |

The complete production Python exports took 578.59 s and 508.15 s, respectively, outside
collection timing. This is one descriptive A/B pair without warmups or repeated samples;
no stable-speedup, parallel-performance or default-release claim is made. The original ticket09
hold and release requirements remain. Integration acceptance covers the restored Queue path,
four-mode correctness, failure closure and this bounded matched result.

[Chinese report and compact evidence](../benchmarks/queue-trace-rollback/20261103/report.md)
retain the complete results, commands, source/build bindings, preparation failure, input snapshot,
logical proof metadata and build/test logs. Full raw/CSV data remain in the new scratch package.

## Separate source review

Reviewed the final production diff against `aca8b4266` and the saved experimental patch after
validation. The old Queue options, field/presence branches, dictionaries, signed-delta overflow
checks and block thresholds are reused; only 3/3 framing was already adapted by the experiment.
The integration adds no new decoder, protocol, queue/scheduler or congestion behavior.

The original per-stream mutex protects Queue state. On owner change, the prior tail is appended
using its previous owner, then the existing writer per-file chunk drain runs before any new-owner
row. This also drains already-completed older blocks, so an empty encoder tail cannot leave an
older writer chunk behind. Stream→owner→file locking is preserved; writer draining never acquires
another stream mutex. Finalization requires stopped producers as before, drains Queue tails before
writer blocks/footer/manifest, and latches failures. Release discards state without publication.
Lazy empty streams and rank-specific path/schema/manifest handling are unchanged.

No new rank/thread/configuration restriction is introduced. CSV and 1/1 use their old encoders;
non-Queue 3/3 families use their old deferred encoder and budget. Queue's old independent retained
capacity intentionally remains outside writer statistics, and the docs/tests no longer describe
those statistics as a bound on all trace memory. Parallel correctness/failure checks directly
exercise Queue. No unresolved source-review defect was found in the integration scope.

## Knowledge sources

- [ADR0034](../adr/0034-adopt-all-family-batched-protobuf-traces.md): accepted format, ordering,
  resource-accounting change and unchanged release boundary.
- [Batched format contract](../protobuf-batch-development.md) and
  [trace observability](../../.agents/skills/openusim-references/trace-observability.md): writer
  accounting versus process RSS, logical evidence and execution-owner ordering.
- Original Queue encoder at `87d6a7458` and the preserved experimental patch SHA-256
  `53fba4aca308cecb02db0a18ffac273730a959a5260b05f801bfb280bafb4b92`: exact reuse source.
- Existing writer `FlushTraceFile`, actual recorder/runner tests and public Python decoder/export:
  production boundaries used for ordering, failure closure and logical checks. No new protocol
  interpretation or unavailable specification-PDF evidence is claimed.
