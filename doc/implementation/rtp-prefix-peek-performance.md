# RTP prefix observation without TP writeback

> Historical source evidence imported from `031950a32`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); benchmarks below were not rerun here.

The switch's RTP prefix observer again peeks at the transport header, reusing the original
baseline sequence. It removes/restores only LPH, network, IPv4 and UDP. The bounded fault
observer makes the same innermost change while retaining all existing CFG and length checks.

## Scope and reuse

Pre-change D: `7e78d98f7c2af58d575545c03f408c3df9f01b47` (production `70f6bb7e6`).
The continuous sequence comes from A (`b9da61208`), `UbSwitch::ParseURMAPacketHeader`, and
lives in the existing centralized `UbPacketFormat::ParseRtpPrefix` owner. Its ingress and
recovery callers are unchanged. `TryParseRtpPrefix` still restores each removed outer header
on rejection. No public signature, raw offset parser, Packet copy, protocol algorithm,
scheduler, credit or receive lifecycle changes were added. Terminal and full-body parsing
still use the unchanged consuming `RemovePrefix` / restoring `RestorePrefix` helpers.

Release disassembly confirms the ordinary observer changes from five `Packet::RemoveHeader`
and five `Packet::AddHeader` calls to four removes, one `Packet::PeekHeader`, and four adds.
The TP deserialization remains; its serialization and remove/add bookkeeping disappear.
This operation count is structural evidence, not a runtime percentage.

## Validation

Existing production DATA builder/decoder characterization now repeats both prefix observers
four times and verifies PSN, destination TPN, UID and full valid-packet byte preservation.
Existing ACK/NAK fault fixtures verify prefix opcode/status and valid-packet byte preservation;
every shorter prefix is rejected without changing packet length or identity. Existing queued
SACK/CETPH, CNP, routing and recovery tests continue to cover their production paths.

The initial added assertion that *truncated* packets retain every byte failed against unchanged
D. Existing `UdpHeader::Serialize` derives UDP length from the current buffer size, so restoring
UDP normalizes that field after truncation. The test was corrected to the actual rejection,
length and identity contract; complete valid packets still require exact bytes. No production
UDP behavior was changed to satisfy an invented oracle. The initial log is retained.

Executed serially, builds limited to `-j2`:

- `ninja -C cmake-cache -j2 unified-bus-test test-runner`, then
  `./build/utils/ns3.44-test-runner --test-name=unified-bus-wire-format --verbose`:
  corrected characterization PASS before production edits.
- `python3.12 ./ns3 build -j2`: PASS, all configured targets.
- `./build/utils/ns3.44-test-runner --test-name=unified-bus-<suite> --verbose`: PASS for
  wire-format, transport-retrans, transport-pipeline, congestion-control, routing,
  routing-modes, structured-routing, reliable-rerouting, switch-voq, flow-control and atomic
  (11/11 suites).
- `git diff --check`: PASS. Intentional rejection subprocess diagnostics are expected;
  existing unused-function warnings remain. Repository-wide QUICK and MPI/MTP were not run.

## Separate review

The implementing agent separately reviewed standards and scope against D and the reused A
block, following the repository's same-agent ownership rule. No standards or scope findings.
Outer header order, fault rejection branches, parser outputs, complete-packet ownership,
terminal receive, routing/trace/ACK/RTO/CC ordering and unchanged callers were checked.
Tests reuse existing production seams; no new packet or protocol oracle was introduced.

## Performance acceptance

Version names stay stable: A original baseline, C receive/CBFC optimization, D size-query
optimization; E is this cumulative prefix change. The user requested a fresh comparison.
New package: `scratch/20261022-rtp-prefix-performance/`. All four planned runs completed,
one full run each, serial CPU15, with the exact prior AllToAll input and identical baseline
non-UB DSOs. No old timings were substituted for fresh samples.

| Version | Wall seconds | CPU seconds | Peak RSS MiB | Wall versus A |
|---|---:|---:|---:|---:|
| A: original baseline | 802.82 | 794.89 | 170.64 | baseline |
| C: receive/CBFC | 823.95 | 815.75 | 170.74 | +2.632% |
| D: size queries | 822.40 | 814.12 | 170.93 | +2.439% |
| E: prefix Peek | 818.00 | 809.65 | 170.87 | +1.891% |

This round's D→E wall delta is -4.40 s (-0.535%); CPU delta is -4.47 s (-0.549%).
C→D wall delta is -1.55 s (-0.188%). E remains 15.18 s slower than A. The directional
improvement predictions match these observations; the low-confidence E<=A recovery hypothesis
does not. All rows remain visible, with E classified partially_matched across the two hypotheses.
Each variant completed all 4032 tasks with exactly equal integer start/end times and canonical
SHA-256 `c422174ecb290d9b82cf5db754488ab128a5bfd165a9dd752489e087fc626367`.

Compiler binary hashes match, and 397 common compile commands match after normalizing root
paths and the diagnostic-color flag. Initial preparation stopped before simulation because
non-TTY CMake regeneration omitted `-fdiagnostics-color=always`; that incomplete preparation
is retained locally. No code-generation option differs, and the benchmark runs all share the
same nine frozen A dependency DSOs. A/C have test targets disabled, D/E enabled, but no test
DSO is loaded by any measured simulator.

Every process used about 99% CPU/wall; no process swap was observed and each run had over
5.9 GiB available memory at its sampled minimum. These are single fixed-order samples, with no
independent full warmups or confidence interval. Small differences may include VM/desktop noise
and build-layout effects. This is not proof of a stable 0.535% gain or of TP writeback explaining
all remaining overhead. Full metrics, controls, predictions, resource observations and exact
commands are in the package's comparison.md, comparison.json and run-ledger.md.

## Evidence and knowledge sources

Local tracker, test/build logs, assembly, preparation script and review evidence:
`.scratch/rtp-prefix-peek/`. Old experiment packages and fixed A/C/D binaries are preserved.

Sources: AGENTS.md; doc/agents/implementation-workflow.md; CONTEXT.md; ADR0032;
A's switch parser; D's format and fault/switch callers; Packet::PeekHeader/RemoveHeader/
AddHeader and UdpHeader serialization; existing wire-format/routing/recovery fixtures.
No unavailable protocol PDF is represented as inspected evidence.

## Closeout

Implementation commit: `8497a4be183b335d583b97d46a1506fce0a86709` (measured E).
All 11 ticket-defined suites, configured build, compiled-call inspection, four full runs,
artifact identity/task parity checks and separate standards/spec/evidence review passed.
No additional samples were run. Production sources remained unchanged during measurement.
Commits are local; no push. Old packages and frozen A/C/D artifacts remain unchanged.
