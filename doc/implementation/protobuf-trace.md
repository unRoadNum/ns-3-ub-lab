# Optional Protobuf trace implementation evidence

Tickets 01–12 are complete on `codex/trace-optimization`; final paired revisions and validation
are recorded under ticket12 below. Known broader test failures remain explicitly unresolved.
The original main baseline is `c7f3253ed3f26232702ab40f7991d5879a3794d0`;
the original tools baseline is `0fec3aedb7fe778b8282a5a1257a262a80d3029d`.
Other experimental trace branches are not compatibility or performance baselines.
The local task package and raw execution logs live in `.scratch/protobuf-trace/`.

## Ticket 01: preserve CSV boundaries

Status: complete (M0), with the unrelated missing-pcap-fixture full-suite limitation below.

The old byte writer was extracted from `UbUtils` into `UbTraceWriter`, retaining its
lazy streams, owner-local chunks, pressure flush, descriptor LRU, and metrics. `UbUtils`
still supplies the execution owner and line delimiters, creates CSV rows, and emits the
original lifecycle/rerouting teardown observations before draining the writer.
Generic text retains append behavior; run-scoped CSV retains first-write truncation.
Writer I/O failure continues to abort in this preservation step. No Protobuf dependency,
format selection, protocol change, or trace-volume change is introduced by this ticket.

The tools extract historical file selection and text/CSV opening into
`trace_analysis/legacy_reader.py`. Existing task/port coercion, metric formulas, report
rendering, direct-script entry points, and basename priority remain in use.

### Reuse and validation boundary

Pre-refactor symbols: `GetTraceFile`, `ResolveTraceSink`, `GetCachedTraceSink`,
`ConfigureTraceWriter`, `GetTraceOwner`, `CommitTraceChunk`, `CloseTraceFile`,
`AppendTraceLine`, `FlushTraceFile`, `FlushTraceOwner`, `AppendCsvRow`, and the writer
portion of `Destroy`. Continuous blocks were moved, with byte/header separation and
instance ownership as the adaptations. Epoch checking remains before state dereference;
an instance identifier also prevents another writer's caches/handles from being reused.

Production callbacks, protocol algorithms, gates, numeric formatting, and cleanup scope
are outside this batch. Existing writer fault injection, concurrent writing, category-gate,
CSV endpoint, and lifecycle fixtures remain the characterization boundaries. The existing
writer fixture additionally checks stale epochs and repeated cleanup.

Baseline configuration and targeted build passed:

```sh
python3.12 ./ns3 configure --enable-modules=unified-bus --disable-examples --enable-tests --disable-mpi --disable-mtp --disable-werror -d release -G Ninja
python3.12 ./ns3 build -j 4 ub-quick-example test-runner
```

Baseline focused suites passed: `unified-bus-trace-writer`, `unified-bus-runtime-tools`,
and `unified-bus-lifecycle-trace`, using `build/utils/ns3.44-test-runner --test-name=NAME --verbose`.
The candidate public-header/CMake change also passed `python3.12 ./ns3 build -j 4`.

From the tools root, the baseline passed 85 tests with
`python3 -m unittest trace_analysis.test_task_statistics trace_analysis.test_cal_throughput test_ub_tools`.
Both baseline and candidate passed the 10 analysis tests with `python3 -S -m unittest
trace_analysis.test_task_statistics trace_analysis.test_cal_throughput`, excluding site packages.

Tracked inputs from `scratch/2nodes_single-tp` were copied to separate baseline/candidate
case directories under `evidence/01/`; the original case was not run or modified. The
baseline run with `python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=CASE'`
produced 35 raw CSV files and both existing reports. Input/output SHA-256 inventories and
command exit statuses are retained locally. All 37 candidate outputs match the baseline byte for
byte, with the same path set. The candidate focused suites and all 85 Python tests also passed.

`python3 ./test.py --no-build --jobs=1` ran 182 suites: 181 passed, one failed (`pcap-file`).
The failure is an unrelated baseline fixture gap: `src/network/test/known.pcap` is absent both
from this checkout and the original commit tree. The unchanged pcap test fails opening that path;
its production/test source has no diff. This is recorded as FAIL, not a successful full suite.
`ldd build/lib/libns3.44-unified-bus.so` confirms no Protobuf library linkage. Full-suite generated
reports in the sample case's previously absent `test/` directory were archived locally, then
only those newly generated files were removed.

### Knowledge sources

- `doc/trace-runlog-format.md`: existing CSV fields and formatting boundary.
- `.agents/skills/openusim-references/trace-observability.md`: category gates and host-I/O controls.
- `doc/adr/0033-add-optional-protobuf-trace-output.md`: approved storage-only scope.
- No UB protocol specification rule is changed; `dev-knowledge/specification/` remains the
  protocol authority, and no new protocol oracle is introduced.

### Independent review and closeout

Standards review found no actionable issue. Spec review found one P2: arbitrary-cwd loading
of the old analysis modules by absolute file path could no longer find their shared reader.
The existing analysis fixture now reproduces that use from a temporary directory under
`python -I -S`; it failed before the fix and passed after sibling resolution was made relative
to `__file__`. The fix does not mutate `sys.path` or change statistical calculations.
A read-only follow-up review confirmed resolution with no remaining actionable findings.
After this Python-only fix, all 86 Python tests and all 11 site-package-free analysis tests passed.
The unchanged C++ suites were not repeated for this Python import fix.

Main implementation commit: `da8668daf`. Tools extraction commit: `8803406`;
tools import compatibility fix: `78efd90`. This closeout updates the gitlink to that tested
revision. Ticket 02 may now begin; optional Protobuf output is not yet implemented.

## Ticket 02: optional Port Protobuf round trip

Status: complete (first part of M1). Main implementation: `3db7b439f`; tools: `2a3b1d0`.
This is a development format with Port production coverage; unsupported families, normal
Protobuf statistics, MPI and MTP requests fail explicitly. Formal historical v1 support is
reserved for ticket 10. Default output remains CSV.

The optional CMake path generates Lite code and a descriptor from the sole editable schema,
embeds its bytes/hash, and checks generation, native compilation/linking and a round trip.
A normalized compiler/header release check also rejects unsupported mixed releases. The
verified combination is Ubuntu protoc/headers/Lite 3.21.12 (`3.21.12-8.2ubuntu0.4` packages),
Python 3.12.3 with protobuf 7.35.1, GCC 13.3 and CMake 3.28.3. Packages were explicitly
downloaded and extracted into the ignored local toolchain, with package hashes recorded;
CMake never downloads dependencies. Other combinations are not claimed as verified.

All 18 family IDs and field declarations are registered in `src/unified-bus/proto/ub-trace.proto`;
`doc/protobuf-trace-fields.md` records sources, tags, widths, presence, units and rendering.
Only Port has an active typed encoder/decoder in this ticket. Its callback fields, gates,
timestamp and CSV rendering remain unchanged. The recorder shares the extracted writer's
buffer, pressure and LRU logic, synchronously encodes input, checks typed/instance/epoch
handles, creates streams lazily, and writes footer/inventory/manifest only after successful
drain and close. Failed writers latch the first I/O error without a rescue drain. The runner
handles errors outside writer locks and exits nonzero. Configuration is checked before old
runlog cleanup, and Protobuf finalization follows simulator teardown.

The Python API streams named values, verifies schema structure/hash, minimal framing,
counts and EOF, and distinguishes unchecked early close from complete validation. Full
case export validates the exact manifest file set and stages all output before directory
publication. Its legacy Port text grammar is shared with the existing throughput parser;
statistical formulas are unchanged. Optional dependencies remain lazy.

### Acceptance evidence

The final serial command ledger is
`.scratch/protobuf-trace/evidence/02/final-validation-ledger.json`. It includes:

- ON and OFF full builds with `python3.12 ./ns3 build -j 4`; OFF additionally sets
  `CMAKE_DISABLE_FIND_PACKAGE_Protobuf=TRUE` and has no Protobuf library dependency.
  Missing-dependency and mismatched-header ON configure probes fail as expected.
- The new four-test recorder suite, existing writer/runtime/lifecycle suites, FD-limit-one
  reopen and four-thread fixtures, and write/flush/close/manifest failure cases pass.
  Python reads and exports all 1,600 records from eight C++ reopen/concurrent streams.
- Tools command `python3 -m unittest trace_analysis.test_protobuf_trace
  trace_analysis.test_task_statistics trace_analysis.test_cal_throughput test_ub_tools`
  passes 105 tests. Eleven legacy tests pass under `python3 -S`; a separate no-site probe
  demonstrates CSV API availability and an explicit missing-Protobuf error.
- `python3 tests/protobuf_trace/test_runner.py` passes three pre-cleanup rejection tests
  in both ON and OFF builds. Twenty skill-documentation tests pass.
- Production smoke callbacks produce eight Port files whose exported CSV bytes match
  the CSV run. All 35 default CSV traces and two reports match ticket 01, in ON and OFF builds.
- `python3 ./test.py --no-build --jobs=1`: 182/183 suites pass, zero crashes. The sole
  failure remains the original missing `known.pcap` fixture described above. Sample-case
  outputs were saved and restored around this test run.

Earlier accidentally overlapping build/configure invocations are recorded as execution
mistakes in the local task brief and excluded from acceptance. The final orchestrator
waits for every subprocess exit before starting another. Delivery is restored to the
verified ON configuration; the option's source default remains OFF.

### Review and knowledge sources

The separate root review against `8d419abe1` / tools `78efd90` checked old branches,
writer ordering, handle lifetime, cleanup/finalization, callback fields and gates, and
reader/export error behavior. No protocol, ACK/RTO, queue, scheduler or congestion
algorithm is changed. The independent standards review found duplicate legacy grammar;
the spec review found late budget validation, ignored directory-scan errors and output
target-change detection gaps. Each received a failing regression before its fix, and both
read-only followups confirmed resolution. A later focused review of the CMake release
check found no actionable issue.

Sources: the accepted ADR 0033, existing trace format document, and the repository's
trace-observability, throughput-evidence and spec-to-toolchain knowledge cards. The
implementation updates those cards and the runtime parameter fallback for `UB_TRACE_FORMAT`.
Official Protobuf version/compatibility guidance is linked in the format document.
No new interpretation of `dev-knowledge/specification/` protocol semantics is introduced.

## Ticket 03: Task/Packet recording and direct statistics

Status: complete (M1). Main implementation: `e2adcc36c`; tools: `98e6c36`.
Task, Packet and Port now reach the shared streaming reader and existing two reports directly
from Protobuf. Other family gates remain explicit until their migration tickets. Default CSV
remains unchanged. No task join, throughput formula, protocol observation or subscription changes.

Twenty-three old Task/Packet rendering blocks now construct named typed observations. TP, CTP,
LDST, task-only records, optional zero and missing values preserve their old source expressions;
stream ownership never replaces source/destination. The existing task aggregation/rendering and
Port endpoint arithmetic are extracted and reused by both formats. Protobuf inputs are fully
validated before publishing reports, with no raw CSV intermediate. The old script accepts a
format argument, and analysis failure now reaches the runner as a nonzero result.

Both reports are prepared before publication. A marker and backups support rollback on a second
replacement failure; failed rollback or interrupted publication leaves recovery evidence and
blocks the next publication. This is not an atomic two-file transaction. Legacy input read errors
propagate, while gzip Port prose uses the shared opener already implied by old file selection.

### Acceptance evidence

Local evidence and exact commands are under `.scratch/protobuf-trace/evidence/03/`, including
`final-validation-ledger.json`. All validation ran serially.

- A full ON build passes. The production TP, atomic CTP and LDST fixtures compare raw CSV
  exports, both reports and canonical output between CSV and Protobuf. Reports also match
  outputs generated by archived pre-change tools `2a3b1d0`. Initial family tests failed at the
  old unsupported-family gate, then passed after migration.
- Tools acceptance passes 116 tests, including preparation, publication, rollback, interrupted
  publication, input errors, presence and format ambiguity. Eleven legacy tests pass with
  `python3 -S`. Runner tests pass four cases, including an analysis subprocess exiting nonzero.
- Recorder suite passes four cases. All 37 frozen default CSV traces/reports remain byte-identical.
  `python3 -m unittest discover -s tests/openusim_skills -p test_skill_docs.py` passes 20 tests.
  An earlier direct execution of that test file ran zero tests and is explicitly excluded.
- Full repository run initially passed 180/183 suites, with zero crashes. Besides the known
  missing pcap fixture, both example suites exposed a bounded-stop GBN configuration fixture:
  incomplete tasks caused old statistics to fail, formerly swallowed by the runner. GBN and
  selective configuration fixtures now disable automatic analysis while retaining their traffic,
  stop time and assertions. Both complete affected suites pass after a targeted test-runner
  rebuild. The unaffected suites were not repeated for this test-only fix; the full initial run
  remains recorded as failed. Sample case outputs were saved and restored.

### Review and knowledge sources

The separate root review compared against `8dc34e00d` / tools `2a3b1d0`, checking all callback
fields, optional values, event ordering and unchanged metric operations. Standards review was
clean. Spec review identified publication interruption cleanup and malformed legacy timestamp
error-state gaps; failing regressions preceded fixes and both followups confirmed resolution.
A bounded configuration-test adaptation was also reviewed without findings.

Sources: ADR 0033, the trace format/field documents, and the trace-observability,
throughput-evidence and spec-to-toolchain cards updated with the implementation. No new
`dev-knowledge/specification/` protocol interpretation is introduced.

## Ticket 04: path, queue and TPG observations

Status: complete (M2 partial). Main implementation: `adfaaef06`; tools: `4b8b80e`.
AllPacket, Queue and TPGPhase now have typed production capture, Protobuf encoding, shared
Python views and CSV export. The schema declarations from ticket 02 are unchanged.

AllPacket preserves the original tag traversal, packet labels and NAK/SACK ACK-file grouping.
Its five path columns become aligned integer/None lists, with ps event time and ns hop time;
CSV restores the old semicolon representation. Missing endpoint ports also mean missing
endpoint times, while actual zero stays present. Signed conversion is checked before narrowing.
Queue retains the original observation points, occupancy expressions and absent fields. TPG
retains member order, duplicates, initial selection, free strategy text and lazy file creation.
No protocol, queue-accounting, subscription or packet-identity behavior changes.

### Acceptance evidence

Evidence is under `.scratch/protobuf-trace/evidence/04/`, with `validation-ledger.json`,
`final-ledger.json`, `source-comparison.json` and input SHA-256 inventories.

- Both full ON builds pass, including the rebuild after formatting. Initial production tests
  fail against ticket 03's unsupported Queue gate, then pass with the migrated families.
- Real `2nodes_multiple-tp` and `2nodes_ldst-cfg7` runs compare all CSV files and canonical
  outputs between formats. All raw CSV bytes also match saved pre-change runs. The multi-TP
  case produces TPG; the LDST case retains its absence. Shared records from both formats match.
- The five-test C++ recorder suite passes. Its new cross-language fixture covers UINT64_MAX
  packet UID, INT64_MAX times, zero and missing endpoints, and duplicate TPG member order.
  The Python-exported CSV bytes and named views match the C++ CSV writer.
- Existing runtime-tools, four runner tests and all three ticket 03 production family fixtures
  pass. Final tools acceptance passes 118 tests. Twelve legacy tests pass under `python3 -S`;
  a separate no-site probe reads 25,725 real path/queue/TPG records without protobuf imports.
  Twenty documentation tests and both diff whitespace checks pass.
- This additive family ticket uses its focused acceptance suite and a full build. It does not
  rerun or claim resolution of the unrelated repository `known.pcap` fixture failure.

### Review and knowledge sources

The separate root review compared callback branches, expressions, owner scope and ordering
against `5f3875280` / tools `98e6c36`. Standards review was clean. Spec review found malformed
legacy CSV failures escaping the failed-state latch, omitted Queue presence checks, and negative
TPG values admitted by Python indexing. New failing regressions preceded fixes; follow-up review
confirmed all resolved. Repeated validation of malformed input continues to fail.

Sources: ADR 0033, the field registry and trace format document, and the trace-observability,
throughput-evidence and spec-to-toolchain cards updated with this ticket. Existing tag and queue
observations remain authoritative; no new `dev-knowledge/specification/` interpretation is added.

## Ticket 05: flow-control, congestion-control and TP debug

Status: complete (M2 partial). Main implementation: `9fa1cb833`; tools: `593a803`.
Families 7–15 now have typed capture, Protobuf encoding, shared views and CSV export:
PFC, dynamic PFC, CBFC, DCQCN mark/CNP/sender, CAQM ACK/sender and TP debug.

The twelve existing callbacks retain their guards, event order and source expressions.
CBFC uses the original signed multiplication with the actual cell size; priority remains distinct
from VL. CAQM suppression and encoding remain unchanged. TP debug retains its independent
master-gate behavior, node/TP filters and inclusive time window. Free action/reason strings,
optional observations and zero-valued fields are preserved. No protocol algorithm changes.

DCQCN stores the observed double on wire. The shared Python view normalizes alpha/probability
to the old six-decimal values; export retains six digits and negative zero. The C++ CSV codec
reuses the original fixed-precision renderer. Boolean views remain bool and export as 0/1.

### Acceptance evidence

Evidence is under `.scratch/protobuf-trace/evidence/05/`; `validation-ledger.json` records the
serial acceptance commands, and `field-source-map.json` records callback expressions.

- The initial test-only fixture build saves all nine old callback CSV files. Its Protobuf
  assertions fail before migration. The full ON implementation build and later targeted
  review-fix build pass. A first fixture launch missed singleton initialization and aborted
  before capture; that harness error is documented and excluded from functional evidence.
- The final seven-test recorder suite and cross-language callback integration pass. All nine
  saved old CSV files remain byte-identical, including floating ties/adjacent binary values,
  negative zero, signed credit conversion and source-width boundaries. Ten exported files
  and their shared views match the C++ CSV path; the extra file covers free-action collisions.
- Existing runtime-tools, flow-control and congestion-control suites pass. A production smoke
  run compares 24 raw trace files, both reports and canonical output between formats. All
  previous Task/Packet/Port and path/queue/TPG production fixtures and four runner tests pass.
- Tools acceptance passes 121 tests, including malformed numeric input and repeated failed
  validation. Thirteen legacy tests pass under `python3 -S`; an additional no-site probe reads
  all nine algorithm families (43 records) without importing protobuf. Twenty documentation
  tests and both diff whitespace checks pass.
- The unrelated missing pcap fixture is not rerun or reported as fixed in this focused ticket.

### Review and knowledge sources

The separate root review compared against `cfe1ee31d` / tools `4b8b80e`. Standards review was
clean. Spec review found CBFC validation incorrectly treating free action text as callback
identity. C++ and Python failing regressions now cover three colliding labels; validation uses
observed field presence, and legacy reason presence follows the same shape. Follow-up review
confirmed resolution, with real callback CSV/PB equivalence in the final acceptance.

Sources: ADR 0033, the field registry and trace format document, and the trace-observability,
throughput-evidence and spec-to-toolchain cards updated in this ticket. Existing protocol
callbacks remain the observation authority; no new interpretation of
`dev-knowledge/specification/` or congestion/credit algorithms is introduced.

## Ticket 06: lifecycle records and final observations

Status: complete (M2 partial). Main implementation: `028b10538`; tools: `3354222`.
Family 16 reuses `UbLifecycleTraceRecord` and the existing enum registries. An optional typed
sink branches in `Emit/EmitBatch` before CSV construction. CSV keeps its original renderer,
metadata behavior, gates, identity sampling and teardown timing. The lifecycle coordinator,
ledger, resource state machine and cleanup algorithms are unchanged.

The public reader/export view retains original camelCase columns, numeric enums, `time_ns`,
ownerSequence, 64-bit identities/generations and signed counters including INT64_MIN. Undefined
enums and mismatched owners fail explicitly. Batch output remains ordinary ordered records.
Protobuf stays active through simulator destruction and finalizes afterward; the existing MTP
`RunAfter` joins workers before `Run` returns. Actual MTP/MPI integration remains ticket 09.

### Acceptance evidence

Raw evidence: `.scratch/protobuf-trace/evidence/06/`, including the serial validation ledger.

- Before migration, OFF succeeds and four enabled lifecycle PB configurations fail preflight;
  all five old CSV outputs are retained. Final production CSV/PB views, exported bytes and
  canonical outputs match for OFF, SUMMARY, EVENT, DETAIL and DETAIL stride 3 / offset 1.
  All 103 old raw CSV files match exactly. Lifecycle counts are respectively 0, 636, 769,
  1097 and 743; the observed sampling reduction does not change the ledger.
- The full ON build passes, followed by a focused test-fixture rebuild. Initial build attempts
  exposed a template-name typo and fixture-only assertion/private-access errors; these are
  fixed and recorded, not counted as passing runs.
- Nine recorder tests pass, including reused lifecycle batch records, signed/identity bounds,
  a real ScheduleDestroy observation, late/stale handles, repeated Finalize with unchanged
  bytes/mtime, failure latching and the production runner teardown boundary. Cross-language
  callback export matches the original lifecycle encoder.
- Existing lifecycle-trace, lifecycle (including GBN/selective cleanup), parallel-lifecycle and
  runtime-tools suites pass. Five runner tests pass, including invalid lifecycle configuration
  preserving previous output. Tools acceptance passes 124 tests; 15 legacy tests pass with
  site packages disabled; documentation checks pass all 20 tests. Both whitespace checks pass.
- The unrelated missing `known.pcap` baseline fixture is not rerun or reported as resolved.

### Review and knowledge sources

Root review compared main `2c691e905` and tools `593a803`. Standards review was clean. Spec
review found missing pre-cleanup lifecycle validation, undefined enum acceptance and stale OFF
instructions. Seven failing Python enum regressions preceded the validation fix; the runner
checks invalid configuration without removing previous evidence. A follow-up corrected the
teardown fixture's configuration filename, and the final review was clean.

Sources: ADR 0033, trace format and field registry, trace-observability, throughput-evidence and
spec-to-toolchain references. The existing lifecycle record/metadata registry and coordinator are
the observation authority; no new interpretation of `dev-knowledge/specification/` is introduced.

## Ticket 07: reliable rerouting and complete family coverage

Status: complete (M2 complete). Main implementation: `97a6922b4`; tools: `d9c8e9c`.
All 18 raw families now support single-process Protobuf capture, reading and CSV export.
Rerouting wrappers borrow existing events synchronously and add the callback timestamp;
the original CSV renderers, producer state machine and occupancy accounting are retained.
Seven absent uint32 observations remain distinct from zero. Both new streams are case-wide.

State events retain master/packet gates; occupancy details retain their independent gate.
Derived occupancy summary keeps its original path, format and emission conditions. New runs
validate configuration before cleanup, rebuild runlog and remove only the two named old raw
files under output; existing summary, reports, canonical and unrelated files remain intact.
Existing CSV scenario checkers can consume a separate exported view without changing their
protocol assertions. MPI/MTP support and filtered/recovery export remain tickets 08–09.

### Acceptance evidence

Evidence: `.scratch/protobuf-trace/evidence/07/`, including the serial validation ledger,
field-source map, baseline/milestone comparisons and the 18-family coverage matrix.

- Pre-migration CSV production and callback baselines were saved. Protobuf occupancy and both
  cleanup tests failed as expected before implementation. The first full build found a missing
  namespace qualification in the relocated CSV renderer; the corrected full ON build passes.
- Three cross-language integration tests pass, including actual LastAck recovery, four gate
  variants in both formats, and callback numeric/presence boundaries. The real case records
  794 state events and 40,976 occupancy events. Its unchanged recovery checker passes.
- All 38 saved old raw/summary/report artifacts remain byte-identical, with matching canonical
  output. Ten recorder cases and existing reliable-rerouting/runtime-tools suites pass.
- Previous Task/Packet/Port, path/queue/TPG, algorithm and lifecycle fixtures pass. Every one
  of the 18 families has nonempty evidence. The initial frozen 37-file milestone matches in
  both CSV and Protobuf export (74 byte comparisons), with matching canonical output.
- Runner acceptance passes five tests and skips the one applicable only to OFF builds.
  Tools pass 126 tests; no-site legacy tests pass 17; documentation tests pass 20. Whitespace
  checks pass in both repositories. No builds or tests ran concurrently.
- The unrelated missing `known.pcap` baseline fixture remains outside this focused acceptance.

### Review and knowledge sources

Separate root review compared main `7142c53c1` and tools `3354222`; independent standards and
spec reviewers were clean. The review checked old guards, event/column order, field sources,
summary timing, exact cleanup scope, borrowed-record lifetime and reader presence semantics.

Sources: ADR 0033, the trace field registry and format document, throughput-evidence and
spec-to-toolchain cards. Existing reliable-rerouting callbacks and occupancy producer remain
the observation authority; no new `dev-knowledge/specification/` interpretation is introduced.

## Ticket 08: filtered export and explicit recovery

Status: complete (M3 partial). Main implementation: `c3eec4bf9`; tools: `47d0a55`.
The public API and CLI now support integer `[start_ps, end_ps)` selection, a command-wide
positive record limit, and explicit prefix recovery. All selected streams are consumed and
validated after the quota. Lifecycle selection converts ns to ps without changing stored values.
Traversal remains numeric rank, relative path and original in-file order.

Recovery directly reuses the normal reader after strict header/schema/version validation.
The first malformed frame/footer stops at the valid prefix with partial status, reason and
starting offset; I/O and precondition failures remain fatal. Actual incomplete inputs alone
use `.partial.csv`. Complete filtered/recovered inputs retain `.csv`. Metadata distinguishes
whole-case, selected-file and discovered-file validation; discovery never proves case completeness.
Both modes share the old CSV renderer and staged whole-directory publication.

### Acceptance evidence

Evidence is under `.scratch/protobuf-trace/evidence/08/`, including RED/GREEN logs, serial
validation ledger and production-evidence.json. This ticket changes Python and documentation;
no C++ rebuild was necessary.

- Thirteen new API/CLI tests cover malformed lengths/messages/footer/trailing bytes, fatal
  preconditions and I/O, stable partial/failed states, time precision/boundaries, global quota,
  numeric rank order, suffix validation, zero matches, scope, collisions and path consistency.
  Second-input and second-output write/close failures, rename failure and protected destinations
  leave no new formal results. Existing container/publication tests also pass.
- All 139 distinct tools tests pass across focused invocations (126 existing plus 13 new).
  Seventeen no-site legacy tests and twenty documentation tests pass. One initial log redirect
  used the wrong relative path and did not execute tests; a documentation discovery attempt
  selected the wrong directory and ran zero tests. Corrected commands and both errors are kept.
- Six previously captured real C++ cases cover all 18 families. All 129 unfiltered exported
  streams match their original CSV bytes. A production truncation recovers the complete prefix
  with partial metadata; production filters preserve complete-input validation. A custom analysis
  example validates the suffix before publishing and does not extend its first-three-record sum.
- Whitespace checks pass in both repositories. No builds or tests ran concurrently.

### Review and knowledge sources

Root review compared main `f39c25782` and tools `d9c8e9c`. Standards review was clean. Spec review
found CASE recovery accepting a physical rank path inconsistent with the header. A failing
regression preceded the preflight fix; the focused checks and follow-up review are clean.
Explicit-file relocation remains supported with the archived schema.

Sources: ADR 0033, trace format/API contract, the existing decoder/renderer/publication paths,
and updated spec-to-toolchain/throughput-evidence references. No protocol or
`dev-knowledge/specification/` interpretation changes are introduced.

## Ticket 09: MPI/MTP archives and failure propagation

Status: complete (M3 partial). Main implementation: `2fb72f97a`; tools: `3b5bbb8`.
Ranks compare resolved configuration/schema before cleanup. Rank 0 prepares shared output and
publishes the schema; peers verify its bytes. MPI raw files use `rank_N/` directories and keep
lifecycle rank suffixes. All ranks, including empty ones, finalize before rank 0 publishes the
complete inventory. Optional analysis then runs once, before communicator release. MTP workers
join before final callbacks and trace finalization; failure handlers never call MPI from workers.
CSV keeps its raw format and now shares rank-0 directory preparation and single analysis ownership.

### Acceptance evidence

Evidence: `.scratch/protobuf-trace/evidence/09/`; reproduction commands and fixture boundaries
are described in `tests/protobuf_trace/README.md`.

- Full ON build with MPI/MTP and tests passes. One initial test macro compile error was fixed.
  Recorder eleven-case suite, writer, runtime-tools, parallel-lifecycle and MPI dependency suites
  pass. The existing remote-TP example was compiled separately with the current build flags;
  both MPI and hybrid admission/destroy regressions pass, with no residual simulator processes.
- Four-mode production comparison uses two copied pairs, with two local partitions per hybrid
  rank and existing phase dependencies between tasks. Complete raw file sets and bytes, both
  reports and canonical sets match. Concurrent 64 KiB pair runs exposed only legacy Packet UID
  differences; CSV-only repetition reproduces them. Those failures and field comparisons remain
  visible. No field was omitted, normalized or sorted to pass the strict comparison.
- Zero-event rank, same-basename isolation, schema mismatch, malformed inventories, explicit
  reading, recovery and filtered suffix validation pass. Real C++ three-rank output is decoded
  by Python, including its empty middle rank. Automatic analysis runs once, disabled analysis
  runs zero times, and analysis failure exits nonzero while preserving a valid raw archive.
- Linux/Open MPI 4.1.6 provides SINGLE (0) for MPI and SERIALIZED (2) for hybrid. Twelve actual
  I/O injections cover both ranks, main/worker threads, schema and manifest publication, plus
  a peer waiting in a collective. All exit nonzero within roughly 0.4–1.6 seconds, without
  watchdog success, surviving processes, successful manifests or automatic analysis. Configuration
  disagreement preserves prior output. Worker cases use four concurrent pairs and 1 MiB tasks;
  recorded PID/TID proves the failing operation ran on a worker. Other launchers are not validated.
- Early fault fixtures were invalid or did not reach worker disk I/O: a chunk value below its
  minimum, insufficient records before finalization, and launcher core binding/short workloads.
  Their failed evidence is retained. Runtime boundaries, partition code and a syscall capture
  guided the corrected fixture; no production scheduler or fault switches were introduced.
- All 142 tools tests, 17 no-site legacy tests and 20 documentation tests pass. The expanded
  throughput reference first crossed the required table-of-contents threshold; adding its contents
  section resolves that check. Runner tests pass five cases and skip the OFF-only case.
- The broader examples suite passes 32 cases, then fails its local-versus-MPI Clos DAG canonical
  assertion: task 12/14 completion times exchange 2653/2658 ns. An isolated pre-09 runner compiled
  against the current unchanged protocol libraries reproduces exactly the same difference. This
  is a runner isolation check, not a whole-source baseline. That wider suite is not reported PASS,
  and cases after its failure were not run. The unrelated missing `known.pcap` remains unresolved.
- Whitespace checks pass. All builds, simulations and tests ran serially.

### Review and knowledge sources

Root review compared main `1db75cb81` and tools `47d0a55`. Independent spec review is clean.
Standards review found two fixture gaps: incomplete stream-set comparison and MPMD timeout cleanup.
Both now reuse the full-set characterization and shared process-group runner. A missing throughput
reference update was also completed; final standards review is clean.

Sources: ADR 0033, trace format/API contract, the existing MPI communicator ownership and MTP
join/partition paths, and the updated trace-observability, throughput-evidence and spec-to-toolchain
cards. No protocol, scheduling, throughput formula or `dev-knowledge/specification/` interpretation
changes are introduced. Historical freeze and performance acceptance remain tickets 10–11.

## Ticket 10: frozen historical v1 compatibility

Status: complete (M3 complete). Main implementation: `6fb2b5537`; tools: `09a382b`.
Schema/container 1/1 now has immutable C++ archives, public records, old CSV views, reports,
provenance and a full 177-file SHA256 inventory in the tools repository. Eight archives cover
all 18 families, local/hybrid output, an empty middle rank, zero events, path endpoint presence,
ordered arrays, signed/unsigned boundaries and six-decimal rendering. Four fixed legacy
CSV/text/gzip cases preserve the original task/packet/port parser observations.

Header and manifest validation share one explicit supported-version table. Missing dynamic factory
APIs produce `TraceDependencyError` through the old lazy dependency boundary. The generated
contract is preserved as `schema-1.pb`; decoding still uses the archived descriptor. No writer,
protocol, public record, rendering or metric formula changes were made.

### Acceptance evidence

Evidence: `.scratch/protobuf-trace/evidence/10/`. Reproduction and the exact dependency matrix
are tracked in `scratch/ns-3-ub-tools/testdata/protobuf/README.md`.

- Nine historical tests pass, including isolated API export/recovery/reports without simulator
  sources, protoc or generated bindings. Unknown support tables, missing/extra streams, schema-only
  output, missing schema and truncation reject; existing reports remain intact and CLI/API export
  publishes no directory. Generator-only descriptor metadata remains accepted with updated hashes.
- Python 5.29.5, 6.33.5 and 7.35.1 upb each pass all nine tests; 7.35.1 pure Python also passes.
  Isolated 3.20.3 correctly rejects new input for its missing factory API while two legacy tests
  pass. Version, import path, backend, exact command and result are recorded, not inferred ranges.
- All 151 tools tests, 19 no-site legacy tests and 20 documentation tests pass. Existing corruption,
  recovery, selection, publication and rollback tests remain part of this acceptance suite.
- Targeted `ub-quick-example`/`test-runner` build passes. The schema comment-only change leaves the
  compiled descriptor byte-identical: SHA256
  `1385382e18a4caf68233f712b8df2d18a2e707cd532a864396003635cbbb594b`.
  Mechanical audit matches every one of 202 fields and both wire enums with the registry.
- The recorder eleven-case suite produced the one-time boundary inputs; production local/hybrid
  archives were copied from ticket09 evidence. Tests never regenerate them. Git attributes preserve
  original fixture bytes, including intentional Python CSV report CRLF, on subsequent checkouts;
  every staged blob matches the inventory.
- Retained initial failures include expected missing fixtures/version-table/runtime-error REDs,
  a no-site test selecting the NetworkX-dependent unified CLI, and a field-audit regex missing
  lifecycle alias cells. The corrected no-site check uses the existing standalone parser; the
  audit recognizes the documented wire/CSV aliases. No production behavior was changed for them.
- Known broader example canonical and missing `known.pcap` limitations from ticket09 remain;
  those suites were not rerun or marked PASS here. All builds/tests ran serially.

### Review and knowledge sources

Root review compared main `eee0ff78e` and tools `3b5bbb8`. Both independent standards and spec
reviews are clean. Scope is the frozen compatibility contract and its tests, plus the narrow
version/dependency guard reuse. Sources: ADR 0033, existing production C++ callbacks/CSV renderers,
legacy parser fixtures, and updated trace-observability, throughput-evidence and spec-to-toolchain
references. No new `dev-knowledge/specification/` interpretation is introduced.

## Ticket 11: controlled runtime and disk measurements

Status: complete (M4 performance portion). Implementation: `097c60239`; tools remain `09a382b`.
The [sealed experiment and report](../benchmarks/protobuf-trace/README.md) record all 48 cases,
all resolved inputs, commands, measurements, comparisons, build identities and provenance.
Original main `c7f3253ed3f26232702ab40f7991d5879a3794d0` / tools
`0fec3aedb7fe778b8282a5a1257a262a80d3029d` were independently archived and built; candidate
production main `98dc55430` / tools `09a382b` stayed unchanged throughout measurements.

### Acceptance evidence

- The bounded pilot selected a common x64 traffic-byte multiplier for the original 32-host Clos
  input, preserving tasks, topology, routes, phases, transport mappings and protocol parameters.
  Both builds have identical common 144 catalog defaults; resolved inputs and binary/library
  hashes were sealed before execution. All 48 case gates pass.
- Balanced/detailed each completed one warmup and five formal repetitions for original CSV,
  candidate CSV and PB, with rotated order. Twelve small/MPI/hybrid supporting runs also pass.
  Complete CSV views, record counts, both reports and canonical sets match in every block.
- Full-process collection wall time includes finalization/publication and excludes offline work.
  PB median collection improves 7.56%/10.24%, raw bytes fall 21.77%/22.16%; both observed PB ranges
  are below original CSV ranges. The balanced margin is only 18 ms, so conclusions stay limited
  to this five-run host experiment. Candidate CSV timing remains inconclusive; its bytes match.
- Negative evidence is explicit: PB direct analysis is 16.67x/19.10x slower; optional full export
  adds median 24.29/28.63 seconds. Small MPI/hybrid archives grow by 1,551 bytes. Support cases
  have one observation and do not establish speedups. This is not an end-to-end speedup claim.
- All CPU/RSS, phases/derived teardown gaps, raw inventories including schema/manifest and old
  rerouting files, per-family counts and pre-analysis whole-case sizes are retained. Logical file
  bytes are not physical disk traffic or fsync durability; MPI RSS is not aggregate rank memory.
- Two summary regression tests, timer success/nonzero/timeout probes, 20 documentation tests,
  Python compilation and whitespace checks pass. Both independent reviewers verified all 906
  archived files and SHA256 inventory, all 48 results and primary comparison arithmetic.
- Initial alias preparation and gate-harness failures remain recorded; neither altered formal
  inputs or caused a formal retry. All builds/tests/runs were serial. No formal row failed,
  timed out, skipped or remained pending. The 7.6 GiB raw/view package stays local; compact
  replay inputs and measurement evidence are tracked. Known broader example and pcap failures
  from ticket09 remain outside this benchmark and are not relabeled PASS.

### Review and knowledge sources

Root review compared main `98dc55430` / tools `09a382b`, preserving original producer/parser paths
and metric definitions. Both final independent reviews are clean. Earlier review corrections
cover timer polling, pilot bounds, missing reports/control, noisy summary classifications and
failed-measurement retention. Sources: the pre-registered validation contract, runtime parameter
catalog, existing sample cases, controlled-experiment-method and trace-observability references.
No protocol changes or new `dev-knowledge/specification/` interpretations were introduced.

## Ticket 12: usage, paired delivery and final acceptance

Status: complete (M4 complete; tickets01–12 delivered). Main implementation:
`0fad779a057eeb4f83be804439b2f382d037ba10`; paired tools:
`2e107ba4910c3ad3689ff87797982306f1c67e0a`. The main commit pins that exact gitlink.
Both repositories remain on their existing branches; this is a local delivery.

The [usage guide](../protobuf-trace-guide.md) covers dependency-free default CSV, optional native
build, runtime-catalog configuration, PB collection, direct statistics, complete/filtered export,
custom API analysis, partial recovery, historical archives and MPI/hybrid operation. Root and
Quick Start documents link it in both languages. The three relevant knowledge references and tools
README now link the supported boundaries and measured costs. No production/schema/API/preset change
was needed: the catalog already includes the format global separately from collection presets.

The [R01–R18 acceptance index](../protobuf-trace-acceptance.md) connects every requirement to
implementation, executable checks and evidence. The [final archive/index](../validation/protobuf-trace/20261101/index.json)
retains 51 evidence files, including exact commands, logs, build configuration, dependency matrix,
actual I/O fault ledgers and provenance. All 37 recorded command invocations return zero;
individual skipped configurations and historical failures remain distinguished below.

### Final validation

- Full release ON build with tests/MPI/MTP enabled passes. Six focused C++ suites pass: recorder,
  writer, lifecycle trace, runtime tools, parallel lifecycle and MPI dependency visibility.
- All integration tests run serially against the production runner: 22 total, 21 pass and one
  OFF-only capability test skips. Coverage includes all 18 families, original views/reports/
  canonical, four execution modes, exact cleanup, gate independence, zero-event ranks and twelve
  real I/O failures including worker threads. Linux/Open MPI 4.1.6 remains the validated launcher.
- All 151 tools tests, 19 no-site legacy tests and 41 OpenUSim helper/script/doc tests pass.
  Documentation checks pass again after the final reference updates.
- OFF configuration explicitly disables Protobuf package discovery; its full build and dependency
  inspection pass without linking Protobuf. Three C++ suites pass; six runner tests yield five
  passes and one ON-only skip. The OFF capability rejection preserves previous output. Exact ON
  configuration is then restored and another full build passes. No builds/tests overlap.
- The four supported Python/backend combinations each pass all nine historical tests: 5.29.5,
  6.33.5 and 7.35.1 upb, plus 7.35.1 pure Python. Unsupported 3.20.3 raises the expected PB
  dependency error while its two legacy checks pass. No historical fixtures are regenerated.
- Eleven guide commands pass using fresh case directories: full-catalog CSV/PB preparation,
  simulator runs and direct reports, full/filtered export, custom API JSON publication, complete
  recovery and recovery of a deliberately truncated copy with explicit partial output.
- The compiled descriptor remains byte-identical to the frozen v1 contract. No generated C++
  or Python bindings are tracked. New document links and whitespace checks pass.

### Review, limitations and completion boundary

Root review and independent Standards/Spec reviews compare the original main/tools baselines,
reusing the resolved per-ticket audits. Both independent final reviews are clean; the sealed
archive members/hashes, 37 command rows and paired gitlink were independently checked. Old
observation values, CSV encoders, bounded writer, metric formulas and lifecycle entry points remain
reused. Final callbacks precede trace finalization; MPI inventory/manifest/analysis completes before
communicator release. This final ticket only changes documentation, evidence and the tools gitlink.

All agreed feature deliverables are complete. This does **not** mean every repository test is green:
the missing `known.pcap` and broader Clos DAG local/MPI canonical mismatch remain historical FAILs,
with later cases of the latter suite unrun; they were not rerun or relabeled PASS. Concurrent
legacy Packet UID variation, no global event ordering, no payload CRC/run identity, and no fsync
or power-loss guarantee remain explicit. Ticket11 meets the bounded collection/space goal, while
its much slower PB offline analysis and larger tiny parallel archives remain negative results.

Knowledge Sources: ADR 0033, the single `.proto`, original production callback/writer/parser
boundaries, immutable history/support matrix, runtime parameter catalog and existing observability,
throughput and toolchain references. No new `dev-knowledge/specification/` protocol interpretation
is introduced, and no push, merge or external publication was performed.
