# Order dependent RTP ROL writes by PSN

## Decision

Remove `UbRolWriteContextTag` and its compatibility paths. For RTP ROL WRITE,
protocol decisions use UB wire fields and endpoint-local state. A local WQE's
submission number and segment count stay at the initiator.

For writes with an execution-order dependency on the same Jetty, use the same
TP channel. Assign PSNs to every original data packet of the preceding RO or SO
write before assigning the dependent SO write its first PSN. Unrelated packets
can occupy intervening PSNs. Retransmissions reuse their original PSNs.

The initiator may then send the SO while the predecessor's execution results
are outstanding. The target RTP restores PSN order and tracks the execution
outcomes of preceding segments for that requester. It can receive the SO during
predecessor execution and deliver it for execution once all its dependencies
have succeeded. This preserves overlap while giving the target an ordering
boundary it can observe on the wire.

The protocol basis is UB Base Specification 2.1.0, §§6.4.1, 7.3.2.2 and
7.3.3.4. The choice to express the dependency through PSN assignment across
WQE segments is a simulator design decision.

## Result retention

Retire the simulator's per-result `ROL_RELEASE_RESULTS` notification. An open
target TP may retain a bounded set of execution results while idle. If a final
data packet is retried during execution, the original execution remains the
only one. If the retry arrives after execution, the target can replay the
original success or failure for that packet.

Evict a result only when observed protocol progress and the sender's retry
window establish that it can no longer be legitimately requested, or when the
TP closes safely. An idle interval or a successful result for a later segment
does not establish that the initiator received the earlier result.

## Initiator result timeout

Remove `ROL_ABANDON_ORDER`. Exhausting the initiator's result retries gives
that WQE one local failure with remote execution state unknown. For a successor
already waiting at the target, the predecessor's actual target execution
outcome determines when and whether it can run. A successful predecessor
releases the dependency. An unrecoverable predecessor error fails the dependent
write before it can execute. This permits the initiator to observe a timeout
for the predecessor and a confirmed success for its successor.

If the predecessor times out while some original segments still have no PSN
and will never be sent, cancel those unsent segments. The PSN assignment rule
means the dependent SO has not started. Fail that successor once at the
initiator with a reason identifying the incompletely sent predecessor. No
packet for that successor is sent. Other Jetties and operations without this
dependency remain eligible under the ordinary transport limits.

## Verification

- Exercise the normal RTP ingress with a WRITE and a result TPACK reconstructed
  from their wire bytes. A valid result for the original final data PSN completes
  the matching segment without simulator tags or a last-data-packet bit on the
  ACK. A plain cumulative ACK cannot complete a segment awaiting its result.
- Observe original packet PSNs, target ingress and target execution separately.
  Let a dependent SO reach the target while its predecessor is executing and
  verify that a delayed predecessor result at the initiator does not delay target
  execution once the predecessor has succeeded.
- Cover the two timeout cases separately. A fully sent predecessor can time out
  locally while its successor later succeeds at the target. With an unsent
  predecessor segment, verify the local failure reason and zero successor packets.
  Also cover a target-reported predecessor failure.
- Drop success and error results, duplicate the original final data packet during
  and after execution, and exercise 24-bit PSN wrap, shared TP traffic and safe
  teardown. Deliver delayed old data or results across endpoint recreation and
  check that new work is unaffected. Check execution count, the original result
  on replay and the peak retained window size. An idle open TP may retain a
  bounded replay history.
