# Remove four redundant operations from RTP hot paths

> Historical source evidence imported from `031950a32`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); benchmarks below were not rerun here.

Cumulative G starts from F HEAD `e8ecafb9ea050401d64835069c9a505c4ceec9b8` and implements
all four static findings authorized by the user:

1. `ModifyLink` borrows `const Ptr<Packet>&`, removing its extra Packet Ref/Unref in CBFC
   ingress/egress and switch metadata updates. Header removal, callback and restoration stay ordered.
2. `RtpResponse` borrows its received prefix for synchronous ACK encoding, removing construction
   and copying of five temporary Header objects. The encoder's necessary mutable TP copy remains.
3. `RtpData` borrows normalized transaction fields from the existing descriptor, avoiding the
   temporary owning fields copy. Descriptor and queued/retransmission ownership are unchanged.
4. Terminal `DecodeFullTaExtensions` uses a loop without restore recursion or unused byte counts.
   MA and generic extension decoding are minimally extracted from the old active implementation
   and shared with the observer. The observer retains reverse restoration, including later errors.

Both descriptions require an initialized reference and must not outlive the borrowed input.
All repository constructors are migrated; the SACK test owns its observed prefix independently.
No callback retains these descriptions. The CBFC modifiers never reassign their packet handle.
Wire format, normalized fields, partial consumption/error policy, credit algorithms, ACK/RTO,
congestion callbacks, buffering, timers and tags are unchanged. CTP shares the terminal TA codec
and is explicitly included in acceptance. Control-credit and ACK receive secondary costs are excluded.

## Preservation

Before production edits, the complete F package, local tracker/logs and F report were archived to
`.scratch/performance-archives/20261023-F-preserved.tar.gz` (40942712 bytes, 208 members).
SHA256 `dd6b3f8c0dc50e65eaa479f075aa969e8d01fc0e1ea8b4c164f08add6d7ab991`.
48 existing manifest hashes and every archived file's bytes were checked against originals.
A/C/D/E's earlier complete archive and all original packages remain unchanged. Large raw evidence
and archives remain local rather than committed to Git.

## Validation and review

Existing `UbFullTaDecodeBoundsTest` now also checks exact observer restoration and parity of
structural error/header/consumed bytes for every truncation of five BE widths, complete units,
and four invalid widths. Fixtures use existing production Header primitives and decoders.
Shared helper extraction passed this suite before connecting the consuming loop.

Executed serially, build parallelism at most two:

- `ninja -C cmake-cache -j2 unified-bus-test test-runner`: extraction build PASS.
- `./build/utils/ns3.44-test-runner --suite=unified-bus-transaction-header-codecs --verbose`:
  extraction characterization PASS.
- `python3.12 ./ns3 build -j2`: configured full build PASS; final formatting-only codec rebuild PASS.
- `./build/utils/ns3.44-test-runner --suite=unified-bus-<suite> --verbose`: 17/17 PASS:
  wire-format, transaction-header-codecs, transaction-rules, transaction-extensions, transaction-urma,
  transport-retrans, transport-pipeline, transport-ooo-regression, congestion-control, atomic,
  flow-control, routing, reliable-rerouting, ctp-transaction, ctp-lifecycle, ctp-input, ctp-endpoint.
- `git diff --check`: PASS. No repository-wide QUICK or MPI/MTP claim.

Separate inline standards/spec review against F found no defects. All in-scope lifetimes,
error branches, mutation order, restoration paths and existing production seams were inspected.
Release symbol sizes F -> G: CBFC attach 480 -> 442 bytes, credit restore 1035 -> 987,
DATA builder 2626 -> 1410, ACK builder 1843 -> 1067. The consumer now contains its loop directly;
its wrapper size is not comparable to F's wrapper plus recursive helper. Disassembly confirms
removal of the extra CBFC Packet ownership and intermediate owning descriptions. Symbol sizes
are compiled-code evidence, not proportional runtime speedups.

Logs, batch maps, review and disassembly: `.scratch/rtp-four-point/`.
Knowledge sources: AGENTS.md, `doc/agents/implementation-workflow.md`, existing packet-format/TA
codec implementation and production wire-format/flow-control/CTP fixtures. No external protocol
specification is claimed as newly inspected.

## Frozen performance plan

One new G run in `scratch/20261023-rtp-four-point-performance`; A/C/D/E/F remain historical
references. Same five input files, 64-host Clos, RTP WRITE AllToAll4032 tasks, CPU15, seed/run1,
release code-generation flags and nine baseline non-UB DSOs. No warmup, repeats or historical reruns.
Predict G wall and CPU < F; lower-confidence G <= A. Exact4032 task integer times must match F/A.
Keep flat/slower results without retry. One combined historical sample cannot isolate the four
individual contributions or establish stable speedup. Full plan/manifest and evidence in the package.

## Measured result and closeout

Implementation commit: `5a268d45166d0cc23dc8e2d6dcbbed00eae8492c`. Only G was newly measured; all earlier samples are historical.

| Version | Wall seconds | CPU seconds | Peak RSS KiB | Wall versus A |
|---|---:|---:|---:|---:|
| A | 802.82 | 794.89 | 174732 | +0.000% |
| C | 823.95 | 815.75 | 174836 | +2.632% |
| D | 822.40 | 814.12 | 175032 | +2.439% |
| E | 818.00 | 809.65 | 174972 | +1.891% |
| F | 816.88 | 808.74 | 173544 | +1.751% |
| G | 813.67 | 805.52 | 171572 | +1.351% |

G versus F: wall -3.21 s (-0.393%), CPU -3.22 s (-0.398%), peak RSS -1972 KiB (-1.136%).
G versus original A: wall +10.85 s (+1.351%), CPU +10.63 s (+1.337%).
This sample shows a small combined improvement over F, but does not recover baseline performance.
The G<F directional hypothesis matches; G<=A does not. Row classification: partially_matched.
All four changes are combined, so their individual contributions are not identified. n=1 with
historical controls cannot establish stable gains or exclude host/frequency/build-layout noise.

Every version has4032 starts/completions and exact equality of task/source/integer start/end records.
Canonical SHA256 `c422174ecb290d9b82cf5db754488ab128a5bfd165a9dd752489e087fc626367`;
maximum task completion49220668200ps. This is task-level parity rather than a full-wire proof.
G CPU/wall 98.998%, peak RSS 167.55MiB; process swap0,
minimum sampled available memory 5761MiB, load1 range [1.47, 3.98].
Host swap-in/out page deltas 2477/0; process major faults 1.

548 common F/G compile commands match after root/diagnostic-color normalization. Compiler binary,
five frozen input hashes, nine non-UB baseline DSOs and system libraries match. One successful
G run, no retry/skipped/failed case or extra simulation. Production source stayed unchanged
during measurement. Post-run verification checked563 manifest/artifact hashes, both archives,
all six raw GNU-time records, frozen executable/dependencies and all4032 canonical task records.
Historical result copies are byte-identical to their originals. Standards/spec/evidence findings empty.

Ticket complete: F archive, four changes, full configured build, 17/17 suites, one G measurement,
exact task parity, reviewed comparison and preserved artifacts. All commits are local; no push.
Full Chinese comparison: `scratch/20261023-rtp-four-point-performance/comparison.md`.
