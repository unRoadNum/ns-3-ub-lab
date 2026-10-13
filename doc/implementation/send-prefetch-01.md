# Send message boundaries and zero-length requests

Status: complete. Implementation commit: `0cbff1af`.
This document records the ticket closeout; tickets 02 and 03 remain separate work.
Baseline: `7d569d914b64040644de8e378d94a5c2143b4f1d`.
Local specification: `.scratch/send-prefetch-fix/design.md`, section A; ticket 01.

One RTP Send or Send_with_immediate WQE must reserve one transaction segment and TASSN,
resolve one TP generation, and execute once at the target after receiving the entire message.
The generic 64 KiB transaction threshold does not split a Send message. Transport packets
continue to carry at most 4096 payload bytes. CTP accepts up to 4096 payload bytes and
rejects larger submissions before allocating transaction state. Both carriers send a real
request for a zero-length message and await its transaction response.

The agreed test boundaries are existing WQE submission, transaction rules, production
packet encoding/decoding, the common target executor, and lifecycle/transport observations.
Packet builders, response matching, ACK/retransmission algorithms, and abstract target
execution remain the existing production paths. No RQE/CQE or functional memory model is added.

Ticket 02 owns the mandatory Send offset header, final-packet Immediate opcode/fields, and
malformed-message validation. Ticket 01 does not claim those wire corrections are implemented.

## Validation

The worktree initially had no build/cache. The ticket-defined release configuration enables
unified-bus and its dependency modules plus tests, with examples/MPI/MTP disabled. Build and
test processes ran sequentially with two compiler jobs. Full configured build passed
(`python3.12 ./ns3 build -j 2`); the final incremental build also passed.

Required suites: `unified-bus-transaction-rules`, `unified-bus-target-execution`,
`unified-bus-transaction-urma`, `unified-bus-ctp-transaction`, `unified-bus-rtp-resolution`,
and `unified-bus-jetty-inflight`.

## Knowledge Sources

- UB Base Specification 2.1.0, Chinese §§7.4.3.1–7.4.3.2 (printed pp. 268–270),
  §7.2.5 and §6.7.1.1.1: single-message transaction boundary and zero-payload packet contract.
  Source PDFs are in `/home/luosichen/workspace/UB-DOC/`; no `dev-knowledge` directory
  exists in this checkout. The ordinary Send single-segment wording is explicit in Chinese;
  English explicitly states that limit for Send_with_immediate by reference to Send.
- [ADR 0033](../adr/0033-preserve-send-message-boundaries-and-wire-format.md): accepted
  simulator mapping and intentionally changed Send behavior.
- [ADR 0024](../adr/0024-unify-target-transaction-execution.md): common target execution seam.


## Executed evidence

All six required suites passed on the final ticket code. Each ran with
`python3.12 ./ns3 run --no-build 'test-runner --test-name=NAME --verbose'`.
The raw logs and command/exit-status JSON are under
`.scratch/send-prefetch-fix/execution/01/accepted-*.log[.json]` (local, ignored).

- RTP direct TP and two-member TPG: both Send opcodes at 0, 1, 4095, 4096, 4097,
  65536, 65537 and 131072 bytes. Actual packets preserve one TP and TASSN, exactly
  the input payload total, one target execution, one response and one completion.
  Immediate uses the nonzero value `0x1122334455667788` through the real target path.
- CTP: the same matrix plus UINT32_MAX. At most 4096 bytes succeeds with one request
  and response; larger submissions fail before operation, segment, queue or TASSN
  state changes. A subsequent legal request with the same task ID completes at TASSN 0.
- Extreme geometry: 0, UINT32_MAX-4095 and UINT32_MAX use one Send TASSN; packet
  counts are respectively 1, 1048575 and 1048576. Direct progress to the final packet
  checks exact remaining and accumulated bytes, production final-packet marking and
  decoded tail lengths without allocating or transmitting a 4 GiB message. Wire offset
  assertions belong to ticket 02, where that field is first encoded.
- Missing final packet: no target execution or completion, one waiting assembly.
  Explicit disposal clears the assembly. The fixture retains its TP after simulation
  teardown, so it explicitly calls that object's existing Dispose boundary.

Red tests first demonstrated split 65537-byte messages, rejected zero-length RTP,
CTP's spurious zero-message byte and oversized admission, and zero-message reset/validity
errors. Fixture corrections (task identity, normalized fields, parser flags and explicit
retained-object disposal) are recorded separately from production defects.

Independent read-only Standards review found no actionable issue. Spec review requested
nonzero RTP Immediate and extreme tail evidence; both were added as described above.
The root's separate review checked the baseline branches, admission mutation order,
carrier marker exclusion, and unchanged response/ACK/retransmission ownership. `git diff
--check` passed. No push or PR was performed.
