# Packet header encapsulation 03: CNP and congestion fields

> Historical source evidence imported from `7d569d914`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

Status: completed. Implementation: `2b6be927`. Pre-refactor source: `6d54bf1b`.
This document is the separate closeout commit.

CNP encoding, parsing and size now use the complete RTP format. BuildDcqcnCnp prepares the empty
packet and values; enqueue retains priority, arrival time, allocator and transmit events. The
format owns the CNP extension along with the response prefix. CAQM/DCQCN use one synchronous
network-header modifier. Their algorithm remains in owner closures, with identical branches,
random calls, state updates, log values and notifications after header restoration. No callback,
header reference or Packet snapshot escapes. No serializer or protocol algorithm was changed.

## Validation and review

Evidence: `.scratch/packet-header-encapsulation/execution/03/` contains the Batch Reuse Map,
baseline, acceptance commands/logs, independent review and milestone comparison JSON.
`python3.12 ./ns3 build -j 2` passed. Baseline and final suites all passed via
`python3.12 ./ns3 run --no-build 'test-runner --test-name=NAME --verbose'`:

- `unified-bus-wire-format`
- `unified-bus-congestion-control`
- `unified-bus-dcqcn-marking`
- `unified-bus-retrans-cc-regression`
- `unified-bus-switch-voq`

The existing CNP owner fixture also checks complete-packet size, parsed ECN, unchanged wire bytes
and no ACK-state advance. Independent standards/spec review has no open findings. Diff check passed.

## RTP milestone

Frozen baseline source: `b9da61208aeb44975ee4177879d6f454599e1a0b`. The same capture wrapper,
production case runner, copied input files, seed 1 and run 1 were used. `2nodes_single-tp` (3456
records) and `non_first_tp_packet_loss_markpsn` (38 records) both match all original input hashes,
all generated protocol artifact hashes, and complete timestamp/node/port/length/serialized-byte
capture files exactly. Trace parsing succeeded. Console paths/timestamps/runtime remain separate
metadata; no normalization or approved exception was needed.

Available frozen port-byte evidence from congestion-control, transaction-urma and target-execution
fixtures also matches exactly; all three capture reruns passed. Other nontransmitting response
fixtures retain their original assertions rather than claiming absent port evidence. No runtime
speedup is claimed. CTP, LDST, credit and LastAck scene comparisons remain due in ticket 07.

## Knowledge Sources

Approved design/tickets/issue 03, CONTEXT.md and the pre-refactor transport/CAQM/DCQCN active paths.
ADRs 0030/0031 preserve shared TA and owner boundaries. `dev-knowledge/specification/` is absent;
no unavailable specification PDF was claimed as inspected.
