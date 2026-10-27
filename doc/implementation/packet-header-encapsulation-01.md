# Packet header encapsulation 01: RTP DATA

> Historical source evidence imported from `7d569d914`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

Status: completed. Implementation: `a47da1db`. Pre-refactor source:
`b9da61208aeb44975ee4177879d6f454599e1a0b`. This document is the separate closeout commit.

`UbPacketFormat::RtpData` now supplies DATA encoding and size calculation through one TA layout
selection. `ub-packet-format-rtp.cc` owns the RTP header chain and complete-packet prefix/base/
extension parsing. `ub-packet-format-control.cc` owns the shared ordinary LPH prepend operation.
The existing TA codec restores decoded extension Header objects synchronously when parsing;
its consuming API remains available to not-yet-migrated carriers. No Packet snapshot or payload
view is stored in parsed values. Explicit payload consumption preserves the transport's original
payload-length tracing and payload retention. Initial send, GBN and selective retry still share
`BuildRtpDataPacket` and the existing retransmission descriptor.

Transport retains field preparation, salt, congestion callbacks, sequence expansion, outstanding
request lookup and completion. Switch/fault prefix observation and port UDP/IPv4 helpers reuse
the format implementation. The remaining family adapters contain no duplicate layout rules and
are scheduled for subsequent tickets. Header bit encoding, TA rules, retransmission and protocol
algorithms were not changed. No runtime performance improvement is claimed.

## Baseline evidence

Local evidence root: `.scratch/packet-header-encapsulation/execution/` (intentionally untracked).
The 01 task brief contains the Batch Reuse Map, actual commands, source/input hashes and review.
All 27 union acceptance suites passed before production changes. The six agreed scenarios ran
from copied inputs using the original runner, an optional capture wrapper, and a repeated capture.
The wrapper calls the same `RunUbCaseRunner` and subscribes to existing `TraComEventNotify` sources.
It never decodes or mutates packets or changes the link implementation. Seed and run are both 1.
Every generated protocol artifact matches between original and captured runs; complete wire files
match between captures. Console timestamps, paths and wall-clock durations are separate metadata.

| Original scenario | Transmitted packet records | Repeat comparison |
| --- | ---: | --- |
| 2nodes_single-tp | 3456 | exact |
| non_first_tp_packet_loss_markpsn | 38 | exact |
| 2nodes_atomic_ctp | 208 | exact |
| 2nodes_ldst-cfg7 | 128 | exact |
| 2nodes_single-tp_cbfc-credit-small | 9716 | exact |
| 2nodes_reliable-rerouting | 13438 | exact |

Twelve relevant existing fixture suites were additionally run twice with the optional test-only
`UB_WIRE_EVIDENCE` sink. Six actually emit port records (congestion-control, ctp-transaction,
ldst-cfg, target-execution, transaction-extensions and transaction-urma), all byte-identical across
repeats. Non-transmitting fixtures retain their own field/byte assertions; no wire capture is
claimed for them. The initial uninstrumented objects supplied behavior evidence only; fixture
recompilation preceded these captures. All original case input hashes remain unchanged.

## Validation and review

Configuration: release, unified-bus plus dependencies, tests ON, examples/MPI/MTP OFF, Ninja.
Full configured builds passed with `python3.12 ./ns3 build -j 2`; builds/tests were serial.
Final acceptance used `python3.12 ./ns3 run --no-build 'test-runner --test-name=NAME --verbose'`:

- `unified-bus-wire-format`: PASS, including restored bytes, stable parsed values, repeated size
  query, short GBN tail and untouched non-RTP control-frame classification.
- `unified-bus-transaction-header-codecs`: PASS.
- `unified-bus-transaction-rules`: PASS.
- `unified-bus-transport-pipeline`: PASS.
- `unified-bus-transaction-urma`: PASS.
- `unified-bus-transport-retrans`: PASS.
- `unified-bus-target-execution`: PASS.

Two intermediate test compilations failed on unparenthesized equality expressions inside the
ns-3 assertion macro. Their logs remain recorded. The cause was identified, expressions corrected,
and the corrected build and all required tests passed. Independent root-agent review also corrected
the introduced fault observer to reject non-RTP CFG before ordinary-LPH removal, with a regression
assertion in the existing fixture. Both standards and specification review have no open findings.
`git diff --check` passed. Cross-scene migration comparisons remain due at tickets 03 and 07;
repository-wide `test.py` remains due at 07. No unexecuted check is reported as passing.

## Knowledge Sources

- Approved local design, tickets and issue 01: scope and fixed acceptance boundaries.
- `CONTEXT.md`, ADRs 0030/0031: terminology, request-dependent layouts and shared full TA codec.
- ADRs 0023/0029: untouched LDST and original-packet recovery boundaries.
- Pre-refactor active transport, port, switch, fault, datalink and TA codec implementations.
- `dev-knowledge/specification/` is absent in this worktree; no unavailable specification PDF was
  claimed as inspected, and this refactor does not correct protocol serialization.
