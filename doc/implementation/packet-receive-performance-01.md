# RTP terminal receive consumption

> Historical source evidence imported from `d1eb3a967`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

Ticket 01 implements the approved receive-performance spec R1/R2/R5 and A1–A4.
Pre-refactor source: `7d569d914b64040644de8e378d94a5c2143b4f1d` (B).

`ParseReceivedDataPacket` consumes the existing RTP prefix and full TA base, retains the original
owner request lookup and Atomic response rule selection, then calls `DecodeFullTaExtensions` on
the current packet front. Existing explicit-payload copies, PacketTags, PSN expansion and trace
lengths remain at their original business stages. Rejection leaves already removed headers consumed.

ACK/NAK/SACK/CNP share the old response reader with the observation API. Only terminal callers
disable restoration. CETPH/SAETPH/ATAH ordering, malformed SAETPH handling and CNP early return
are preserved. Complete-packet observation continues restoring headers. Obsolete final RTP
`Consume*Headers` wrappers were removed. No send-format or protocol algorithm changed.

## Reuse and validation

The original nine-file unfinished diff was preserved byte-for-byte under
`.scratch/packet-receive-performance/preserved-start-20261022/`, with SHA256 and per-ticket patches.
Future LDST/CTP patches were excluded from this ticket. The existing response body was extracted
unchanged first; the original wire-format suite passed before terminal callers were connected.
New assertions at the existing production-builder/receiver fixture failed on the old restoring
path. The final fixture also checks remaining payload size, UID, business PacketTag and ByteTag.

The ordinary WRITE receive path changes from 13 RemoveHeader, 13 AddHeader, 2 PeekHeader and
one RemoveAtStart to 7 RemoveHeader and one PeekHeader. This counts terminal parsing only,
excluding switch observation and required payload copies; it is structural evidence, not a timing result.

2026-10-22: `python3.12 ./ns3 build -j2` PASS (all configured targets).
Sequential `python3.12 ./ns3 run --no-build 'test-runner --test-name=unified-bus-<suite> --verbose'`
PASS for: wire-format, transaction-header-codecs, transaction-rules, rtp-resolution,
transport-retrans, transport-pipeline, congestion-control, transaction-extensions, atomic,
transport-ooo-regression and modulo-sequence-regression (11/11).
Raw commands and logs: `.scratch/packet-receive-performance/commands.jsonl` and `evidence/01/`.

## Separate review

Compared with B independently after implementation: null/rejection branches, owner lookup,
header/tag order, payload ownership, trace/callback/timer ordering, ACK/RTO/CC and unchanged CTP
callers. No standards or spec findings. All ticket runtime acceptance passed; no unexplained protocol difference.

## Knowledge Sources

Approved `.scratch/packet-receive-performance/design.md` and ticket 01; CONTEXT.md;
ADRs 0023/0029/0030/0031/0032; B's active format, TA codec and transport paths; existing
production fixtures and frozen wire assertions. `dev-knowledge/specification/` is unavailable in
this worktree, so no protocol PDF is cited as inspected.

## Closeout

Implementation commit: `633a6f1c774d3d206b3b51a9d3c46a8ecde76b0f`. Ticket 01 complete. Separate review and all
11 acceptance suites passed; LDST/CTP and CBFC remain for their following tickets.
