# 01 — Add RTP Transaction ACK control channel

状态: 已完成

## Acceptance

- A focused test proves an in-sequence RTP Transaction ACK can transmit while
  the ordinary TP data window is full.
- Existing TP ACK, retransmission, data PSN ordering, cleanup, and CTP behavior
  remain intact.
- The Unified Bus focused suite and `ub-quick-example` build pass.
- `test92_inter_pod` completes with 16 MTP threads and produces comparable task,
  packet, port, and CBFC artifacts.

## Batch Reuse Map

Pre-refactor commit: `9e89cbee9b89929e98844dc0a8ca5bfc4620439c`

Semantic batch: RTP Transaction ACK control transmission.

Old active symbols: `UbTransaction::EnqueueRemoteRtpSource`,
`UbTransportChannel::TryAdmitWqeSegment`, `UbTransportChannel::GetNextPacket`,
`UbTransportChannel::BuildNextDataSendContext`,
`UbTransportChannel::SendNewDataPacket`, `UbTransportChannel::IsLimited`.

Old call paths: inbound URMA WRITE → build Transaction ACK response → remote RTP
source admission → ordinary WQE segment vector → RTP packet builder.

Continuous code blocks reused: the existing new-data context population,
`BuildGbnPacketDescriptor`, `BuildRtpDataPacket`, send notification, PSN advance,
retransmission retention, and ordinary TP ACK priority path.

Reuse mode: extract the existing context population, add a classification queue
that references the already-owned WQE segments, and lazily pair each data TPN
with one dedicated Transaction ACK TPN.

Required lifecycle adaptations: clear and remove classification references on
dispose/cancel; keep the main WQE vector as the sole ownership and quiescence
source of truth.

Preserved ordering and observable behavior: CNP → TP ACK remains first; RTP
PSNs remain contiguous; ordinary data, retransmission, CC, lifecycle, and CTP
paths are unchanged.

Existing characterization: transport pipeline and ACK priority tests in
`src/unified-bus/test/ub-test.cc`.

Explicit behavior changes: `TA_OPCODE_TRANSACTION_ACK` responses use the paired
control TPN and therefore no longer share the data TP's PSN, in-flight window,
CC, or retransmission state.  The first unsent in-sequence Transaction ACK also
has local scheduler priority within its control TP.

Excluded paths: CTP queues, switch scheduling/VL mapping, routing policy, and
wire-header format.

Focused validation: new full-window Transaction ACK test; Unified Bus test
suite; `ub-quick-example` build; test92 rerun and before/after FCT/trace analysis.

The shared-PSN priority-only experiment failed its performance objective, so the
design was re-evaluated and moved to a separate paired TPN.  No wire-header or
switch-routing change was required.

## Current diff scope

The implementation touches the RTP transport, RTP transaction completion,
connection manager, and focused Unified Bus tests.  Unrelated user changes in
the worktree are preserved.

## Validation ledger

- Baseline test92: task 0 `0→72` 411.668499 us; task 1 `72→0` 412.010199 us;
  healthy tasks approximately 219 us.
- Dedicated-channel test92: task 0 `0→72` 217.204496 us; task 1 `72→0`
  419.177525 us; healthy tasks approximately 221 us.
- Trace proof: data uses TPN 0 and Transaction ACK uses paired TPN 1.
- Focused transport, transaction, reservation, lifecycle, retransmission, and
  out-of-order suites pass; `ub-quick-example` builds and the 16-thread test92
  run completes all 144 tasks.
- The broad `unified-bus-lifecycle` suite later reaches an unrelated existing
  fault-drop assertion (`faultDrops=0`, expected 1); all feature-related
  lifecycle cases before it pass.
