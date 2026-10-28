# RoCE Ticket 04: Send receive completion

Completed: 2026-10-28. Implementation commit: `f833bb00`.

Ordinary RC Send supports Only and First/Middle/Last without RETH. Send and
Write share the existing request queue, packet pump, PSN stream, send window,
retry and ACK replay paths. Complete messages execute in QP order, and final
success ACKs follow execution under the model's existing conservative policy.

The receive-resource callback uses receiver-local QPN, first PSN and arrived
bytes. First has no total length; Last/Only determines the message length.
Retransmissions reuse the receive context without allocating or executing again.
The default resource is always available. The executor receives the payload and
an abstract buffer reference; real RQ/CQ/RNR behavior remains future work.

Incoming work is registered before a resource callback can close its QP.
Accepted work drains after QP close; service disposal stops callbacks and clears
receive/execution resources. Abstract allocation/completion traces identify the
model boundary. The configuration example accepts `Operation SEND`, `PathMtu`
and `RetryTimeoutNs`, and defaults to the existing Write workload.

Validation on macOS arm64, default profile, local serial execution:

- Full `ninja -C cmake-cache -j4` build succeeds.
- `roce-send-receive`: 23/23; existing three RoCE suites pass.
- `MallocScribble=1` Send suite and four configured examples pass.
- Serial unit: 181/182, zero crashes. The only failure is the existing
  `pcap-file` test, whose `src/network/test/known.pcap` fixture is absent.
- Formatting, `git diff --check` and independent read-only review pass.

Coverage includes unknown message length, wire payload and opcodes, data/ACK
loss, duplicate suppression, pending execution, PSN wrap, mixed Write/Send
pipeline and cumulative ACK, QP isolation, terminal errors, close/dispose and
raw wire reception without requester metadata. MPI/MTP validation belongs to
the final integration ticket. Local logs and commands are under
`.scratch/roce-rc/validation/ticket04-send/` and are not tracked.
