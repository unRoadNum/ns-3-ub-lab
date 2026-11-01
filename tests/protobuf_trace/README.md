# Protobuf trace integration checks

These tests use an already-built `build/scratch/ns3.44-ub-quick-example`. Enable tests and
`NS3_UB_PROTOBUF_TRACE` when configuring; the parallel tests additionally require MPI and MTP.
Builds and test invocations must run serially. Inputs are copied from tracked sample files into
isolated directories; `UB_TRACE_PARALLEL_FIXTURES` can retain evidence in a new directory.

```sh
python3.12 -m unittest discover -s tests/protobuf_trace -p test_parallel.py -v
mpicxx -std=c++20 -shared -fPIC tests/protobuf_trace/io_fault_preload.cc -ldl -o /tmp/ub-trace-io-fault.so
UB_TRACE_FAULT_LIBRARY=/tmp/ub-trace-io-fault.so python3.12 -m unittest discover -s tests/protobuf_trace -p test_parallel_failures.py -v
```

The fault fixture is Linux/Open MPI specific. It intercepts actual file operations and records
rank, PID and TID; production code has no test failure switches. MPI launches disable core binding
so hybrid workers can run on separate cores. Each subprocess has a 30-second watchdog and a process
group cleanup path. A watchdog, missed injection, surviving simulator process, successful manifest
or automatic analysis after a raw trace failure is a test failure.

Normal four-mode comparison duplicates the existing two-node case so every hybrid rank owns two
local partitions. Existing phase dependencies order the two task injections for strict byte
comparison, including Packet UIDs. Concurrent independent tasks have run-dependent legacy UIDs
even across CSV-only repetitions. The worker failure matrix separately uses four concurrent copied
pairs and 1 MiB tasks, enough to force writes before finalization. It requires actual non-main-thread
I/O failure in local MTP and on both hybrid ranks. Neither test changes protocol/scheduler behavior
or sorts/normalizes output fields.

Production comparisons require the full raw file set and bytes, both existing reports and the
complete nonempty canonical set. Separate cases cover a zero-event rank and automatic analysis
once/disabled/failing. The C++ `unified-bus-protobuf-trace` suite covers same-basename rank isolation
and shared-schema disagreement; `UB_PROTOBUF_RANK_OUTPUT` optionally retains its runlog directory.

## Serial performance experiment

`benchmark.py` prepares an explicit experiment package and measures only its manifest. It does
not build a binary or alter simulator sources. Prepare an independent `git archive` of main
`c7f3253ed3f26232702ab40f7991d5879a3794d0` plus tools
`0fec3aedb7fe778b8282a5a1257a262a80d3029d`, configure it with the same Release/GCC/Ninja,
MPI/MTP/tests settings as the candidate, and build `ub-quick-example` serially. Enable optional
Protobuf only in the candidate. The benchmark records executable/library/config hashes.

```sh
python3.12 tests/protobuf_trace/benchmark.py prepare --stage pilot \
  --package scratch/NEW-pilot --baseline /absolute/baseline-source
python3.12 tests/protobuf_trace/benchmark.py run --package scratch/NEW-pilot
```

The pilot tries the existing 32-host Clos workload at byte multipliers 1, 8 and 64, stopping
at the first one-second run phase, with a 256 MiB raw-output limit. It records the selected
scale separately; pilot results never enter formal statistics. The frozen ticket11 pilot
selected 64. A formal package must explicitly choose that scale and a prepared two-pair,
phase-ordered MPI reference case (see the parallel fixture above):

```sh
python3.12 tests/protobuf_trace/benchmark.py prepare --stage formal --scale 64 \
  --package scratch/NEW-formal --baseline /absolute/baseline-source \
  --parallel-source /absolute/ordered-two-pair-case
python3.12 tests/protobuf_trace/benchmark.py run --package scratch/NEW-formal
python3.12 tests/protobuf_trace/summarize_benchmark.py scratch/NEW-formal
```

Each primary balanced/detailed block has one warmup and five measured repetitions for original
CSV, candidate CSV and PB, with rotated treatment order. Small minimal/balanced and MPI/hybrid
blocks are supporting observations only. Collection wall time covers launch through exit;
separate runner phase lines never replace this boundary. CPU/RSS, offline report time, PB export
time, raw bytes including schema/manifest and legacy rerouting files, complete CSV view hashes,
record counts, reports and canonical hashes are retained in each case. Parallel view comparison
maps rank-directory basenames to the old flat CSV names and rejects collisions; record bytes
and in-file order are never normalized. Report both favorable and unfavorable results.

Preparation refuses existing directories; execution refuses prior attempts and modified input or
build hashes. All commands run serially. Performance mismatch continues the planned matrix;
content mismatch, process failure/timeout or disk/resource limits stop it with evidence preserved.
The helper keeps a source snapshot per invocation. Do not rebuild during a prepared experiment.

The [recorded experiment](../../doc/benchmarks/protobuf-trace/README.md) includes all 48 rows,
the sealed plan, inputs, measurements, content hashes and limitations. Summarizer regression checks:
`python3.12 -m unittest discover -s tests/protobuf_trace -p test_benchmark_summary.py -v`.
