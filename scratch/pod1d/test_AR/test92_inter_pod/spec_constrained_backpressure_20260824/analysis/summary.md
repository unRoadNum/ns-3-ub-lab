# UB 2.0.1 constrained backpressure result

## Outcome

The specification-constrained profile does **not** propagate CBFC pressure to source Access `1440:1` in the `72 -> 0` fault case. The fault run becomes incomplete because the RTP receive/ACK path stops making progress before any CBFC link exhausts credit.

| case | status | FCT | Access packets | port1 share | port1 min credit | port1 BLOCK | network BLOCK | pressure reached 1440:1 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| case01_standard_spec | success | 822.229248 us | 131072 | 4.167938% | 6312 | 0 | 0 | false |
| case08_fault_spec | incomplete | n/a | 68352 | 4.168130% | 6314 | 0 | 0 | false |

## Closed accounting for the fault run

- Source Access transmitted `68352` 4 KiB packets.
- The receiver completed `176` 64 KiB WQE segments, equal to `2816` contiguous packets.
- `68352 - 2816 = 65536`, exactly the configured `DefaultMaxInflightPacketSize`.
- Source-side Task trace contains `4272` WQE Segment Sends (`4272 * 16 = 68352` packets).
- No CBFC BLOCK appears anywhere in the network; endpoint 72 and `1440:1` also have zero BLOCK events.
- `1440:1` retains at least `6314` credits, so the failure is not CBFC backpressure.

## Mechanism interpretation

The fault topology creates enough packet reordering that the specification-bounded `TpOooThreshold=2048` cannot sustain the `65536`-packet sender window. In the current simulator, a packet outside the receive PSN bitmap is not accepted. With retransmission disabled, a missing packet cannot be recovered, cumulative acknowledgement stops, sender inflight reaches exactly `65536`, and the sender stops permanently.

The standard topology completes because its path skew does not exceed the same receive-window behavior. Its FCT is nearly unchanged from the prior pressure profile (`822.229248 us` here versus `822.488591 us` previously).

## Conclusion

The validated selective-backpressure behavior depended on the non-specification test value `TpOooThreshold=131072` together with the small experimental initial credit `384`. Replacing them with `2048` and the 1 MiB-buffer-derived credit `6553` removes the mechanism: RTP stalls first and CBFC pressure never reaches `72`.
