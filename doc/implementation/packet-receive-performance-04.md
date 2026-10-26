# Synchronous link-header modifier

> Historical source evidence imported from `d1eb3a967`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

Ticket 04 starts at `67f89a16a16b9102eb347659d148c99e5fd74aa6` and implements C1/C2/A5.
The existing `RemoveHeader → modifier(header) → AddHeader` body moves from the control translation
unit to a small header function template. It invokes the callable once synchronously and stores
neither callable nor Header reference. Callback early return still reaches AddHeader.

The five caller bodies are byte-unchanged from fixed B: piggyback attach, dedicated restore,
shared restore, force-shortest routing and old-link piggyback cleanup. Null checks, credit choice,
debit/refill, notifications, last-VL update and ScheduleNow retain their old order. The old
std::function overload is removed. ModifyRtpNetwork and unconditional header writeback are unchanged.

## Reuse and validation

The existing flow-control restore fixture was extended through public callbacks and admission
checks: low-index reserved VL refills first, the next return fills the remaining deficit, excess
returns become shared credit, and reprocessing a cleared piggyback cannot return credit twice.
These assertions pass on the original std::function path before template migration.

The original body is reused verbatim, with only its callable parameter/template placement changed.
Independent source review verifies exactly five call sites and no diff in ub-cbfc.cc or ub-switch.cc
against fixed B. No standards/spec findings; runtime acceptance passed.

B is built independently at
`/home/luosichen/.codex/worktrees/receive-perf-b/packet-header-encapsulation`, fixed to
`7d569d914b64040644de8e378d94a5c2143b4f1d`, tools
`0fec3aedb7fe778b8282a5a1257a262a80d3029d`. Release, examples/tests/MPI/MTP OFF, build -j2.
Raw logs/commands: `.scratch/packet-receive-performance/evidence/04/` and `commands.jsonl`.
This structural check is not an end-to-end speedup measurement.

## Knowledge Sources

Approved spec C1/C2/A5 and ticket 04; B's control modifier and five active callers; existing
flow-control/recovery fixtures; CONTEXT.md and repository implementation workflow.
`dev-knowledge/specification/` is unavailable; no protocol PDF was treated as inspected.

## Release structural evidence

B and optimized release objects were inspected with `objdump -drC --no-show-raw-insn`.
B's TryAttachPiggybackCredit has a 0x18-byte allocation, the matching std::_Function_handler
manager/delete path and an out-of-line std::function ModifyLink call. The optimized function has
none of these symbols/relocations. This check concerns this capture only, not all CBFC allocations.
Raw function disassemblies and object/source SHA256 metadata are saved in
`.scratch/packet-receive-performance/evidence/04/{B,optimized}-cbfc-object*`.

## Final validation

2026-10-22: `python3.12 ./ns3 build -j2` PASS for all configured targets.
Sequential `python3.12 ./ns3 run --no-build 'test-runner --test-name=unified-bus-<suite> --verbose'`
PASS for flow-control, reliable-rerouting, routing-modes and switch-voq (4/4).
Separate review against the start commit and fixed B found no undeclared behavior change,
reordered callback/state/timer operation, duplicated implementation or ownership change.

## Closeout

Implementation commit: `b90c481419852fa9f8a9d0aa32e41643e913869f`. Ticket 04 complete; full configured build, four
acceptance suites, separate review and closure-allocation structural checks passed.
End-to-end runtime effects remain for ticket 05.
