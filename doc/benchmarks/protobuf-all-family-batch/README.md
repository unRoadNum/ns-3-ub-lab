# All-family Protobuf trace work

This work extends lossless encoding to all 18 structured raw trace families. The
confirmed decision is [ADR0034](../../adr/0034-adopt-all-family-batched-protobuf-traces.md).
Implementation is in progress. The [complete Python baseline and real replay](01/report.md)
are verified. [Port/Queue development blocks](02/report.md) now pass their functional gates.
[The complete18-family audit](06/report.md) and [four-mode correctness/failure closure](07/report.md)
also pass. [Complete new-format production Python processing](08/report.md) passes its full
CSV/report/count/hash gates. [Fresh matched collection](09/report.md) completes its finite
matrix and all12logical proofs, but fails the joint CPU/space prerequisite: aggregate raw
falls about9.96%, while formal median CPU rises264.88→318.39s (+20.20%). Ticket09 remains open
and default switching is unexecuted. Ticket07 documents the accepted legacy cross-owner physical-order
exception; cross-format exact comparisons use common immediate writer chunks without sorting.

The subsequent [Queue rollback integration](../queue-trace-rollback/20261103/report.md) restores
independent Queue encoding/buffering while preserving all four execution modes. Its separately
recorded one-pair result and accepted Queue memory-accounting exception do not rewrite the frozen
measurements below or close ticket09's default-release hold.

## Frozen control

| Component | Commit |
| --- | --- |
| Implementation starting point | `ca3bd5b44e5f6f0f2a2628bd7a6512d61495b576` |
| Starting tools | `2e107ba4910c3ad3689ff87797982306f1c67e0a` |
| QueueBatch control | `87d6a74589365d207f16601d8e2dbb0227f7a3b5` |
| QueueBatch tools | `e4167b16a10bdeec1df53cecc1a4ae299806f697` |

The control's 64-host case has 736 streams and 265,953,028 logical records. Its
3,086,992,999 raw archive bytes include the schema and manifest. This is a size
anchor; the old single collection CPU time is not a denominator for new claims.
The original input hashes, resolved parameters, canonical output and negative
results remain read-only in the control's
`doc/benchmarks/protobuf-queue-batch-experiment/20261101/` evidence.

That old experiment did not complete full production Python analysis or export
within 300 seconds. Its complete native-helper view hashes are comparison
oracles, not production Python completion evidence. One-row QueueBatch blocks
grew 46.37% in its bounded replay. These limitations remain part of the record.

## Complete Python baseline

Use a checkout of the pinned control with its original ignored raw archive
available. The driver verifies the source pins, input/evidence hashes and raw
size, copies the matching tools from Git, and takes new-only output paths.
The view oracles are read from the verified evidence tar, and the driver/helper
must match their prepared hashes at run start. No reference output is modified.

```sh
flock -x /tmp/openusim-trace-split-20261101/resource.lock \
  env PYTHONDONTWRITEBYTECODE=1 python3.12 tests/protobuf_trace/all_family_baseline.py \
  prepare --package .scratch/protobuf-all-family-batch/NEW-baseline \
  --reference /absolute/path/to/frozen-control
flock -x /tmp/openusim-trace-split-20261101/resource.lock \
  env PYTHONDONTWRITEBYTECODE=1 python3.12 tests/protobuf_trace/all_family_baseline.py \
  run --package .scratch/protobuf-all-family-batch/NEW-baseline
flock -x /tmp/openusim-trace-split-20261101/resource.lock \
  env PYTHONDONTWRITEBYTECODE=1 python3.12 tests/protobuf_trace/all_family_baseline.py \
  verify --package .scratch/protobuf-all-family-batch/NEW-baseline
```

The prepared manifest runs the normal Python CLI for full Protobuf analysis,
real full CSV export, then legacy analysis of that complete CSV view. Each
command uses CPU15 and a 3,600-second watchdog, with a 16 GiB package budget and
8 GiB free-space reserve. The supervisor owns the command process group;
GNU timeout uses `--foreground` so budget termination also stops its descendants.
No command publishes partial output as a complete baseline. Full CSV hashes,
logical counts, both reports and unchanged raw inputs are checked at the end.
The 300-second challenge is recorded separately from the completion requirement.

The first attempt was externally interrupted and retained without final timings
or reports. A second attempt was launched before live budget monitoring and
source-provenance hardening were added. Its supplementary audit identifies that
boundary; it must not be described as having used the later supervisor. Its
production tools remain the frozen control tools. The full run completed: analysis
799.821 s, real CSV export 1,207.795 s, legacy-view analysis 79.800 s. All 736 files,
265,953,028 records, 11,736,029,548 CSV bytes and both reports match. Analysis/export
did not meet the 300-second challenge. These single runs are descriptive timings.

## Bounded real-record replay

The Python extractor uses the production reader to freeze the first 65,536 Port
and Queue records, their typed fields, expected CSV, source stream metadata and
hashes. The C++ helper reads only this private typed transport, and submits the
values through the existing collection recorder. It contains no native
Protobuf input decoder, analysis or CSV exporter.

```sh
flock -x /tmp/openusim-trace-split-20261101/resource.lock \
  env PYTHONDONTWRITEBYTECODE=1 python3.12 tests/protobuf_trace/run_typed_replay.py \
  --package .scratch/protobuf-all-family-batch/NEW-replay \
  --tools /absolute/path/to/prepared-baseline/control-tools \
  --original /absolute/path/to/frozen-control/scratch/20261101-protobuf-queue-batch-experiment/cases/full-batch/runlog/protobuf
```

Build the repository's `ub-quick-example` target before using this entry. The
driver compiles only the small collection-side helper against that library.
Each family has five CSV and five Protobuf recorder repetitions; all expected
repetitions, exported CSV hashes and typed records must match. CPU includes
recorder initialization, recording, finalization, manifest publication and Release, and
excludes Python extraction and C++ input loading. Replay CPU is descriptive and
cannot replace the complete simulation collection comparison.

The initial replay and final hardened replay passed against the unchanged v1 recorder.
The three resource-supervision tests and two existing summarizer tests also passed.
The [18-family historical anchor inventory](historical-anchors.json) identifies the
nonempty fixture, record count, schema and file hashes, and production seam for
each family. It establishes the original fixtures; the complete new encoding audit is in06.

## Complete new-format processing

Ticket08 uses the normal Python CLI to analyze and export all736 streams/265,953,028 records.
It publishes11,736,029,548 actual CSV bytes, all matching the frozen per-file hashes and counts;
both reports match ticket01 and a fresh legacyCSV parse. The production frame decoder and metric
accounting are shared by row and batch consumers. Full timing, bounded profiling, failures and
the explicitly post-launch supplemental source audit are recorded in the linked report.
These descriptive offline measurements do not replace ticket09's fresh matched collection gates.

## Matched collection result

The exact frozen control was rebuilt privately with matching release, compiler, Protobuf and
MPI/MTP options. One fresh warmupAB pair and five formal AB/BA/AB/BA/AB pairs use the original
identical64-host inputs and resolved common parameters. One continuous resource lock covers
all collection and logical validation. Full raw hashing between timed processes is explicit and
outside collectionCPU; full CSV exports occur after all12collections.

Allfive treatment CPUs are higher. Every total raw archive is smaller, although Queue itself
grows17.21–17.22%; other active families produce the aggregate saving. The result identifies
the whole implementation outcome, without establishing a CPU cause. Six exact raw cache
proofs bind to completed01/08Python evidence; six fresh normalPython fullCSV exports each
match all736ordered files/265,953,028records/11,736,029,548CSV bytes. Declared temporary views
are removed only after saved complete verification; raw and proof metadata remain.

An earlier matrix failed on an unsupported binary-determinism assumption and stays failed,
with no formal sample reused. Its separate fullCSVdiagnostic and unused preparations remain
visible. The new logical method was preregistered before all12fresh samples. The [report](09/report.md)
retains allpairs, per-family sizes/allocation/bytes per record, separate validation costs,
negative results, failed histories and source/input/build/oracle bindings. OrdinaryPB1/1 and
projectCSV defaults remain; final default-release ON/OFF integration and schema freeze have
not run. Eight tickets are complete;09requires a new CPU design choice.

## Knowledge Sources

- [ADR0033](../../adr/0033-add-optional-protobuf-trace-output.md) and the frozen
  [v1 field contract](../../protobuf-trace-fields.md): historical values, presence,
  public views, completion and recovery boundaries.
- [Implementation workflow](../../agents/implementation-workflow.md): sequential
  ticket ownership, reuse, characterization and separate review.
- [Trace observability](../../../.agents/skills/openusim-references/trace-observability.md):
  encoding gains must retain the same recorded evidence.
- [Controlled experiment method](../../../.agents/skills/openusim-references/controlled-experiment-method.md):
  preregistration, provenance, bounded resource use and visible negative results.
- The frozen QueueBatch evidence above: exact inputs, historic limits and replay
  anchors. No protocol interpretation was added; `dev-knowledge/specification/`
  was unavailable in the development checkout.
