# Dedicated RTP Transaction ACK channel implementation record

Date: 2026-08-20

Stable local references:

- Code commit tag: `backup/rtp-transaction-ack-code-20260820`
- Code plus experiment record tag: `backup/rtp-transaction-ack-complete-20260820`
- Local branch: `codex/rtp-transaction-ack-channel`

## Code changes

### `src/unified-bus/model/ub-tp-connection-manager.h`

- Add `TpConnectionRole::{DATA, TRANSACTION_ACK}`.
- Extend `Connection` with its role and the paired parent data TPN at both
  endpoints.
- Add `GetOrCreateTransactionAckTpn()` and the local data-to-ACK TPN index.

### `src/unified-bus/model/ub-tp-connection-manager.cc`

- Lazily reserve one dedicated Transaction ACK connection for each data
  connection under the global TP connection-control lock.
- Give the ACK connection distinct endpoint TPNs while retaining the data
  connection's nodes, ports, priority, and route metrics.
- Reuse the same pair when either endpoint requests it and materialize the
  local endpoint on demand.
- Exclude `TRANSACTION_ACK` connections from ordinary data-TP selection.
- Maintain the parent-pair index through orientation, cleanup, storage
  accounting, and manager reset.

### `src/unified-bus/model/protocol/ub-transaction.cc`

- Route RTP WRITE Transaction ACK responses through the paired ACK TPN.
- Accept a completion arriving on the paired ACK connection only when its
  transaction correlation, active lifecycle identity, role, and parent data
  TPN all match the original request segment.

### `src/unified-bus/model/protocol/ub-transport.h`

- Add the Transaction ACK classification index and scheduler helpers.
- Keep the existing WQE vector as the authoritative ownership and PSN-order
  source.

### `src/unified-bus/model/protocol/ub-transport.cc`

- Classify Transaction ACK response segments when they enter the TP.
- Schedule an in-sequence Transaction ACK after CNP/transport ACK and before
  retransmission/ordinary data, without allowing it to jump an earlier
  reserved PSN.
- Remove classification references during send completion, transport ACK,
  cancellation, forced removal, test cleanup, and object disposal.

### `src/unified-bus/test/ub-test.cc`

- Add a full-window scheduler test proving an in-sequence Transaction ACK can
  transmit while ordinary data is window-limited without reordering PSNs.
- Add a dedicated-transport test proving distinct TPNs, parent pairing,
  endpoint reuse, and exclusion from ordinary data selection.
- Update URMA WRITE, direct completion, TP quiescence, and lifecycle fixtures
  to observe the dedicated ACK TP and verify independent MSN/PSN accounting.

## Design decision

The first implementation used a priority queue inside the data TP.  It did not
improve test92 because a reliable stream cannot transmit a later Transaction
ACK before ordinary data PSNs already reserved ahead of it.  A genuinely
independent TPN/PSN/window is required to break that dependency.

## Validation and result

- `ub-quick-example` builds successfully.
- Passed suites: `unified-bus-transport-pipeline`,
  `unified-bus-transaction-urma`, `unified-bus-tp-reservation`,
  `unified-bus-lifecycle-storage`, `unified-bus-transport-retrans`, and
  `unified-bus-transport-ooo-regression`.
- test92 completed 144/144 tasks with 16 MTP threads.
- Task 0, 0 -> 72: 411.668499 us -> 217.204496 us (-47.238%).
- Task 1, 72 -> 0: 412.010199 us -> 419.177525 us; its remaining tail is in
  the data phase rather than the Transaction ACK path.
- Packet trace: data uses TPN 0 -> 0 and Transaction ACK uses TPN 1 -> 1.

The broad `unified-bus-lifecycle` suite still has an unrelated pre-existing
fault-drop failure after all feature-related cases pass.

## Local rollback and recovery

Inspect the recorded code:

```bash
git show backup/rtp-transaction-ack-code-20260820
```

Undo the feature with a history-preserving inverse commit:

```bash
git revert backup/rtp-transaction-ack-code-20260820
```

Restore these files to the implemented version later without switching the
whole working tree:

```bash
git restore --source=backup/rtp-transaction-ack-code-20260820 -- \
  src/unified-bus/model/protocol/ub-transaction.cc \
  src/unified-bus/model/protocol/ub-transport.cc \
  src/unified-bus/model/protocol/ub-transport.h \
  src/unified-bus/model/ub-tp-connection-manager.cc \
  src/unified-bus/model/ub-tp-connection-manager.h \
  src/unified-bus/test/ub-test.cc
```

Do not use `git reset --hard` in the current dirty worktree; it would also
discard unrelated uncommitted user changes.
