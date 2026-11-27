# When a Timeout Can Dominate a Protocol Comparison

<reference-hint>
<use-when>Use this reference when retransmission is enabled and timer expiry or resend activity may affect a comparison.</use-when>
<focus>How to detect timeout-sensitive comparisons, distinguish timer events from duplicate-packet evidence, and report the limits of the result.</focus>
<keywords>retransmission, timeout, go-back-N, duplicate packet, cumulative ACK, feedback delay, RTO, comparison</keywords>
</reference-hint>

## Contents

- Core judgment
- Timer and feedback interaction
- Diagnostic method
- What to report
- Worked examples
- Boundaries
- Safe and unsafe conclusions

## Core judgment

A retransmission-enabled comparison can be dominated by the interaction between a retransmission timeout (RTO) and feedback timing. If a timeout expires before cumulative acknowledgement advances, the sender may retransmit data that has already reached the receiver but is not yet acknowledged. This can happen without a forward-path packet loss.

The timer origin, restart condition, and resend behavior depend on the transport implementation. Confirm them in the model or its event trace before applying this diagnosis. In the reviewed go-back-N path, the timer can begin at write admission, cumulative ACK progress restarts it, and expiry prepares retransmission from the earliest unacknowledged sequence number.

When the timer is near the time needed for data and its acknowledgement to make progress, small timing differences can change resend activity and reverse an A/B ordering. Such a result is conditional on that timer and feedback regime.

## Timer and feedback interaction

Queueing before the first transmission consumes time if the timer starts at write admission. ACK aggregation, path delay, reordering, or receiver buffering can delay cumulative progress. A later packet may have reached the receiver while the cumulative ACK remains behind an earlier sequence number.

Keep these events distinct:

- Timer scheduled and timer fired
- Retransmission prepared and retransmission sent
- Packet received at the destination
- Out-of-order buffering or receiver rejection
- Cumulative ACK sent and sender acknowledgement state advanced

A duplicate sequence-number record is evidence of repeated packet data in the observed trace. It is not, by itself, a timer-fire count or proof of a forward-path drop.

## Diagnostic method

1. Confirm retransmission mode, timer settings, timer origin, ACK restart behavior, and the comparison's completion boundary in both arms.
2. Align a trace for write admission, first transmission, timer schedule and fire, sender acknowledgement state, packet reception, and cumulative ACK progress.
3. Count timer expiries separately from prepared sends, sent retransmissions, duplicate packet records, and observed drops.
4. Check whether reordering or receiver buffering delayed cumulative progress. Do not treat out-of-order delivery as packet loss.
5. If evidence points to a timer threshold, repeat both arms with a timeout setting outside the suspected regime while holding the other relevant inputs fixed.
6. Report both settings. If the sign persists, state that it survived the tested timeout change. A reversal supports a timeout-regime dependence in that comparison.

Use a timeout intervention as a diagnostic control. A larger timeout can change queueing and mask real loss, so it does not identify the correct deployment setting by itself.

## What to report

- Transport mode and timer semantics relevant to the run
- Timer value, observed ACK-progress gaps, timer-fire count, and resend evidence for each arm
- Drop and out-of-order evidence, with the source and coverage of each trace
- Exact start and completion boundaries used by the comparison
- The result under each timeout setting
- Whether the evidence comes from one traced flow, an aggregate run, or both

If the trace does not record timer events, describe duplicate-packet counts as a proxy and avoid converting them into a number of timeout episodes.

## Worked examples

A single-flow diagnostic used a 25.6 us base timeout. The timer was scheduled at 0.500 us, the first DATA packet was sent at 5.504 us, the first timeout fired at 26.100 us, and the first cumulative ACK arrived at 28.4568 us. The first out-of-order buffered packet appeared later, at 28.553 us. In this trace the first timeout preceded both the first cumulative ACK and the first observed out-of-order event. With a 100 us timeout, the trace recorded no timeout or retransmission sends while out-of-order buffering remained. This supports the early-timeout explanation for that first resend event in the single-flow case.

A separate 16-flow, one-rail, one-step comparison measured final completion for explicit peer-sync and DATA-only cases using the same DDIE entry. At 25.6 us, peer-sync completed about 1.256 ms before DATA-only, with 191,696 versus 327,392 duplicate-PSN DATA records. At 100 us, both arms had zero such records and peer-sync completed about 28 us later. These aggregate counts and completion results belong to that comparison. They are separate from the single-flow timer timeline.

## Boundaries

- The model's timer origin and ACK rules do not establish hardware or protocol-standard behavior.
- A timeout intervention can alter queueing and may hide other causes.
- Without drop events, duplicate records cannot rule out every possible loss.
- A packet-level timeline can explain one event sequence. It does not characterize every flow in an aggregate run.
- A full-run comparison can establish a configuration effect while leaving the exact packet-level cause unresolved.

## Safe and unsafe conclusions

Safe:

- A timeout can cause retransmission before cumulative ACK progress even when the corresponding data has reached the receiver.
- A comparison can depend on the configured relationship between timeout and feedback delay.
- Timer fires, resend sends, duplicate records, drops, and out-of-order events are separate observations.
- A changed ordering across timeout settings supports a timeout-regime interaction in the tested setup.

Unsafe:

- A duplicate packet record proves a forward-path drop.
- Duplicate record counts equal timeout episodes.
- A higher timeout is the correct production setting.
- Every workload is sensitive to the same timeout in the same way.
- One single-flow timeline proves the cause of every aggregate duplicate record.
