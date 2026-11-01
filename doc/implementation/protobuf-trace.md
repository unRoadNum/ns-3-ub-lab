# Optional Protobuf trace implementation evidence

The accepted specification is implemented serially on `codex/trace-optimization`.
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
