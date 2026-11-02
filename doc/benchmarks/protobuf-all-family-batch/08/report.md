# Complete Python processing with shared validated batches

Ticket08 passes complete normal Python processing of the original64-host logical workload in
new3/3:736 streams,265,953,028 records and11,736,029,548 actual CSV bytes. Every file's SHA256,
bytes and logical count matches the frozen ordered CSV inventory. Both task/throughput reports
match ticket01 and a fresh normal legacyCSV parse; canonical and all input/source hashes match.
The dataset has the original five active families; the remaining13 retain independent nonempty
production evidence from06 and the current actual-family tests. No native decoder/exporter,
hash-only output, truncation, sampling reduction or partial publication substitutes for completion.

The production statistics path still invokes the original Task/Packet metric extractors, coercing
their three actual inputs. Port typed ingestion shares the minimally extracted old endpoint
accounting and float conversion order, including time0 and first-Rx/last-Tx subtraction. Other
families fully decode/validate and check footer/manifest without unnecessary metric stringification.
No protocol, callback, ledger, sampling, report formula, timestamp precision or default changes.

The original reader frame decoder was minimally extracted and its old row caller passed106 tests
before connecting new consumers. Row and field-batch APIs share pending rows, consumption counters,
whole-frame validation, footer and failure state. Recovery overrides that same frame boundary.
Partial row/batch interleaving never replays data; early stop remains unchecked; quotas still validate
the selected suffix. `validate_remaining()` avoids per-row TraceRecord wrappers but still validates
every field/shape. DecodeError is resolved per stream after the original schema/runtime checks;
the Queue validator imports once per block while checking every row.

CSV export uses fixed column access for validated simple families1/2/3/5/16; arrays, booleans,
double presentation and rerouting `na` retain the untouched original formatter. Whole-block time
validation, filtering, numeric rank/path order and staged publication remain. Quoted open labels,
zero/None/extremes, path alignment, optional shapes and IEEE storage tests pass. No new Protobuf
dependency is imported by legacyCSV/text/gzip paths. CLI arguments and output schema are unchanged.

Before editing production code, bounded cProfile measured five actual streams from the frozen
control with matching old tools, current54 on that same raw, and current54 on new3/3. Each mode
consumes213,018 rows (50k per selected stream maximum, shorter streams complete). These prefixes
are explicitly unchecked and are not full-processing evidence. After profiles use the same streams
and exact sample CSV bytes through the new batch consumers. All timing is descriptive; profiler
overhead and deliberately balanced family sampling prevent extrapolating family CPU shares.

| Source / tools / consumer | Iterate profile s | Statistics profile s | Export profile s |
| --- | ---: | ---: | ---: |
| frozen QueueBatch / matched old tools / rows | 2.694 | 3.203 | 4.767 |
| same QueueBatch / current54 / rows | 2.722 | 3.212 | 4.776 |
| new3/3 / current54 / rows | 1.874 | 2.257 | 3.633 |
| same new3/3 / optimized tools / batches | 1.670 | 1.747 | 1.813 |

Exclusive current-new before costs included .194s all-field stringification in statistics and
.438s generic CSV formatting plus .313s builtin writerow in export. Decoder/validator/object and
I/O call costs are separately retained in pstats/JSON, rather than treating record share as CPU
share. The after comparison isolates Python consumer changes on identical raw prefixes; the
complete baseline/new-format comparison below is an end-to-end encoding+Python interaction study.
It does not isolate the whole-case contribution of each individual optimization or prove stable
offline speedup from one sample.

| Normal production command | Old QB wall s / CPU s / RSS KiB | New3/3 wall s / CPU s / RSS KiB | New300s challenge |
| --- | ---: | ---: | --- |
| parse | 799.821 / 799.36 / 375208 | 447.884 / 447.56 / 375592 | miss |
| export | 1207.795 / 1206.97 / 46028 | 572.303 / 571.78 / 46524 | miss |
| legacy-parse | 79.800 / 79.58 / 370192 | 81.672 / 81.43 / 370416 | pass |

All full commands use normal `ub_tools.py trace parse/export` with Python3.12, CPU15 and the
existing Protobuf runtime. Each has a preregistered3600s watchdog,32GiB package budget and16GiB free
reserve. Analysis/export durations include full validation, actual file writes and publication;
the subsequent comparison hashes are outside both old/new CLI timings. A300s miss is recorded as
a failed challenge, never redefined as a completion failure or silently waived hard requirement.
Raw byte totals include schema/manifest; allocated bytes are separately recorded, not device I/O.

The current raw case has2,779,518,833 archive bytes. Descriptive collection took329.856s and was
not a09formal performance sample; it is not compared against an old unpaired collection time to
claim an improvement. The new case copies original structured topology, compiled routing and
traffic byte-for-byte, uses the runtime catalog's full resolved snapshot and switches only encoding
globals from oldQueueBatch to3/3. Actual generic --RngSeed=1/--RngRun=1 flags match the reference;
both runners inherit local rngRun default10 and call SetSeed(10), so effective seed10/run1 is
preserved. The old plan's generic seed wording is clarified in the execution record.

Final124 affected tests pass without helper skips,42 reference checks pass, and actual families,
path/algorithm/lifecycle/rerouting cases plus all four parallel reader modes pass. The old full-view
verifier's continuous hash/count block was extracted and proved through its old caller on readonly
baseline links before the new full-run caller. Original baseline metadata hashes remain unchanged.
All18-family wire support and previous negative collection-side replay results remain from06.

One Standards P2 was found and fixed: a resumed batch generator could drain pending rows after
close when interleaved with row reads. A red regression proved it; checking open state on every
resume fixed it, followed by the124-test full pass and independent recheck. Both review axes report
no remaining actionable code defect. Spec review also required complete launcher/verifier/helper
and oracle provenance and accurate seed wording; both are recorded.

Provenance limitation: production tools were frozen and inventoried before launch, but exact
wrapper/new-verifier/helper/oracle source bindings were first recorded while parse was running.
The supplemental audit is explicitly POST-LAUNCH, includes exact source copies and oracle hashes,
and verifies them unchanged through completion; it is not presented as a launch-time attestation.
The prior baseline helper hash also matches its frozen01 pin. This limitation remains visible.

Other retained failures are the first structured-case launch without explicit structured flags;
a test's illegal uint64TaskID corrected to its actual uint32 contract; and first verifier/full-run
preflight failures because initial profiling created seven new .pyc files inside the frozen tools
COPY. Exact inventories proved only those own caches were added, with no source/raw/view changes.
They were archived then removed by exact name, restoring the original inventory; profilers now
disable bytecode. The readonly old-caller retry and original metadata hashes prove restoration.
Failed directories, logs, manifests and initial script versions are preserved separately.

Large raw and the real CSV remain at the case/package paths in provenance. The compact archive
contains exact commands, plans, inputs, resolved catalog, schemas/manifests, hashes, reports,
canonical, profiles, failed/final tests, audits, source patches/snapshots and version mapping. It
excludes the multi-GiB raw/CSV payloads; those are retained locally with complete inventories.
Both patches apply to their recorded bases. Tools and main are paired at closeout. ProjectCSV and
ordinary Protobuf1/1 defaults remain until09passes its fresh matched CPU/space release gates.
No push/merge/new worktree or delegated implementation occurred.
