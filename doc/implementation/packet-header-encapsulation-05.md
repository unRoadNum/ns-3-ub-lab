# Packet header encapsulation 05: LDST

> Historical source evidence imported from `7d569d914`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

Status: completed. Implementation: `11bfe446`. Pre-refactor source: `305f9204`.
This document is the separate closeout commit.

LDST Api and direct endpoint now share one request/response description and encoder. The format
owns compact TA, CNA16/CNA24 and LPH combination, restoring parse, pure size and explicit header
consumption. Address conversion/validation reuses existing helpers. Temporary legacy test helpers
delegate to the single implementation and are scheduled for removal in 07.

Owners retain payload preparation and copies, LOAD's existing payload/encodedLength behavior,
request IDs, salt/progress, inflight tracking, tags, delayed execution and completion. Explicit
consumption retains the original receive payload stage; tracePacketSize remains the length before
MAETAH removal. Responses preserve reverse addresses, request CFG, ACK/VL and routing. The legacy
CFG6 receive fallback still responds in CFG9. Switch observation restores the actual decoded CNA
Header, including CCI, instead of reconstructing it from summary fields or retaining a snapshot.

## Validation and review

Evidence: `.scratch/packet-header-encapsulation/execution/05/` contains Batch Reuse Map, baseline,
acceptance commands/logs and independent review. Full configured build
`python3.12 ./ns3 build -j 2` passed. Baseline and final suites all passed via
`python3.12 ./ns3 run --no-build 'test-runner --test-name=NAME --verbose'`:

- `unified-bus-ldst-cfg`
- `unified-bus-ldst-lifecycle`
- `unified-bus-target-execution`
- `unified-bus-switch-voq`

Existing Api/endpoint roundtrip fixtures additionally check actual request/response size, parsed
payload offsets and exact header restoration. Independent original size/payload/header assertions,
CCI/tag observation and delayed explicit-payload tests remain. Standards/spec review has no open
findings; diff check passed. No Header serializer, reserved field or endpoint algorithm changed.
Frozen LDST scenario and port-byte comparisons remain due in 07; no runtime improvement is claimed.

## Knowledge Sources

Approved design/tickets/issue 05, CONTEXT.md, ADR 0023, active LDST Api/endpoint and CNA helpers,
and the existing CFG/CCI/target fixtures. `dev-knowledge/specification/` remains absent; no
unavailable specification PDF was claimed as inspected.
