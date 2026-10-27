# CTP terminal receive consumption

> Historical source evidence imported from `d1eb3a967`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

Ticket 03 starts at `6cd5354b0f3da44360d3988423ebe1c1d6141bd3` and implements R1/R4/R5.
The service consumes the existing switch transfer copy through carrier, DATA padding/base and
owner-selected TA extensions. It preserves the carrier/Entity/port checks and CNP return before
DATA processing. Padding uses the original complete wire size, excludes LPH from alignment, and
retains the existing bounded zero-byte validation fragment.

Exact RCID/TASSN lookup and peer/Entity/VL/port/profile/opcode validation still precede extension
and payload/taskId checks and completion. Rejection leaves outstanding requests unchanged while
allowing partial input consumption. Successful DATA leaves only payload. Explicit payload uses a
Copy of that remaining packet and removes the internal marker on the saved copy, retaining the
original independent ownership boundary. No transaction rules, sender encoding or switch copy changed.

## Reuse and validation

The original padding block was minimally extracted first and called by the old restoring reader.
The original wire-format and ctp-transaction suites passed before connecting terminal callers.
The added TAACK consumption assertion failed on the original receiver (28 bytes remained).

Existing fixtures cover all padding widths, malformed input, exact response identity, Atomic,
late/duplicate responses and delayed target execution. The full-segment fixture now retains nonzero
explicit WRITE bytes through a delayed executor and verifies original slices, payload length and
marker removal. Invalid-response tests also assert partial consumption alongside their existing
unchanged-window/outstanding/completion checks.

2026-10-22: `python3.12 ./ns3 build -j2` PASS for all configured targets.
Sequential `python3.12 ./ns3 run --no-build 'test-runner --test-name=unified-bus-<suite> --verbose'`
PASS for transaction-header-codecs, transaction-rules, wire-format, ctp-transaction, ctp-input,
ctp-endpoint, ctp-lifecycle, transaction-extensions, atomic and target-execution (10/10).
Raw commands/logs: `.scratch/packet-receive-performance/commands.jsonl`, `evidence/03/` and
`evidence/03-extraction/`.

## Separate review

Reviewed against the start commit and B: carrier failure restoration is unchanged for observers;
padding error strings/branch order and complete-length alignment are preserved. CNP cannot enter
DATA padding/base work. Owner matching and all completion-affecting checks retain their order;
only valid input reaches response completion. Existing switch transfer copy, payload lifetime,
trace sizes, field values and callback/state ordering remain. Direct injection fixtures use fresh
packets or independent copies. No duplicated parser/rule or packet-owning parsed value was added.
No standards/spec findings; all runtime acceptance passed with no unexplained protocol difference.

## Knowledge Sources

Approved receive-performance spec and ticket 03; CONTEXT.md; ADRs 0030/0031/0032; B's carrier,
padding, full TA codec, service and existing production-boundary fixtures. No unavailable
`dev-knowledge/specification/` PDF is cited as inspected.

## Closeout

Implementation commit: `3aa09af4b81eceefad6ca90a4520fa0dc55e46e2`. Ticket 03 complete; full configured build, ten
acceptance suites and independent review passed. No CTP-specific runtime speedup is claimed.
