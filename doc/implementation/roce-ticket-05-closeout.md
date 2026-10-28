# RoCE Ticket 05: reliable Read completion

Completed: 2026-10-28. Implementation commit: `abf4b17a`.

One RC Read request carries RETH and reserves the response PSN range. Responses
use First/Middle/Last/Only, including one empty Only for zero bytes. The existing
asynchronous executor supplies the result, and the requester returns assembled
data through `completion.data` after receiving every required response byte.
The existing request deque, transmitter, retry timer and terminal paths are shared
with Write/Send.

Partial loss retries the missing suffix with adjusted PSN, address and length.
The responder validates that mapping and replays the original opcode, payload
and AETH. A retry for a missing Last remains Last. Current ePSN classification
precedes cache lookup, and same-PSN lookup selects the latest accepted record.

`MaxReadOutstanding` defaults to one, independently of the Write/Send window.
Successful results occupy a bounded responder FIFO and are retired by subsequent
valid Read admission or owner termination. They have no millisecond TTL, and
Write/Send or local transmit completion does not retire them. Caching the
asynchronous result and avoiding another executor call on duplicate Read is an
explicit deterministic model policy, not the RC Atomic exactly-once guarantee.

Mixed operations execute through the existing FIFO. Read First/Only implicitly
confirms earlier executed Write/Send; later ordinary ACKs cannot skip missing
Read data. Implicit confirmation from a later Read is retained until the
contiguous operation prefix can complete. Cached duplicate Write/Send ACKs wait
for an active Read replay to drain, including device backpressure and replay
expiry. The packet pump handles synchronous submission and disposal callbacks.
Accepted work drains after QP close; service disposal cancels pending work.

The configuration example accepts `Operation READ` and `ReadBytes`, with
`PayloadBytes` as the fallback length. The module documentation records wire
layout, suffix mapping, ordering, resource lifetime and primary IBTA references.

Validation on macOS arm64/default, local serial execution, Ninja `-j4`:

- `roce-read-recovery`: 41/41. A 1 MiB Read at PMTU 4096 uses one request and
  256 responses; returned bytes match the executor result.
- All five RoCE suites, `MallocScribble=1` Read and seven configured
  Write/Send/Read examples pass. Invalid `ReadBytes` use is rejected.
- Legacy five-byte Write output remains `time_ns=546` with identical stdout.
- Full build succeeds. Serial unit: 182/183, zero crashes. The only failure
  is the existing `pcap-file` test; `src/network/test/known.pcap` is absent.
- Formatting and `git diff --check` pass. Two independent read-only review
  axes and subsequent corrective reviews report no residual defects.

Coverage includes request and individual response loss, duplicates and pending
execution, legal suffixes and invalid mappings, PSN wrap, independent admission
limits, FIFO retention/retirement, bidirectional and independent QPs, mixed
Read/Write/Send ordering, callback submission/disposal, backpressure, execution
and retry errors, lost NAK and pending ACK across its replay lifetime.

Full `2^24`-packet Write/Send sequence cycling was assessed statically; ordinary
PSN wrap and duplicate-region boundaries have runtime tests. Real MR/RQ/CQ/RNR,
Atomic and final MPI/MTP integration remain subsequent work. Local commands,
logs and review records are under `.scratch/roce-rc/validation/ticket05-read/`
and are not tracked. Ticket 06 can now use the Read response/replay path for
64-bit CAS and Fetch-and-Add; that ticket has not started.
