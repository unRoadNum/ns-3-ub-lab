# Send packet format and complete-message receive validation

Status: complete. Implementation commit: `e941806f`.
This document records ticket02 closeout; Prefetch ticket03 follows separately.
Baseline: `2a28408b`; follows ticket01 implementation `0cbff1af` and closeout `2a28408b`.
Local specification: `.scratch/send-prefetch-fix/design.md` section B, ticket02.

Send and Send_with_immediate carry OFSTETAH. The existing packet descriptor supplies
per-packet byte offset, opcode and fields to size estimation, new transmission and both
retransmission strategies. Nonfinal Immediate message packets use ordinary Send without
IMMETAH; the final packet carries the Immediate value. Offset encoding converts aligned
byte offsets to 24-bit KiB units. Decoded byte offsets use 64 bits so the entire wire field
survives validation, including malformed values beyond the uint32 message size API.

Send Immediate token/length fields normalize and serialize to zero, and inbound nonzero
values are ignored. CTP emits a zero offset and ignores the inbound value. Write Immediate
keeps its effective token and length fields.

The existing assembly map validates Send only after transport PSNs are delivered in order.
It checks peer/requester/TASSN identity, offset, payload bound, full nonfinal Send packets and
nonempty split tails. A malformed message releases accumulated content and keeps a discard
marker until its tail. Existing Send/discard state is associated before classifying the next
packet's opcode, preventing combined source-TP/opcode corruption from creating a new request.
The final valid packet supplies opcode and Immediate before common target execution.
No new reliability algorithm, timeout, error response or ownership ledger is introduced.

## Validation

Commands and raw outputs are retained locally under
`.scratch/send-prefetch-fix/execution/02/`, with JSON command/exit status alongside each log.
Full configured release build uses `python3.12 ./ns3 build -j 2`.
Each suite runs sequentially with
`python3.12 ./ns3 run --no-build 'test-runner --test-name=NAME --verbose'`.

Ticket suites: transaction-rules, transaction-header-codecs, wire-format, target-execution,
transport-retrans, ctp-transaction (each prefixed `unified-bus-`). All six suites passed. Final build: `review-fix-build.log` (exit 0).
Final affected suites: `final-wire-format.log`, `final-target-execution.log`,
`final-transport-retrans.log`; unaffected suites: corresponding `accepted-*.log`.

- Existing direct TP/TPG size matrix covers 0, 1, 4095, 4096, 4097, 65536, 65537 and
  131072 bytes for both Send opcodes. Packet evidence records opcode, offset, payload,
  wire size and Immediate presence. Target execution and completion remain exactly once.
- The existing format fixture verifies actual Send TA bytes against independent literals;
  Send is 16 bytes and final Immediate is 32 bytes with optional UDETAH/TVETAH disabled
  (both include required MTETAH). All non-Send literals retain their previous expectations.
  Production size estimates are compared with both new and retransmitted packets.
- Codec checks cover offsets 0, 4096, 4294963200 and the maximum 24-bit KiB value;
  unaligned/over-width values fail without truncation. Extreme message geometry also
  checks the actual final packet's decoded offset and length without 4 GiB transmission.
- Both carriers serialize nonzero local reserved-field inputs as zero. Fault observers
  then alter those reserved wire bytes to nonzero values; the real receiver ignores them
  and preserves Immediate_Data. CTP padding remains excluded from payload counts.
- GBN and Selective each lose a middle packet of 8193-byte Send/Immediate messages.
  All retransmitted TA/payload bytes match their original PSN, reordered delivery completes
  once, and final Immediate arrives. Existing ACK/timeout/recovery regressions also run.
- Malformed messages cover wrong first/subsequent offsets, changed TASSN/requester/peer,
  early Immediate, short nonfinal data, empty split tail, changed opcode and combined
  source-TP/opcode changes. They produce no target execution or TA response; the next
  independent message succeeds. Existing parser-prefix truncation and missing-tail
  disposal tests cover structural failure and explicit cleanup boundaries.

The initial red tests reproduced missing offsets, repeated Immediate headers and malformed
message execution. Review identified a combined-field bypass; an additional red regression
reproduced both retained extra state and an incorrect Write execution before its fix.
A former Send Immediate message-length assertion was updated from 32 to its reserved zero;
Write Immediate's corresponding assertion remains 32.

## Knowledge Sources

- UB Base Specification 2.1.0 Chinese Table 7-2, §§7.2.7, 7.4.3.1–7.4.3.2 and Appendix B.2
  Note 1: required header order, KiB offset field, final Immediate and reserved semantics.
  PDFs are in `/home/luosichen/workspace/UB-DOC/`; this checkout has no `dev-knowledge` directory.
- [ADR0033](../adr/0033-preserve-send-message-boundaries-and-wire-format.md): accepted mapping,
  malformed-message boundary and intentionally changed Send bytes.
- [Ticket01 evidence](send-prefetch-01.md): preserved complete-message and zero-length behavior.

## Review and closeout evidence

Separate root review compared the descriptor, field normalization, inbound ownership and
cleanup branches with the baseline. Two independent read-only reviews completed. The
Standards review's combined identity/opcode bypass was reproduced, fixed and re-reviewed;
the Spec review's estimator evidence gap was closed by extending the existing fixture.
Both follow-up reviews found their reported issue resolved. All 11 malformed input variants
pass. The existing wire-format death test intentionally prints an abort from its child;
the suite and runner exit successfully. `git diff --check` passed. No push or PR was made.
