# RoCE Ticket 06: reliable 64-bit Atomic operations

Completed: 2026-10-28. Implementation commit: `ada9504d`.

`CompareSwap(qpn, workRequestId, address, rkey, compare, swap)` and
`FetchAdd(qpn, workRequestId, address, rkey, add)` submit one Atomic through
the existing request deque, transmitter, executor and retry path. Each
request consumes one PSN, independently of PMTU. AtomicETH is 28 bytes;
AtomicAckETH is eight bytes. CAS/FAA use opcodes `0x13`/`0x14`, with an
explicit `0x12` response carrying AETH and the original remote value.

Read and Atomic share the existing `MaxReadOutstanding` limit, default one,
and a responder FIFO of that depth. A valid new Read/Atomic advances FIFO
retirement. Pending duplicates reuse the original execution; completed
Atomic duplicates replay the retained original value; retired or
opcode-mismatched Atomic duplicates are silently discarded. A duplicate
does not revalidate its address, rkey or operands. Atomic replay uses the
current MSN; Read replay preserves its original AETH, opcode and payload.
Write/Send, elapsed time and local transmit completion do not retire results.

Mixed operations use the established FIFO executor and ordered completion
policy. An ordinary ACK cannot complete an Atomic or skip missing result
data. A failed Atomic duplicate does not generate another NAK. Losing the
initial error NAK can therefore lead to explicit requester retry exhaustion.
Failure does not prove that the remote Atomic was never executed.

Normal QP close stops admission and retains Atomic results for legal retries,
including when the first response is lost. After closing paired admission
and establishing that accepted work has terminated and both peers have
drained, the connection manager calls `ReleaseClosedQueuePair(qpn)` to
reclaim a retained QP. The API checks local closed/idle state; the manager
establishes peer drain. It reuses the original cleanup block. Existing
Write/Send/Read-only automatic release continues. Service disposal clears
retained records and makes late executor callbacks inert.

The executor receives host-order `swapAdd` and `compare` operands. Its
successful result and `completion.data` carry eight network-order bytes.
The default executor supplies an abstract zero original value. The model
does not maintain memory, implement numerical CAS/addition, or validate MR
permissions. These tests validate network behavior, original-value transport
and at-most-once executor invocation across retries.

The example accepts `Operation CAS`/`FAA`, decimal unsigned 64-bit
`SwapAddData`, and CAS-only `CompareData`. Module documentation records the
wire format, shared FIFO, execution boundary and close/release responsibility.

Validation on local macOS arm64/default, serial execution, Ninja `-j4`,
MPI/MTP disabled:

- `roce-atomic-replay`: **57/57**; existing Read: **41/41**. All six RoCE
  suites and `MallocScribble=1` Atomic pass.
- Tests cover request/response loss, pending/completed/retired duplicates,
  changed duplicate operands/key/address, shared FIFO depth one/two, PSN
  wrap, mixed response gaps, independent/bidirectional QPs, backpressure,
  errors, retry exhaustion, callbacks, close and explicit release.
- Close-plus-first-response-loss has deterministic red/green evidence for
  CAS and FAA. Closed results replay beyond the ordinary ACK lifetime;
  explicit release rejects pending/open QPs, retires old QPNs and permits
  an independent QP to continue. Duplicate-NAK behavior also has red/green
  evidence.
- Eleven valid configured examples and six invalid configurations behave
  as expected. Legacy five-byte Write stdout is unchanged at `time_ns=546`.
- Full build succeeds. Serial unit: **183/184**, zero crashes. The sole
  existing failure is `pcap-file`, missing `src/network/test/known.pcap`.
- `clang-format --dry-run --Werror` and `git diff --check` pass. Independent
  Standards/lifecycle and Spec reviews, including corrective increments,
  report no residual defects. Source remains stable during each review.

Primary source: IBTA Volume 1 Release 2.1 (July 31, 2026), Atomic fields
pp.276–278; shared FIFO/replay §9.4.5.3 pp.300–303; duplicate handling
pp.359–361; current MSN C9-149 p.388. Commands, logs and review records are
local under `.scratch/roce-rc/validation/ticket06-atomic/`.

Full numerical memory execution, MR/RQ/CQ/RNR, fence/OIP and final MPI/MTP
integration remain subsequent work. Ticket 07 is next in the serial plan:
IP ECN marking, RoCE CNP feedback and DCQCN adaptation. It has not started.
