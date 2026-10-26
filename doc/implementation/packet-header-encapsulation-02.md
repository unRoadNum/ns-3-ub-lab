# Packet header encapsulation 02: RTP responses

> Historical source evidence imported from `7d569d914`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

Status: completed. Implementation: `9f38e090`. Pre-refactor source: `4a50a2d3`.
This document is the separate closeout commit.

ACK/NAK/SACK encoding, restoring parsing and pure size calculation now live in UbPacketFormat.
The switch and RecvTpAck migrated together to a complete-packet boundary. Inherited TPH overrides,
UDP/NTH values, reversed IPv4 addresses, ATAH fields and CETPH-before-SAETPH order are preserved.
Transport retains sequence expansion, errors, ACK/RTO, queues, congestion callbacks and completion.
Explicit consumption preserves downstream payload lengths and trace order. CNP's prefix remains
compatible with its original extension handling, pending ticket 03. Parsed values hold no Packet.

## Validation and review

Evidence: `.scratch/packet-header-encapsulation/execution/02/` contains the pre-edit Batch Reuse Map,
baseline, focused/acceptance commands and logs, full build logs, and independent review.
`python3.12 ./ns3 build -j 2` passed after migration and after final fixture assertions.
Baseline and final acceptance all passed with
`python3.12 ./ns3 run --no-build 'test-runner --test-name=NAME --verbose'`:

- `unified-bus-wire-format`
- `unified-bus-transport-retrans`
- `unified-bus-transport-ooo-regression`
- `unified-bus-modulo-sequence-regression`
- `unified-bus-retrans-cc-regression`

Existing selective-response fixtures additionally prove complete-packet parsing restores bytes,
actual SACK size agrees with the format description, and malformed SAETPH leaves sender state
unchanged. Existing field/order and reserved-opcode checks remain. Independent standards/spec
review compared old branches and errors, inherited fields, header consumption and every RecvTpAck
caller. No open findings; `git diff --check` passed. No scenario milestone comparison was due here;
the two RTP scenarios and available frozen fixture bytes are due in 03. No performance claim.

## Knowledge Sources

Approved design/tickets/issue 02, CONTEXT.md and ADRs 0030/0031 define the unchanged boundaries.
The pre-refactor active transport/switch code and existing response fixtures supply behavioral
sources. `dev-knowledge/specification/` remains absent; no unavailable PDF was claimed as inspected.
