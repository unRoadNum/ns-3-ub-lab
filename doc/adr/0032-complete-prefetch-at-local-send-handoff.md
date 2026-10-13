# Complete Prefetch at local send handoff

Status: Implemented. Validation and lifecycle evidence are recorded in
[ticket03 closeout](../implementation/send-prefetch-03.md).

Prefetch_tgt carries one request packet without data payload and does not require
a transaction response. Preserve its logical prefetch range in the transaction
fields; that range must not determine the number of packets or become request
payload. The common abstract target executor remains in use, but its completion
releases inbound work without constructing or sending TAACK.

For this simulator, the request becomes eligible for successful completion when
the source transmission queue successfully hands its packet to the local egress
queue. Merely admitting the WQE or enqueueing the request at the source is not
completion. Notification continues to respect existing completion-order
constraints; it never depends on this Prefetch's target execution, TAACK or
TPACK. The handoff is a simulator mapping of "after transmitting the request",
not a claim that the last bit has left the port or that target data is cached.

Keep both existing RTP and CTP carriers. Local transaction completion and RTP
transport cleanup are separate: retain the exact operation/segment identities,
transport work leases and packet recovery state until the existing transport
path drains. Reuse the existing terminal-but-awaiting-transport-cleanup model
rather than introduce a second Prefetch ownership ledger. Transport confirmation
or retransmission cannot generate a second transaction completion. CTP locally
advances the existing requester progress without manufacturing an acknowledgement
or accepting a response as authority for a no-response request.

Deliver the local completion through an owned, generation-checked deferred event
after the handoff, so user callbacks cannot invalidate the allocator's active
call stack. Cancellation before that event follows the existing terminal rules;
late events cannot complete retired work or a replacement generation. Preserve
existing resource-drain and simulation-stop cleanup obligations after local
success. Prefetch does not initiate transaction retries, and communication
exceptions for that transaction are handled silently; this does not redefine
RTP packet reliability or unrelated work on the same TP.

This narrowly extends ADR 0030's response-only CTP completion profile for
Prefetch_tgt. Its response identity checks remain applicable to transactions
that require a response. It also corrects the default Prefetch response behavior
under ADR 0024 while retaining that ADR's common executor and abstract target
effects. It does not introduce a general service-mode implementation or new
transport selection policy.

Sources: UB Base Specification 2.1.0, Chinese printed pp. 227 (Table 7-2),
242-243 (section 7.3.1.2), 249-250 (Tables 7-15 and 7-16), and 271-272
(section 7.4.4.1). The specification describes UNO/RTP as not recommended;
retaining that existing carrier is not a claim that the specification recommends
the combination. The local queue handoff and ownership mapping above are
simulator decisions agreed during design.
