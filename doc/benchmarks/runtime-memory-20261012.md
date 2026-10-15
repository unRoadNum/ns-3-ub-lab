# Runtime and memory optimizations

The changes reduce connection-search work, sequence-window storage, and trace-file eviction
work. They preserve the packet model, event scheduling, simulated time, public interfaces and
trace output for valid inputs. Integration base: `89b96eb8` (GitCode main, 2026-10-12).

See [runtime build options and qualification results](runtime-options-20261015.md)
for the existing MTP/LTO controls and the subsequent event-wrapper evaluation.

## Changes and applicable workloads

- Connection lookup uses the existing peer/priority index and the canonical node-pair range in
  the runner's ordered connection map. Candidate order and port/wildcard filtering are unchanged.
  This primarily reduces task activation/setup cost. Long packet-processing runs with few
  connections should see little benefit.
- Sliding sequence windows store one bit per circular slot instead of a complete 64-bit sequence.
  Consumed slots are cleared before reuse. Storage for the window payload changes from `8*W`
  bytes to `8*ceil(W/64)` bytes; object/vector overhead remains. Whole-process RSS reduction
  depends on how much memory the workload allocates to these windows. Reset, Resize, sorted
  enumeration and existing unsigned range-overflow behavior remain unchanged.
- Trace eviction scans only currently open sinks. The new ordered index is maintained under the
  existing file mutex at open, close and teardown. It preserves lexical tie ordering, active-write
  exclusions, append/header behavior and the descriptor cap. It helps workloads with many sinks
  and repeated descriptor eviction; it is irrelevant when tracing is disabled.
- Duplicate local TPN bindings now abort in Release before overwriting connection views or
  appending index entries. Reserved TPN materialization remains supported. Duplicate binding
  already violated the debug uniqueness invariant; it could previously corrupt Release indexes.

These changes do not replace the event engine or batch simulated events. Trace teardown retains
its existing requirement that writers have stopped.

## Validation method

Host: `hw-server`, Ubuntu 24.04, GCC 13.3, 16 logical CPUs, 60 GiB RAM. Builds use four jobs;
all test suites and simulations run sequentially. Both comparison variants enable MPI and MTP,
use Release optimization, and disable runtime logging/assertions. Every variant snapshot contains
its executable and all ns-3 shared libraries; the harness verifies their resolved library paths.

```sh
python3 ./ns3 configure --build-profile=release --enable-modules=unified-bus \
  --enable-tests --disable-examples --filter-module-examples-and-tests=unified-bus \
  --enable-mpi --enable-mtp --disable-asserts --disable-logs \
  --disable-precompiled-headers --disable-werror -G Ninja
python3 ./ns3 build -j4
python3 ./test.py --no-build --jobs=1 --fullness=QUICK
```

The new tests exercise bitmap word boundaries (63/64/65 slots), slot reuse, Resize/Reset,
unsigned sequence limits, ordered traffic lookup, real connection retirement, duplicate binding,
and trace reopen across eviction and teardown. Baseline runtime-tools and trace-writer pass;
the new duplicate-binding assertion fails on baseline Release as intended.

Simulation comparisons require all tasks to complete. They compare complete per-node TaskTrace
files byte for byte and canonical task events for every MPI rank. Each parallel mode is compared
against its own baseline with the same partition, seed and timing settings. Performance results
use three repetitions per variant and include process startup and input loading.

The minimal MPI fixture has one node per rank. The additional 32-host dependency DAG
exercises multiple nodes per rank. These correctness runs do not establish parallel scalability. The 16K case is sparse (one 4 KiB
transfer per host); results do not establish dense 16K performance.

## Evidence locations

Current validation artifacts, commands, matrices, snapshots and raw traces are retained at:

- Remote: `/home/xingyitao/runs/ns3-ub-next-main89-20261012/`
- Local experiment package: `network-simulation-agent/experiments/ns3-ub-next-20261012/`

The experiment package references the retained pilot input cases under
`/home/xingyitao/runs/ns3-ub-pilot-20261012/cases/`. They are not distributed with this document.
The earlier 216-run pilot measured separate optimization arms on an earlier source revision;
its speedups are not substituted for the integration results below.

## Integration results

Full configured Release build passed. QUICK suites: **49/50 passed**. The remaining failure is
`unified-bus-examples`, specifically the existing assertion that local and MPI canonical DAG
outputs match each other. The unoptimized `89b96eb8` baseline reproduces the same assertion with identical
Actual/Limit contents. Cross-mode equivalence remains an existing unresolved test failure.

All **58 completed functional and same-mode comparison runs passed**: five functional cases
(Write, Read, shared resource, UBX concurrent traffic and fork/join dependencies), plus eight
execution-mode groups repeated three times per variant. These include MTP with two/four threads,
two-rank MPI, hybrid execution, and the 32-host DAG from the cross-mode regression fixture.
Full TaskTrace and per-rank canonical bytes match within each configured mode, including
baseline repeatability. Thus observed task timestamps, FCT and makespan differences are zero
for these runs. The independent code reviews found no remaining Standards or Spec blocker. A separate
artifact audit checked all 2,080 task instances, 990 paired TaskTrace files, 41 paired canonical
files, repeatability, input equality and all 696 ns-3 library-resolution records for these runs.

All **30 scale runs passed**, bringing the integration total to **88 runs and 325,408 task
executions**. The 271,124 task-instance comparisons have a maximum FCT difference of **0 ps**;
makespan differences are also zero. Each case completed its declared task count. A separate scale
audit verified the original CSV task records, 64,896 paired TaskTrace files, 15 paired canonical
files, all 360 library-resolution records and direct byte equality of the six deployed source
files with the reviewed source archive.

Scale cases use RTP, CBFC, a 4,096-byte payload MTU, task traces enabled, packet traces disabled,
and congestion control/retransmission disabled. Measurements are from a shared host; unrelated
jobs were active (one-minute load at run start ranged from 8.24 to 9.21). They are paired
same-host observations, not dedicated-machine throughput guarantees.

| Workload | Baseline seconds, median [range] | Optimized seconds, median [range] | Speedup | FCT / makespan difference |
| --- | ---: | ---: | ---: | ---: |
| 128 hosts × 1 peer × 4 KiB (128 tasks) | 0.377 [0.373, 0.378] | 0.375 [0.375, 0.377] | 1.01× | 0 / 0 |
| 4,096 hosts × 1 peer × 4 KiB (4,096 tasks) | 3.772 [3.653, 3.882] | 2.204 [2.203, 2.209] | 1.71× | 0 / 0 |
| 16,384 hosts × 1 peer × 4 KiB (16,384 tasks) | 70.375 [67.842, 70.387] | 10.119 [9.967, 10.148] | 6.96× | 0 / 0 |
| 512 hosts × 64 peers × 4 KiB (32,768 tasks) | 135.484 [134.105, 135.902] | 15.815 [15.752, 15.849] | 8.57× | 0 / 0 |
| 512 hosts × 1 peer × 1 MiB (512 tasks) | 10.833 [10.434, 10.841] | 10.651 [10.551, 10.735] | 1.02× | 0 / 0 |

| Workload | Baseline peak RSS, MiB | Optimized peak RSS, MiB | Reduction |
| --- | ---: | ---: | ---: |
| 128 hosts × 1 peer × 4 KiB (128 tasks) | 37.8 | 34.3 | 9.30% |
| 4,096 hosts × 1 peer × 4 KiB (4,096 tasks) | 393.7 | 270.6 | 31.27% |
| 16,384 hosts × 1 peer × 4 KiB (16,384 tasks) | 1519.1 | 1015.6 | 33.15% |
| 512 hosts × 64 peers × 4 KiB (32,768 tasks) | 1582.5 | 516.7 | 67.35% |
| 512 hosts × 1 peer × 1 MiB (512 tasks) | 137.5 | 121.6 | 11.61% |

The approximately 1.01× and 1.02× results do not establish a meaningful runtime improvement.
The 33.15% reduction applies to
the measured sparse 16K workload, not every 16K topology or traffic pattern. RSS values above
are medians of process peaks, not the bitmap allocation size alone.

### Long-transfer scope and interpretation

The long-transfer case has **512 hosts, one peer and one 1 MiB task per host**: 512 tasks
and 512 MiB of application payload. At a 4 KiB payload MTU, each task requires 256 data
packets, or 131,072 data packets in total, excluding control packets. This is a sparse
512-host case; no 16K-host long-transfer result is established here.

The combined optimizations reduce median wall-clock time from 10.833 to 10.651 seconds
(1.02×), with overlapping observed timing ranges. Peak RSS falls from 137.5 to 121.6 MiB
(11.61%). The implementation suggests the following explanation for the small timing benefit:

- Connection indexes reduce setup and task-activation searches. With one peer per host,
  candidate sets are small; sending more bytes on an existing connection does not
  proportionally increase connection setup work. Activation savings may also apply later
  in a run when new tasks become eligible, so they are not exclusively startup savings.
- Packed windows reduce connection-state storage. A longer transfer does not require a
  proportionally larger configured window, and lower RSS does not guarantee faster execution.
- The trace index reduces searches during open-file eviction. Packet traces are disabled
  in this experiment, so additional data packets do not directly create per-packet trace
  output or a proportional increase in eviction work.

Every data packet still requires scheduling, queue/link handling and protocol processing.
The changes do not remove those operations. As their share of total runtime increases,
savings in setup and lookup work contribute less to end-to-end speedup. For illustration,
eliminating a component that occupies 2% of runtime would yield only about 1.02× overall.
This is an illustration, not a measured phase breakdown: these runs did not profile the
individual runtime components or isolate each optimization's contribution.

The 6.96× sparse-16K result and this 1.02× result differ in both host count and task size;
their difference cannot be attributed to transfer length alone. A controlled follow-up
should vary task size at fixed topology, host/peer counts and configuration, and profile
event dispatch, packet allocation and protocol processing before choosing further
long-transfer optimizations.

## Reproducing the retained integration package

From the remote artifact directory (the scripts use only Python's standard library):

```sh
python3 run_compare.py --select correctness --repetitions 1 --results rerun-correctness
python3 run_compare.py --matrix parallel-matrix.json --repetitions 3 --results rerun-parallel
python3 run_compare.py --select scale --repetitions 3 --results rerun-scale
```

`main89-baseline.sh`, `main89-optimized.sh`, the source archives and the exact input cases record
build and preparation commands. `final-evidence.json` contains aggregate counts and measurements;
`correctness-results/`, `parallel-results/` and `scale-results/` retain per-run commands, exit
codes, load, library resolution, task records, timing, RSS, canonical files and original traces.
The performance pipeline completed with exit code 0; the full-suite exit code is 1 for the
baseline-reproduced cross-mode example assertion described above.
