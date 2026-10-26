# Decode terminal RTP DATA into its final receive context

> Historical source evidence imported from `031950a32`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); benchmarks below were not rerun here.

The terminal receiver consumed each header once but then copied the decoded result from a local
`RtpDataBase` into five prefix headers and a transaction header in `ReceivedDataPacketContext`.
It also copied temporary MA and normalized transaction fields into that context. The context now
owns the existing `RtpDataBase`, and both consuming decode calls write their final storage directly.

## Preservation and scope

Pre-change E HEAD: `b03174bc587f781769fb759952c6f0ebd73ac0eb`.
A/C/D/E results, runtime binaries, input files, traces, manifests, comparison, implementation/test
logs and the prior tracked report were archived before source changes:

- `.scratch/performance-archives/20261023-A-C-D-E-preserved.tar.gz` (205863275 bytes).
- SHA256 `1fb6cdbcd6260b179ae2b66d75f88a4fc3157c5731eeef9929a24d5989cf12e4`.
- 340 existing manifest/artifact hashes verified, 539 archive members, all archived file bytes
  checked against their sources. The original package remains unchanged. This is a local archive;
  large raw evidence is not added to Git. Its verification record is alongside the archive.

New cumulative version F retains the existing `ConsumeRtpDataBase`, `DecodeFullTaBase` and
`DecodeFullTaExtensions` implementations. The owner still resolves the extension layout between
base and extension consumption, including outstanding Atomic_sync request lookup. For responses,
`base.transaction.response` retains the complete ATAH, `isResponse` marks its presence, and the same
four setters populate the request-shaped common view. Downstream reads use that same final storage.

The decode-only context has a changed member layout; every repository caller, including the old
ROI write-counter example, is migrated. All callers construct a fresh context per packet, now
explicit in the comment. Failure output is not consumed. Buffered inbound persistent ownership
copies, explicit payload ownership, callbacks, traces, ACK/RTO/window/CC and common parsers are
unchanged. This does not attempt to remove every copy in the entire receive pipeline.

Release symbol inspection shows `ParseReceivedDataPacket` shrinks from 2956 to 1574 bytes;
`RecvDataPacket` changes from 2855 to 2867 bytes. The temporary header constructors/destructors
and `UbTransactionFields` copy assignment disappear from the parser. These are compiled-code
observations, not a prediction that whole-simulation runtime improves in the same proportion.

## Validation

The existing production wire-format fixture gained checks for full response common fields and
terminal request opcode/PSN/presence. It passed on unchanged E production before the implementation.
Existing complete ATAH status/info/SV checks, extension presence/value checks, frozen TA bytes,
truncated-header rejection, UID and packet/byte-tag checks remain in the same fixture.

Commands execute serially, maximum build parallelism `-j2`:

- `ninja -C cmake-cache -j2 test-runner` and
  `./build/utils/ns3.44-test-runner --suite=unified-bus-wire-format`: characterization PASS.
- `python3.12 ./ns3 build -j2`: configured full build PASS after migrating the two member reads
  in the existing ROI write-counter example. Initial compile failure retained in build.log;
  corrected build in build-repaired.log. Existing unused warnings remain.
- `./build/utils/ns3.44-test-runner --suite=unified-bus-<suite> --verbose`: PASS for
  wire-format, transaction-header-codecs, transaction-rules, transaction-extensions, transaction-urma,
  transport-retrans, transport-pipeline, transport-ooo-regression, congestion-control, atomic,
  flow-control, routing and reliable-rerouting (13/13). Intentional rejection subprocess fatal
  messages are expected. Repository-wide QUICK and MPI/MTP were not run.
- `git diff --check`: PASS.

## Review and evidence

Separate standards and spec review by the implementing agent against E found no defects. Checked
all old branches, owner lookup, packet consumption, field defaults, tags, callbacks and durable
buffer copies, and searched the whole repository for the changed decode-only seam. No parallel
parser, packet oracle or new protocol algorithm was introduced.

Local tracker and logs: `.scratch/rtp-receive-direct/`. Knowledge sources: AGENTS.md,
`doc/agents/implementation-workflow.md`, CONTEXT.md, ADR0032, the existing RTP consuming parser,
TA codec and production wire-format fixture. No external protocol document is claimed as inspected.

## Performance plan

Only F was measured once in `scratch/20261023-rtp-receive-direct-performance/`; previous
A/C/D/E samples are preserved historical references. The same five frozen inputs, CPU15,
seed/run1, release code-generation flags and nine baseline non-UB ns-3 DSOs are used.
Task-level acceptance requires all 4032 integer start/end times to match historical E exactly.
Prediction before execution: F faster than E; lower-confidence F at or below A. Slower/flat results
are retained without retries. This n=1 historical comparison cannot establish a stable effect or
separate all temporal/VM/build-layout effects from the code change.


## Measured result and closeout

Implementation commit: `c36a52b0556a30e577d3f1450fe2bae47ccee82f`.
All numbers below are one sample per version; only F is newly measured in this request.

| Version | Source | Wall seconds | CPU seconds | Peak RSS KiB | Wall versus A |
|---|---|---:|---:|---:|---:|
| A original baseline | historical | 802.82 | 794.89 | 174732 | baseline |
| C receive/CBFC | historical | 823.95 | 815.75 | 174836 | +2.632% |
| D size queries | historical | 822.40 | 814.12 | 175032 | +2.439% |
| E prefix Peek | historical | 818.00 | 809.65 | 174972 | +1.891% |
| F direct terminal decode | new | 816.88 | 808.74 | 173544 | +1.751% |

F versus E: wall -1.12 s (-0.137%), CPU -0.91 s (-0.112%). F versus C: wall -7.07 s
(-0.858%); versus D -5.52 s (-0.671%). F remains 14.06 s (+1.751%) slower than original A.
The new sample shows only a very small end-to-end difference from E, despite the removed
intermediate result construction/copy. It does not establish a stable gain from this change.
The directional F<E prediction matches the sample; the F<=A recovery hypothesis does not.
F is partially_matched across those two pre-registered hypotheses.

Every version has exactly 4032 starts/completions and identical canonical integer task/source/
start/end records. SHA256 `c422174ecb290d9b82cf5db754488ab128a5bfd165a9dd752489e087fc626367`;
maximum task completion 49220668200 ps. F CPU/wall 99.004%, peak RSS 169.48 MiB, process swaps 0,
minimum sampled available memory 6243 MiB, load1 range 1.55–3.11. Host swap-in/out pages changed
739/0; one process major page fault. These observations do not isolate frequency/VM/layout noise.

548 common E/F compile commands match after root/diagnostic-color normalization; compiler binary,
nine shared non-UB ns-3 DSOs and system libraries match historical E exactly. Full source/build,
input, executable, loaded-library, commands, original timestamps and trace evidence are recorded
in the new package. Post-run independent raw GNU-time/arithmetic review and all original/new
artifact, manifest, runtime and archive checks passed. The historical evidence copies are byte
identical to the preserved originals. No retries, skipped/failed runs or extra simulations.

The ticket is complete: archive, implementation, configured build, 13/13 suites, one F run,
exact task parity and separate standards/spec/evidence review. Source stayed unchanged during
measurement. Commits are local, with no push. The original A/C/D/E package remains untouched.
