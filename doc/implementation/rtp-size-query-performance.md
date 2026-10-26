# RTP packet-size query performance

> Historical source evidence imported from `031950a32`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); benchmarks below were not rerun here.

The packet-size query now borrows transaction fields directly instead of constructing an owning
`RtpData` description. Against fixed C, the ordinary WRITE query's paired median wall cost fell
16.18% in the bounded microbenchmark. This measures the query itself, not whole-simulation speed.

## Change and scope

Baseline production: `2e1c70c50c43c54b2d7a9639a5035ee438397fea` (C). The working branch started
at `d1eb3a967`, whose production sources are identical to C. The user selected item 2 of the code
analysis: owning description construction and transaction-field copying during length queries.

`UbTransportChannel::GetDataPacketSize` now passes payload bytes, the layout-selecting opcode,
response status, and `const UbTransactionFields&` to `UbPacketFormat::GetRtpDataSize`. The query
retains the existing Header/TA size calculation. `DataPlan` accepts the same narrow inputs and is
still shared with `EncodeRtpData`. A response uses its original request opcode; unknown rules
retain the existing empty-plan fallback. The IP-based network header size is fixed independently
of its fields, so querying a default header preserves the old result.

No transaction fields are copied by the query adapter. There is no new cached packet length or
hand-written size table. Scheduling frequency, credit checks, protocol state, actual packet
encoding, send-description ownership, switch observation, and terminal receive are unchanged.
The public `GetRtpDataSize` signature changes; its sole repository caller is migrated.

## Compiled structure

Existing C and optimized release objects were inspected with `nm -CS` and `objdump -drC`.
`GetDataPacketSize`'s main symbol shrank from `0x524` (1316) to `0x19` (25) bytes. Its optimized
body forwards arguments and tail-jumps to the format size function. The old `0x67` cold path is
also absent. The owning description's initialization, optional-field copying, vector-copy
branches and cleanup are gone from this adapter.

This is not a 98% runtime improvement: Header construction, rule selection and TA extension
sizing still run in the format function. Variable BE sizing still uses the existing codec's
temporary extension data; this change does not claim that all sizing allocations disappear.

## Correctness validation

The existing `UbRtpRuleDrivenHeaderLayoutTest` was extended with production query-versus-encoder
checks for BE widths 64/128/256/512/1024, READ_RESPONSE, ordinary ATOMIC_RESPONSE, and
ATOMIC_SYNC-dependent response layout. Repeated queries must leave the same next packet.
These assertions first passed against unchanged production code, alongside the fixture's existing
request layouts, frozen bytes, truncated-header rejection and GBN estimate checks.

Executed serially, with builds limited to `-j2`:

- Before migration: `ninja -C cmake-cache -j2 unified-bus-test test-runner`, then
  `./build/utils/ns3.44-test-runner --test-name=unified-bus-wire-format --verbose`: PASS.
- After migration: `python3.12 ./ns3 build -j2`: PASS for all configured targets.
- `./build/utils/ns3.44-test-runner --test-name=unified-bus-<suite> --verbose`: PASS for
  `wire-format`, `transaction-header-codecs`, `transaction-rules`, `transaction-extensions`,
  `atomic`, `transport-retrans`, `transport-pipeline`, `flow-control`, `switch-voq` (9/9 suites).
- `git diff --check`: PASS.

Intentional rejection subprocesses print fatal diagnostics while their enclosing tests pass.
Existing unused-function warnings were not changed. Repository-wide QUICK and MPI/MTP suites
were not run for this bounded ticket.

## Query microbenchmark

The same executable calls the real `UbTransportChannel::GetNextPacketSize` on one pending
segment. It neither builds nor sends a packet. Creation, initial query, warmup, output and
destruction are outside the measured loop. Each profile uses 100,000 warmup queries followed by
1,000,000 measured queries. Six processes run serially on CPU15 in C/D/D/C/C/D order, giving
three alternating pairs. D denotes the modified production sources.

The executable uses GCC13, `-O3 -DNDEBUG`, C++20 and no LTO. C and D transport compile flags
match after normalizing checkout paths. Each process checks accumulated query values and
unchanged segment progress; all 30 profile/sample rows match across versions.

The primary comparison shares the exact same nine baseline ns-3 dependency libraries and swaps
only `libns3.44-unified-bus.so`. All ten C library hashes match the original frozen C build-info.
An initial comparison loaded all libraries from each variant's existing build directory; those
dependency binaries differed. It is retained separately, and the shared-dependency comparison
below is the primary result. This control refinement was recorded before the second comparison.

| Query profile | C median wall ns/query | D median wall ns/query | Paired median wall change | Paired median CPU change |
|---|---:|---:|---:|---:|
| WRITE, 1024-byte payload | 35.09 | 29.27 | -16.18% | -16.17% |
| WRITE_WITH_BE, 1024-byte payload | 58.62 | 45.26 | -22.63% | -21.86% |
| WRITE_WITH_NOTIFY, 1024-byte payload | 39.74 | 34.06 | -14.30% | -14.29% |
| READ_RESPONSE, 1024-byte payload | 31.70 | 28.22 | -10.99% | -10.99% |
| ATOMIC_SYNC response, 8-byte payload | 37.26 | 35.13 | -5.41% | -5.41% |

Changes are medians of per-pair D/C ratios, not ratios of the two independently computed medians.
Every measured pair improved. Ordinary WRITE wall ratios were 0.8382, 0.8611 and 0.8297
(13.9–17.0% lower query cost). The initial dataset also showed lower cost in every pair; its
ordinary WRITE paired change was -16.13%.

These are short, hot-cache query measurements (three samples per variant), not a timing guarantee
or a model of scheduler memory access. No whole-simulation profile or timing was collected, so
the result cannot establish how much of C's earlier difference from A is recovered. The original
AllToAll experiment and its interrupted/cancelled rows remain unchanged.

## Evidence and separate review

Local tracker and raw artifacts are intentionally untracked under `.scratch/rtp-size-query/`:

- `design.md`, `tickets.md`, `implementation.md`, `issues/01-size-query.md`;
- `characterization-*.log`, `build.log`, `test-results.json`, per-suite logs;
- `C-size-query.asm`, `D-size-query.asm`, `structure.json`;
- `benchmark.cc`, `benchmark-build-command.json`, `run-benchmark.py`;
- primary `shared-dependencies/benchmark-manifest.json`, `measurements.jsonl`,
  `benchmark-summary.json`, per-process stdout/stderr and ldd snapshots;
- initial measurements and original driver retained in the parent evidence directory.

The implementing agent separately reviewed standards and scope against pre-change source.
Rule branches, response opcode selection, header-size sources, reference lifetime and all
callers were checked. No undeclared protocol/state/ordering change or duplicated rule was found.
Measured library identities, results, ratios and evidence paths were also checked.

## Knowledge Sources

AGENTS.md, doc/agents/implementation-workflow.md, CONTEXT.md; ADRs 0021, 0026, 0031 and 0032;
the fixed C transport/format/TA-codec sources; existing production wire-format fixture;
doc/implementation/packet-receive-performance-05.md and its frozen C build-info.
No unavailable dev-knowledge specification PDF was treated as inspected evidence.

## Closeout

Implementation commit: `70f6bb7e6`. D in the measurement tables is this commit's production
source. Source and loaded-library hashes match the measured artifacts; this closeout adds only
documentation. Correctness, compiled-structure inspection, bounded measurement and separate
review are complete. Commits remain local; no push or continuation of the old experiment occurred.
