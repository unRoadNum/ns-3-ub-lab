# Packet header encapsulation 04: CTP

> Historical source evidence imported from `7d569d914`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

Status: completed. Implementation: `49a488ec`. Pre-refactor source: `99103b5c`.
This document is the separate closeout commit.

UbPacketFormat owns CFG6 DATA encoding, pure size calculation, carrier/base/extension parsing and
shared CNA protocol observation. Encoding and sizes share the TA plan and NTH padding calculation.
Queued complete packets retain direct GetSize. Owner payload preparation, explicit fragment offsets,
tags, salt/progress, registry validation and request matching remain in place. The unused private
AddCtpNetworkHeaders dummy builder was removed after verifying there were no callers.

The receive path restores actual decoded Header objects without a full Packet observation copy.
Carrier parsing precedes the original registry/ingress checks. CNP still returns before DATA padding
or TA parsing. DATA base parsing precedes owner RCID/TASSN lookup, response profile, peer/Entity/VL,
port and opcode validation; the owner then supplies its rule-derived extension plan. Payload/TAID
checks, counters, traces and completion keep their original order. Explicit business payload
retention extracts only the verified payload. The existing bounded padding fragment (at most three
bytes) is used synchronously for removal/restoration and never enters parsed values. No generic
rollback, callback resolver or payload-view lifetime framework was added.

## Validation and review

Evidence: `.scratch/packet-header-encapsulation/execution/04/` contains baseline/acceptance commands,
logs, Batch Reuse Map and independent review. `python3.12 ./ns3 build -j 2` passed after migration
and after the review correction preserving the old rule-before-RCID error check.
All nine baseline and final suites passed using
`python3.12 ./ns3 run --no-build 'test-runner --test-name=NAME --verbose'`:

- `unified-bus-transaction-header-codecs`
- `unified-bus-transaction-rules`
- `unified-bus-ctp-transaction`
- `unified-bus-ctp-input`
- `unified-bus-ctp-endpoint`
- `unified-bus-ctp-lifecycle`
- `unified-bus-transaction-extensions`
- `unified-bus-atomic`
- `unified-bus-target-execution`

The existing CFG6 production header fixture now also checks size, staged parse payload length and
exact restoration, retaining its independent old field assertions. Independent standards/spec review
has no open findings; diff check passed. Frozen CTP case and fixture byte comparison remains due in
07. No Header serializer, reserved-bit behavior, protocol algorithm or CTP CNP sending was changed.
No runtime improvement is claimed.

## Knowledge Sources

Approved design/tickets/issue 04, CONTEXT.md, ADRs 0030/0031, active CTP/switch code and shared full
TA codecs/rules. `dev-knowledge/specification/` remains absent; no unavailable PDF was inspected.
