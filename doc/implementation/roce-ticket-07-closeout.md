# RoCE Ticket 07: ECN/CNP feedback and per-QP DCQCN

Completed: 2026-10-28. Implementation commit: `a5a0189d`.

The shared switch fabric now supports opt-in IP ECN marking and RoCE
endpoints support opt-in DCQCN. `EcnEnabled` and `DcqcnEnabled` both default
to false. Marking samples the selected output/traffic-class VOQ plus queued
egress frame bytes after ingress processing; processing reservations and
other classes do not contribute. A new const queue-manager query reads the
existing VOQ counters without changing legacy UB accounting.

`DcqcnRateState` and `DcqcnMarkProbability` extract the existing UB rate,
alpha, time/byte recovery, hyper increase, pacing-debt and RED probability
calculations. UB and RoCE call the same calculations; each protocol retains
its own feedback codec, owner timers, wakeups and random stream. The old UB
caller was migrated and characterized before connecting RoCE.

A valid CE packet generates per-QP feedback, including valid duplicate and
sequence-gap packets. Malformed packets, invalid current message contexts
and address/rkey/length-invalid retained Read suffixes cannot generate CNP.
RoCE CNP uses opcode `0x81`, 16 reserved zero bytes and the triggering BTH
P_Key. Receivers ignore the reserved values. CNP uses actual endpoint ports,
switch queues and links, so serialization, propagation, loss and backpressure
are visible. Suppression and egress-retry state belong to the receiving QP;
a received CNP changes only the matching local destination QP's rate.

One local QP rate controls Write/Send data and Read responses. The reverse
QP has independent state. Successful submissions, including retransmissions,
charge Ethernet wire-time bytes `F+20`; buffers and DWRR charge frame bytes
`F`. Temporary port rejection does not charge pacing, and physical IFG is
counted once. Read requests, Atomic requests/responses, ACK/NAK and CNP have
control eligibility independent of the data send window and pacing. They
still use the real link and priority queues. ACKs wait for preceding Read
response submissions, including paced replays.

QP/service owners cancel congestion events on release, error or disposal
and recheck lifetime after synchronous traces. Direct QP disposal is terminal
and makes `IsError()` true. Close allows accepted work and pending feedback
to drain; the last CNP re-evaluates ordinary automatic QP release. Retained
Atomic results continue to use Ticket 06's explicit close/release policy.
Idle freezes the saved rate and alpha; the next controlled packet uses that
rate without catching up elapsed idle recovery time.

The configured example exposes the congestion parameters, DSCP 0..63 to
priority 0..7 mapping, and independent ACK/CNP DSCP overrides. ACK/CNP default
to the related data class. The module documentation records accounting,
feedback, timer ownership and idle behavior.

Validation on local macOS arm64/default, serial execution, Ninja `-j4`,
MPI/MTP disabled:

- `roce-dcqcn`: **44/44**; `roce-read-recovery`: **43/43**. All seven RoCE
  suites and six affected UB suites pass. MallocScribble DCQCN and final Read
  recovery runs pass.
- Coverage includes SP/DWRR incast, same-class independent QPs, reverse-QP
  isolation, output/class backlog isolation, processing exclusion, all eight
  priorities, feedback serialization/propagation/loss/duplicates/suppression,
  control eligibility, shared data rate, wire accounting, retry charging,
  time/byte/hyper recovery, close/release/error and trace-triggered disposal.
- Review corrections have deterministic red/green evidence: ACK ordering
  behind paced Read replay, invalid CE context/suffix feedback, final-CNP
  automatic release and direct QP disposal. The invalid suffix regression
  observes at least three rejected requests and zero actual CNP frames.
- Default five-byte Write remains `time_ns=546`. The enabled configuration
  succeeds and all 15 invalid configuration checks reject as expected.
- Full build succeeds. Serial unit: **184/185**, zero crashes. The sole
  existing failure is `pcap-file`, whose `src/network/test/known.pcap` fixture
  is absent; the exact XML failure is preserved locally.
- `clang-format --dry-run --Werror` and `git diff --check` pass. Independent
  Standards and Spec reviews, including corrective increments, report no
  residual findings. Source stayed stable during each review. A separate
  comparison with the old UB active path checks numerical formulas, state
  updates, event/trace ordering and the read-only query scope.

Primary source: IBTA Volume 1 Release 2.1 (July 31, 2026), Annex A17
Figure 361 and CA17-44/45/46, pp.2131–2132; CA17-29 p.2124; Read response/ACK
ordering C9-27 and C9-101. Specific DCQCN parameters, control-traffic pacing
exemptions and idle freezing are model choices. Commands, logs, normative
notes and final review records remain local under
`.scratch/roce-rc/validation/ticket07-dcqcn/`.

Ethernet PFC is Ticket 08 and has not started. Combined congestion/reliability
scenarios and MPI/MTP integration remain Ticket 09. Full numerical memory
execution, MR/RQ/CQ/RNR and fence/OIP semantics remain outside this model.
