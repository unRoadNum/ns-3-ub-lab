# Packet header encapsulation 06: credit, LastAck and link fields

> Historical source evidence imported from `7d569d914`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

Status: completed. Implementation: `1f3d138d`. Pre-refactor source: `74d9c300`.
This document is the separate closeout commit.

The control format owns credit encoding/size/restoring read/consumption, synchronous LPH modifiers,
and LastAck body encoding, header combination, size and restoring parse. ControlCreditHeader stays
the entire control frame. Its owner reads fields, resets/sets port credits, then consumes the header
in the original order. Credit selection/accounting and shared grants remain in CBFC callbacks;
notifications, restoration and TriggerTransmit scheduling keep their original order.

LastAck's owner still creates its four-byte body Packet once after the existing identity checks.
The format keeps CNA16/CNA24 width selection, SL1/NLP6, CFG5/VL1, exact 16/18 sizes and all original
input rejection checks. Immediate trace/receive signatures accept mutable pointers for synchronous
restoration; no const-cast or Packet snapshot is used. Copy count, timeouts, receiveNext, physical
failure/detection/confirmation and recovery queue ownership are unchanged. Route enforcement and
failed-link credit/ACK clearing use the LPH modifier and retain the original Packet and state.

## Validation and review

Evidence: `.scratch/packet-header-encapsulation/execution/06/` contains Batch Reuse Map, baseline,
acceptance commands/logs and independent review. Full configured build
`python3.12 ./ns3 build -j 2` passed. Baseline and final suites all passed via
`python3.12 ./ns3 run --no-build 'test-runner --test-name=NAME --verbose'`:

- `unified-bus-flow-control`
- `unified-bus-switch-voq`
- `unified-bus-reliable-rerouting`
- `unified-bus-link-fault-input`

Existing control-frame accounting and LastAck codec fixtures additionally check actual size and
restored bytes. Original credit/piggyback, failure boundaries, wrong/late LastAck, endpoint, timeout,
retry/forwarding and occupancy assertions remain. Independent standards/spec review has no open
findings; diff check passed. No Header serialization, protocol logic or link scheduling was changed.
Frozen credit and LastAck scene/fixture comparisons remain due in 07. No runtime speedup claimed.

## Knowledge Sources

Approved design/tickets/issue 06, CONTEXT.md, ADR 0029, active CBFC/datalink/LastAck/switch paths and
existing recovery fixtures. `dev-knowledge/specification/` remains absent; no unavailable PDF was
claimed as inspected.
