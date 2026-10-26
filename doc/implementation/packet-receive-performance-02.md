# LDST terminal receive consumption

> Historical source evidence imported from `d1eb3a967`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

Ticket 02 starts at `4ef8f196951ed47c565b56033f03bbc2bfe9afdb` and implements R1/R3/R5.
`BuildRemoteRequestContext` and `RecvResponse` now consume their compact header chain once.
Both observation and receive reuse the old reader; observers still restore the actual CNA header.
The obsolete parse-then-RemoveAtStart wrappers are removed.

CFG7/CNA24 and CFG9/CNA16 selection, historical CFG6 fallback, LOAD payload/encoded length and
response routing remain unchanged. `tracePacketSize` is sampled before compact MAETAH removal;
`requestBytes` and response tracing use the payload stage. Existing payload Copy and delayed
response context continue owning the bytes independently.

## Reuse and validation

The original request and response reader bodies were extracted unchanged first. The production
`unified-bus-ldst-cfg` suite passed before connecting terminal consumers. Additional assertions in
that existing fixture also passed on the pre-migration path: request trace is 76/524 bytes for
LOAD/STORE, and delayed execution retains payload bytes, length and UID.

2026-10-22: `python3.12 ./ns3 build -j2` PASS for all configured targets.
Sequential `python3.12 ./ns3 run --no-build 'test-runner --test-name=unified-bus-<suite> --verbose'`
PASS for ldst-cfg and ldst-lifecycle (2/2). Expected subprocess rejection tests emit fatal diagnostics
but the suites exit successfully; these are intentional invalid-route/configuration checks.
Commands and logs: `.scratch/packet-receive-performance/commands.jsonl` and `evidence/02/`.

## Separate review

Reviewed against the start commit and fixed B: header/network order and actual restoration are
identical; only terminal restoration and the final duplicate consumption disappear. Business
callbacks, port/address selection, payload Copy, response delivery and trace ordering are unchanged.
No second compact parser, rule table or packet view was added; no obsolete consume references remain.
Standards/spec review: no findings; both runtime suites pass with no unexplained differences.

## Knowledge Sources

Approved receive-performance design and ticket 02; existing LDST production/fixture paths; ADR 0023
CFG7/NLP4 extension and ADR 0032; CONTEXT.md. The unavailable `dev-knowledge/specification/`
PDF was not treated as inspected evidence.

## Closeout

Implementation commit: `084c4c74737d8ec876d01338b2360fd8292e36d0`. Ticket 02 complete; all acceptance checks and
separate review passed. CTP and CBFC remain for the following tickets.
