# Trace configuration query migration onto next

Destination base: `0b723262be10eb507d284d00f127ce114b22cd97`.
Branch: `feat/packet-header-encapsulation`.
Source branch: `refactor/packet-header-encapsulation`.

The user approved one combined local commit containing:

- `60bc173d4d3addfff7ff23ee5711d52b47b763d2` — direct trace configuration reads and tests.
- `eec15a832f28a023d5ace7627cf37440277ec677` — acceptance record and corrected test diagnostic.

The production/test delta is the exact original patch; stable patch IDs match. No conflicts or
production adaptations were needed. The current branch's open-trace-sink registry is retained.
All five trace/TP debug query functions read their existing UbUtils-owned GlobalValue objects,
including the four debug filters. Each call reads the current value; no boolean cache is added.
Category/master behavior, debug filtering, time-window boundaries and emitted CSV bytes remain
unchanged. As in the source commit, a naked first gate call now initializes the singleton;
the normal case runner already does so before loading configuration.

## Fresh validation

All commands ran serially, with build parallelism limited to two:

```sh
python3.12 ./ns3 build -j2 ub-quick-example
python3.12 ./ns3 configure --enable-modules=unified-bus --disable-examples --enable-tests --disable-mpi --disable-mtp --disable-werror -d release -G Ninja
python3.12 ./ns3 build -j2
./build/utils/ns3.44-test-runner --test-name=unified-bus-runtime-tools --verbose
./build/utils/ns3.44-test-runner --test-name=unified-bus-trace-writer --verbose
./build/utils/ns3.44-test-runner --test-name=unified-bus --verbose
git diff --check
```

Both the performance-target build and final full configured release build passed.
Focused acceptance: **26 runtime-tools, 3 trace-writer and 293 UnifiedBus QUICK cases PASS**.
The test runner loads the same UB DSO bytes frozen for the treatment performance measurement.
The original runtime-update test covers repeated flag changes, master/category combinations,
independent TP debug, live node/TP/time filters, inclusive time boundaries, two simulator runs
in one process and exact debug CSV bytes. Its diagnostic correctly attributes the final false
query to simulator time resetting, rather than to Destroy clearing the retained trace path.

A separate review against the destination base and original source patch found no actionable
production/test defects. The review checked initialization, current-value reads, short-circuit
order, filters, trace cleanup and retained next-branch behavior. Disassembly confirms named
lookups in all five original gates and direct GetValue calls without named lookups in all five
migrated gates. No protocol algorithms, timers, headers, defaults or trace schemas changed.

Local build/test/review evidence: `.scratch/trace-query-next-port/`.
Historical source-branch acceptance is retained in `trace-query-performance.md`; its timings,
test counts and local artifact paths are not current-branch measurements.

## Before/after performance

User-approved comparison: existing 64-host / 8-leaf / 8-spine workload, 4032 RTP URMA_WRITE
all-to-all tasks, eight phases and 19,267,584 bytes per pair. Before and after each run once,
serially in that order, without warmup, profiler or automatic retries.

Five frozen inputs are byte-identical. Both performance binaries use release/O3/NDEBUG,
HeapScheduler, CPU 15, seed/run 1 and minimal task trace; tests/assert/log/MPI/MTP/LTO and
automatic trace parsing are disabled. All 401 compilation commands and 72 build settings
match, as does the compiler hash. The executable is identical; only the UB DSO changes.
Both versions load the same nine frozen non-UB DSOs and system-library hashes.
Builds, tests and input copying are outside measured time. Test builds do not overlap runs.

Package: `scratch/20261026-trace-query-next-performance/`.
The plan, matrix, exact argv/environment, script/source/binary/input hashes and checkpoint
policy were frozen before execution. Raw GNU time, approximately 50-second resource snapshots
and all integer task/source/start/end records are retained for independent reconstruction.

Both planned runs completed successfully with exit 0:

| Version | Wall seconds | User seconds | System seconds | CPU seconds | Peak RSS KiB |
|---|---:|---:|---:|---:|---:|
| Before | 705.19 | 704.43 | 0.25 | 704.68 | 120056 |
| After | 613.53 | 612.86 | 0.24 | 613.10 | 120132 |

The treatment reduced this run's wall time by **91.66 seconds (13.00%)** and CPU time by
**91.58 seconds (13.00%)**. Wall speedup is 1.1494x; peak RSS increased by 76 KiB (0.063%).
The preregistered directional prediction is `matched`. No repeat, retry or profiler was used.

All 4032 tasks completed in each run. Independent reconstruction from raw task CSVs confirms
identical task IDs, source nodes and integer-picosecond start/end times. Their canonical SHA256 is
`c422174ecb290d9b82cf5db754488ab128a5bfd165a9dd752489e087fc626367`;
the latest completion is 49,220,668,200 ps. The historical task hash also matches, but the
comparison uses the fresh before run as its reference.

Independent analysis verified 263 manifest/input/library/output hashes and cross-checked raw
GNU time fields. Both runs used one thread on CPU 15 with zero process swap; major page faults
were 1 before and 0 after. Resource snapshots are periodic, not continuous. Full metrics and
environment observations are retained in `comparison.json`; raw process metrics are in each
case's `resources.txt`. See the package's `report.md` and `run-ledger.md` for all matrix rows.

The frozen source hashes still match the final production/test files after validation and
measurement. Only documentation changed during performance execution.

## Evidence boundaries

Wall/CPU/RSS measure host simulation cost, while task timestamps measure simulated behavior.
One pair cannot establish stable speedup, variance or confidence intervals; fixed ordering,
CPU frequency, caches and other host processes remain potential sources of variation.
Task-level equality is distinct from full per-packet byte equivalence. Trace regression tests
separately validate runtime configuration behavior and exact emitted debug CSV bytes.

## Knowledge sources

- `AGENTS.md` and `doc/agents/implementation-workflow.md`: migration boundary and serial validation.
- `.agents/skills/openusim-references/trace-observability.md`: host trace overhead versus network behavior.
- `.agents/skills/openusim-references/controlled-experiment-method.md`: fixed controls, preregistered
  prediction, checkpoint policy and preservation of failed or negative outcomes.
- `src/core/model/global-value.cc`, `src/core/model/singleton.h` and the existing UbUtils/runner
  implementation: current-value reads and initialization/lifecycle semantics.

This implementation-only optimization adds no UB wire semantics requiring a specification change.
