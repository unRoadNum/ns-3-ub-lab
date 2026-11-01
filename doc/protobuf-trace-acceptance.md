# Protobuf trace v1 acceptance index

Scope: the optional trace encoding, reader/API/export/recovery, all 18 raw families, runner
integration, historical compatibility and measured collection costs. CSV remains the default.
The [usage guide](protobuf-trace-guide.md), [format](trace-runlog-format.md#optional-protobuf-trace-frozen-v1),
[202-field registry](protobuf-trace-fields.md) and [ADR 0033](adr/0033-add-optional-protobuf-trace-output.md)
describe the delivered contract. This index preserves both verified coverage and broader limitations.

## Requirement-to-evidence map

| Requirement | Delivered boundary | Evidence / executable check |
| --- | --- | --- |
| R01 Optional dependency, default CSV | CMake OFF; lazy Python import | Final OFF full build with Protobuf discovery disabled, `ldd`, 19 no-site legacy tests; ticket01 original CSV comparison |
| R02 Explicit capability and preflight | `UB_TRACE_FORMAT`, native toolchain probe, validation before cleanup | ON/OFF `test_runner.py`; configure probe and C++ runtime-tools suite |
| R03 Same fields, precision, presence and order | Typed callbacks, archived descriptor, old CSV views | Full 18-family integration tests, immutable history records/views, 48 benchmark view/count/report/canonical comparisons |
| R04 No CSV-first producer or automatic duplicate | Typed recorder terminals; direct statistics | Root source review and production tests asserting no raw CSV in PB runlog |
| R05 Existing task/throughput formulas | Shared task extractors and port accumulator | Tools task/throughput tests, production reports and frozen report bytes |
| R06 Complete or filtered readable export | CASE/file selection, integer ps interval and global quota | Recovery/export tests, selected-suffix corruption and zero-match cases, guide examples |
| R07 Stable Python records and validation state | `trace_analysis.api`, typed errors | All-family shared-record tests and standalone custom-analysis example |
| R08 Historical archives | Archived descriptor, explicit 1/1 support table | Four supported Python/backend combinations; source-free export/recovery/parse tests |
| R09 Complete / unchecked / partial distinction | Reader state, framing/footer/manifest checks | Reader/recovery corruption matrix; early break/close/validate_remaining tests |
| R10 Explicit contiguous prefix recovery | `open_recovery_trace` / `recover_trace` | First-error tests, no resynchronization, fatal precondition/I/O cases, damaged-copy guide check |
| R11 Bounded concurrent recording | Existing writer owner budgets/FD LRU, epoch handles | C++ writer/recorder/lifecycle suites and production MTP/hybrid |
| R12 Rank isolation and one analysis | Shared schema, rank directories/inventories, root publication | Four-mode production checks, zero rank, one/disabled/failed analysis |
| R13 Exact stream/rank set | Manifest, header/footer ownership and inventory | MPI archive and historical missing/extra/duplicate/path checks |
| R14 I/O failure stops collection | Failure latch; no successful footer/manifest retry | Recorder failure tests and 12 actual Linux/Open MPI I/O injections, including workers |
| R15 Existing outputs and staged publication | Preflight, two-report rollback, directory export | `test_statistics_publish`, recovery export failure tests and runner cleanup checks |
| R16 All raw families, unchanged other artifacts | IDs 1–18; rerouting raw moved only in PB | All callback/production fixtures, occupancy summary/canonical checks, field registry |
| R17 One editable schema and frozen versions | Main `.proto`; generated archived contract | 177-file historical inventory, 202 fields/two enums audited in ticket10, generated-binding audit |
| R18 Measured time/space with identical observations | Original CSV / candidate CSV / PB controlled matrix | [48-case benchmark](benchmarks/protobuf-trace/README.md), raw metadata included and full-process timing |

Tickets 01–11 have separate implementation and closeout commits documented in
[implementation evidence](implementation/protobuf-trace.md). Historical inputs live in tools
[`testdata/protobuf/schema-1-container-1`](../scratch/ns-3-ub-tools/testdata/protobuf/schema-1-container-1/)
and must never be regenerated to make a test pass. Benchmark inputs, all measured values, complete
view/report/canonical hashes and environment are committed in the compact experiment package;
large raw benchmark files remain local, as disclosed there.

## Final integration checks

Ticket12 uses the existing production fixtures and error seams. All commands execute serially;
there is no new protocol oracle and no normalization of bytes to obtain a passing result.

| Check | Result |
| --- | --- |
| Full release build, PB ON, tests/MPI/MTP ON | PASS |
| C++ recorder, writer, lifecycle-trace, runtime-tools, parallel-lifecycle, MPI dependency | Six suites PASS |
| All `tests/protobuf_trace/test_*.py` with actual I/O preload | 22 tests: 21 PASS, one OFF-only capability check SKIP |
| Tools trace readers, reports/publication, recovery, history and CLI | 151 PASS |
| Legacy API/parsers under Python `-S` | 19 PASS |
| OpenUSim run helpers/scripts and documentation | 41 PASS |
| Full release build, PB OFF with package discovery disabled | PASS; no Protobuf dynamic dependency |
| OFF C++ writer/lifecycle/runtime suites and runner preflight | Three suites PASS; six runner tests: five PASS, one ON-only check SKIP |
| Restore PB ON and full build | PASS |
| Python 5.29.5 / 6.33.5 / 7.35.1 upb and 7.35.1 pure Python | Nine historical tests PASS in each combination |
| Unsupported Python protobuf 3.20.3 | PB explicitly rejected; two legacy tests PASS |
| Guide examples | CSV/PB full catalog configs, runs/reports, full/filtered export, custom API and complete/partial recovery PASS |
| Frozen descriptor / generated bindings / relative links | Descriptor byte-identical; no generated bindings tracked; new guide/index links resolve |
| Independent Standards and Spec reviews against original baseline | Both clean; prior findings resolved in their owning tickets |

The exact commands, selected versions, exit codes and logs are retained in
`.scratch/protobuf-trace/evidence/12/`. The [compact evidence archive](validation/protobuf-trace/20261101/evidence.tar.gz)
and [SHA256/command index](validation/protobuf-trace/20261101/index.json) preserve final logs and
ledgers. Paired commit IDs are recorded in the ticket12 closeout; raw fixtures remain local or
in the fixed history package. OFF-only/ON-only skips are exercised in the opposite build; they
are not reported as individual passing tests in the skipped configuration.
Reproduction commands for production integration and fault injection are in
[`tests/protobuf_trace/README.md`](../tests/protobuf_trace/README.md); tool tests and isolated
runtime setup are documented in the tools historical README.

## Interpretation and unresolved broader checks

The two primary five-repeat workloads meet the pre-registered collection-time/raw-space criterion.
This is a host-cost result: it does not change simulated network throughput. Direct PB analysis is
16.67–19.10x slower than the original CSV analysis in this experiment, optional full export costs
additional time, and tiny MPI/hybrid archives are larger. Support cases have one observation;
candidate CSV timing ranges overlap the original. No universal or end-to-end speedup is claimed.

The following are **not PASS** and were not rerun in ticket12 because this final ticket changes
documentation only, with no changes to the affected behavior:

- The repository-wide ticket01 run had 181 passing suites and one `pcap-file` failure because
  `src/network/test/known.pcap` is absent in both the checkout and original baseline tree.
- The broader ticket09 `unified-bus-examples` run passed 32 cases before a Clos DAG local/MPI
  canonical mismatch: task 12/14 completion times exchange 2653/2658 ns. An isolated pre-09 runner
  against current unchanged protocol libraries reproduces it; that is not a whole-source baseline.
  The later cases in that wider suite remain unrun. The targeted parallel trace matrix passes.
- Concurrent independent tasks can assign different legacy global Packet UIDs between runs,
  including CSV-versus-CSV. Strict cross-mode views use predeclared phase-ordered task inputs;
  they do not remove or sort UID fields. Separate worker-failure cases remain concurrent.

No payload CRC, run identity, fsync/power-loss guarantee, global inter-rank event order or universal
MPI-launcher failure guarantee is added. Runtime completion manifests do not prove task completion.
Generated bindings are build artifacts; the archived descriptor and frozen schema contract are
intentional versioned data. This delivery is local and does not imply a push, merge or publication.
