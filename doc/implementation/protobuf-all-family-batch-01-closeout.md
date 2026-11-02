# Ticket 01 closeout

Implementation commit: `ac7bf277e` (`test(trace): establish complete protobuf baseline and replay`).
Tools remain at `2e107ba4910c3ad3689ff87797982306f1c67e0a`; no gitlink change was needed.

All ticket-01 acceptance evidence is complete. The frozen input/evidence/schema/source
anchors are verified; complete production Python analysis and real CSV export preserve
736 streams, 265953028 logical records, every CSV hash and both reports. CPU/wall/RSS,
original-source checks, normal publication and 300-second challenge failures are recorded.
The real Port/Queue replay and all registered repetitions pass typed and CSV comparison.
The 18-family nonempty historical inventory identifies the 5 present in the large case
and the 13 requiring separate future encoding evidence.

The separate review cycle closed all harness findings. Three resource/timeout tests,
two existing summarizer tests and 49 frozen-tools compatibility tests pass. A test-only
procfs teardown race, the interrupted initial baseline, the old supervisor/provenance
boundary and historic negative results remain visible. The compact evidence archive and
large local outputs are indexed in the [report](../benchmarks/protobuf-all-family-batch/01/report.md).

The implementation commit succeeded. Git's automatic housekeeping reported an already
invalid `refs/codex/turn-diffs/checkpoints/...` object and failed repacking; this is the
same repository-history limitation previously noted by the control evidence. No refs,
history or GC files were repaired. Subsequent local commits disable automatic GC for
that invocation, avoiding unrelated background housekeeping.

Ticket 02 may now start after this closeout commit. No new-format writer/reader,
four-mode acceptance, Protobuf OFF build, default switch or collection CPU improvement
is claimed. Those remain the unchanged downstream gates.
