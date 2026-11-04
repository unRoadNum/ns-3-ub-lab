# Byte-exact parse regression against next

All 12 fresh runs and eight comparisons passed. Every comparison checks the complete
production parse output file set and streams its original bytes directly. No record sorting,
number rounding or line-ending conversion is applied. All 16 report-file pairs match.

The simulator revisions are candidate `4f053ef9fc8b14ff723ce1dc1d2db90b32440774` and freshly
fetched GitCode next `3d84745b20dd5ebbc63bb278bf7b30475176cb99`. Their matching tools are
`a8eb060794baa92c5b42fabe728b2c2303bedd83` and `0fec3aedb7fe778b8282a5a1257a262a80d3029d`.
Both production binaries and their ns-3/Protobuf libraries were independently built and frozen.
No prior simulation or parse output was reused.

| Block | Next control | Current treatments | Result |
| --- | --- | --- | --- |
| Two-node bidirectional Write/Read, four tasks | CSV | CSV, Protobuf 1/1, batched Protobuf 3/3 | Three comparisons matched |
| 32-host Clos pod-to-pod, eight tasks | CSV | CSV, Protobuf 1/1, batched Protobuf 3/3 | Three comparisons matched |
| 64-host all-to-all, Packet | CSV | Batched Protobuf 3/3 | Matched |
| 64-host all-to-all, Packet+Port+Queue | CSV | Batched Protobuf 3/3 | Matched |

The 64-host reference uses eight leaf and eight spine switches, on-demand TP and 4032 RTP
URMA_WRITE tasks of 3853517 bytes. Each block fixes physical input bytes, shared full resolved
model attributes, PriorityQueueScheduler, seed10/run1 and one rank/thread. Runtime catalogs
have identical shared defaults; only `UB_TRACE_FORMAT` and `UB_TRACE_BATCH_DEVELOPMENT` are
new keys in the candidate.

`task_statistics.csv` and `throughput.csv` match in filenames, headers, row order, numeric text
and every original byte. All canonical artifacts are nonempty and match their block control.
Each 64-host case has 4032 task rows. Packet has zero port rows; the full profile has 512.
The full PB parser validates 656 streams and 262879684 raw records, and publishes reports
of 361900 and 22874 bytes. All 464 sealed input/build/tool/driver files were verified unchanged
after execution. No case failed, was skipped or was retried.

The comparison self-test accepts identical bytes and rejects eight negative controls covering
byte mutation, line endings, numeric formatting, truncation, row order, missing/extra files and
an empty control. The reusable production driver and invocation examples are in
[tests/protobuf_trace](../../../../tests/protobuf_trace/README.md#byte-exact-parse-regression-against-next).

[Source pins](source-pins.json), [ordered report inventories and comparison results](comparisons.json),
[run ledger](run-ledger.md) and [final integrity](final-integrity.json) preserve compact evidence.
Full local raw, frozen binaries/tools, exact command manifest, runtime queries and per-case logs
remain under `scratch/20261103-next-parse-regression/`.

This evidence is limited to the registered serial production parse outputs. It does not establish
parallel-mode equivalence, raw-encoding byte identity or performance improvement. Batched tracing
remains behind its existing development opt-in; this regression does not promote its default.

## Validation

- `python3.12 tests/protobuf_trace/next_parse_regression.py self-test`: PASS.
- `python3.12 tests/protobuf_trace/next_parse_regression.py run --package scratch/20261103-next-parse-regression`:
  PASS, 12 runs / eight comparisons / 16 file pairs.
- Full merge build and test checks are recorded in the merge validation notes below.

## Knowledge Sources

- `.agents/skills/openusim-references/trace-observability.md`: distinguishes trace collection
  controls from simulated behavior and retains the 3/3 development boundary.
- `doc/protobuf-trace-acceptance.md`: preserves the existing production report contract and
  identifies previously recorded broader test limitations.
- `dev-knowledge/specification/`: defines the protocol baseline; this regression changes no
  protocol algorithms and asserts production report compatibility only.

## Merge validation

The full configured release build passed: `python3.12 ./ns3 build -j2`.
`python3.12 ./test.py --no-build --jobs=1` completed 185 suites: 183 passed, two failed.
The failures match the existing broader limitations recorded in
[the acceptance index](../../../protobuf-trace-acceptance.md#interpretation-and-unresolved-broader-checks):

- `pcap-file`: `src/network/test/known.pcap` is missing in both the next baseline tree and candidate.
- `unified-bus-examples`: local/MPI Clos DAG canonical completion times for tasks 12/14 exchange
  2653/2658 ns, matching the previously documented symptom. Later cases in that suite remain unrun.

All trace native suites passed. These broader failures are retained explicitly, and the full suite
is not reported PASS. The strict serial parse regression above remains fully passed.
[Merge validation details](merge-validation.json) and [the build/test log and XML archive](validation-evidence.tar.gz)
retain the fresh evidence and each original file hash.
Source/document whitespace checks pass after excluding archived `.patch` evidence, whose literal
context-line bytes are preserved.
