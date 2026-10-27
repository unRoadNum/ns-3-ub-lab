# Prefetch single-packet requests and local completion

Status: complete. Implementation commit: `6c42d275`.
Baseline: `74380cbd`, following Send ticket01 and ticket02 implementation and closeout.
Local specification: `.scratch/send-prefetch-fix/design.md` section C and ticket03.

RTP and CTP Prefetch preserve the positive logical memory range, address and TokenID,
while transmitting one request packet with no data and reserving one transaction segment
and TASSN. Large ranges do not become data or additional segments. Explicit payload,
zero range, inconsistent MAETAH length and address overflow are rejected. Normalized
memory-access fields also supply the RTP encoder when callers set only transaction fields.
RTP rejects split Prefetch requests using the existing assembly discard boundary.

The common target executor remains active, but Prefetch does not construct, enqueue or
send a transaction response, including on target failure. Response construction and matching
both enforce the rule. Read, Write and other response-bearing transactions keep their paths.
CTP's existing lookup is minimally separated into admitted work and response-bearing work;
a forged, duplicate or late TAACK cannot complete Prefetch.

RR and DWRR notify the source owner after successful enqueue into the local egress queue.
An exact, generation-checked event in the existing Jetty tracked-event set then marks local
readiness and advances the existing contiguous completion frontier. Admission, source enqueue
and backpressure alone do not complete work. User callbacks run after allocator handoff, and
prior requests can still delay notification. A local event cannot complete a reused requester,
operation, segment or TP generation. Cancellation removes only the operation's tracked token;
running callbacks retain the existing event lease across reentrant destruction.

RTP local success keeps the existing terminal-but-awaiting-transport-cleanup state, including
segment backing, TP work leases, PSNs and retransmission descriptors. ACKs release it without
another upper completion. If ACK precedes the deferred local event, the existing PSN frontier
coordinates cleanup without an additional ACK ledger. GBN/Selective, congestion accounting,
queue scheduling and management terminal algorithms are unchanged. A locally ready Prefetch
waiting behind Write is not marked a second time during ERROR or STOP cleanup.

## Validation

Commands, full output, exit status and elapsed time are retained locally under
`.scratch/send-prefetch-fix/execution/03/` with adjacent `.log.json` records. Builds and tests
run sequentially; each build uses two compiler jobs. Final integration commands:

```bash
python3.12 ./ns3 build -j 2
python3.12 ./test.py --no-build --jobs 1 --retain --text=.scratch/send-prefetch-fix/execution/03/final-all-tests
```

The full configured build passed (`review-final-build.log`). Final QUICK completed in 191.161
seconds: 181 of 182 suites passed, with 0 skipped and 0 crashes. All 49 Unified Bus suites
passed, including all nine acceptance suites and the six real-entrypoint smoke cases.
`final-all-tests.log`, its JSON record and `final-all-tests.txt` retain the final result.
Earlier focused acceptance passed all nine suites: transaction-rules,
target-execution, wire-format, transaction-urma, transport-retrans, lifecycle,
ctp-transaction, ctp-lifecycle and switch-voq (all prefixed `unified-bus-`). The final QUICK
run contains these suites and `unified-bus-examples-smoke` on the final source state.

The only full-run failure is the unchanged `pcap-file` suite: `ReadFileTestCase` cannot open
`src/network/test/known.pcap` at `pcap-file-test-suite.cc:1249`. The file is absent from both
the working tree and the ticket baseline tree; no network-module files changed. The runner
stops that suite at its first failure, so its remaining cases are not reported as passed.
This unrelated fixture failure is recorded without altering the network tests or fabricating
the input. The full repository test command therefore exits 1, not PASS.

- RTP/CTP and RR/DWRR cover 64, 4096, 4097, 65536 and 131072-byte ranges with a 64-byte
  generic segmentation limit. Production decoders verify the actual address, TokenID,
  range, zero data, one packet and one TASSN, including CTP padding/serialized size.
  The 4097-byte case supplies only explicit MAETAH fields; other sizes use legacy setters.
- Source egress capacity remains zero until 5 microseconds: no handoff or completion occurs.
  Normal local completion occurs at the successful handoff event (about 5.005 microseconds),
  before target completion at about 35.1 microseconds. Traces distinguish TPACK from TAACK;
  actual TA response count remains zero. The target invokes its completion twice to confirm
  the common once-only release boundary.
- GBN and Selective each drop the first request or first ACK. Local completion remains once,
  retransmission state remains available, target execution remains once, and eventual ACK
  drains ownership. Graceful destroy waits for that drain. A separate case delays the local
  event to 65.005 microseconds so ACK arrives first without prematurely notifying the client.
- Mixed Write/Prefetch/Read tests run on both carriers, delaying target Write and local
  Prefetch readiness. Exact forged responses before readiness, duplicates and late responses
  cannot advance Prefetch. Upper notification remains Write, Prefetch, Read. The two existing
  CTP out-of-order wire-response tests are also registered in the focused CTP suite.
- Cancellation before handoff and between handoff/event, plus destruction reentered from
  successful callbacks, preserve a single terminal. Six replacement tests combine before/
  after-handoff cancellation with direct RTP, TPG and CTP; old delayed events cannot affect
  new requester generations using the same Jetty/task IDs. TPG uses its new canonical identity.
- A separate Write/Prefetch pair holds ACKs absent while Prefetch becomes locally ready
  behind Write. Normal, ERROR and STOP paths verify ordered notification/terminal outcomes.
  ERROR preserves existing management behavior: cancellation retires retry descriptors, so
  deliberately lost ACKs can leave retained state. Explicit STOP clears Prefetch backing;
  explicit disposal of the fixture TP clears the already-responded Write packet. This is
  recorded as explicit cleanup, not normal ACK recovery.
- Malformed RTP data, nonfinal/multipacket requests and wrong-peer nonfinal input produce
  no target work or response and do not poison the next valid Prefetch/Write. Real CTP
  decoding rejects data, then accepts a valid no-data request without a response queue.

Red tests reproduced the initial payload/response behavior and three review findings:
wrong-peer assembly bypass (`malformed-red.log`), duplicate completion-frontier advancement
(`ordered-cancel-red.log`), and discarded fields-only address/Token
(`fields-wire-red-2.log`). `fields-red-transaction-rules.log` records inconsistent/overflowing
MA ranges being accepted before the validation fix. Fixture corrections are kept distinct
from production defects: TPACK classification, explicit ownership teardown and management
cancellation do not imply new protocol semantics.

## Knowledge Sources

- UB Base Specification 2.1.0 Chinese Table 7-2, §7.3.1.2, Tables 7-15/7-16 and §7.4.4.1:
  single no-data Prefetch, no transaction response and local completion semantics.
  Source PDFs are in `/home/luosichen/workspace/UB-DOC/`; this checkout has no
  `dev-knowledge` directory.
- [ADR0032](../adr/0032-complete-prefetch-at-local-send-handoff.md): agreed queue handoff,
  owned deferred event, preserved ordering and upper completion/lower drain mapping.
- [ADR0024](../adr/0024-unify-target-transaction-execution.md): common abstract target executor.
- [Send ticket01](send-prefetch-01.md) and [ticket02](send-prefetch-02.md): preserved message
  boundaries and intentionally corrected wire format across final integration.

## Review and closeout

Root separately compared production branches with `74380cbd`: admission mutation order,
MAETAH serialization, assembly discard, target release, handoff placement, deferred callback
ownership, ACK-before-event, contiguous ordering, cancellation and final cleanup. Independent
read-only Standards and Spec reviews found the recorded defects resolved and no remaining
substantive issue. No alternate packet builder/parser, ownership ledger, reliability algorithm
or cleanup framework was introduced. `git diff --check` passed. The full run generated two
CSV outputs under the sample case; they were moved into the ignored execution evidence
directory, preserving the case input and leaving no generated files in the tracked change.
No push or PR was made. This closeout records implementation commit `6c42d275`; together
with Send implementations `0cbff1af` and `e941806f`, it completes all three approved tickets.
The unrelated missing pcap fixture remains an explicit full-test limitation.
