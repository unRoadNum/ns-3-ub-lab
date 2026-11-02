# Complete QueueBatch Python baseline and real-record replay

Date: 2026-11-01, America/Adak. Ticket 01 evidence; no new trace encoding or
collection-performance improvement is claimed.

The frozen QueueBatch control was processed completely by its matching production
Python tools. The real CSV export contains all **736 streams and 265,953,028
records**, totalling **11,736,029,548 bytes**. Every file's byte count, SHA256 and
logical count matches the original frozen view. Both statistical reports match
the production legacy parser run on that entire exported view, byte for byte.
Original raw, case inputs, schema, canonical and copied tools remained unchanged.

## Complete offline measurements

| Phase | Wall s | User + system CPU s | Peak RSS MiB | Result | 300 s challenge |
| --- | ---: | ---: | ---: | --- | --- |
| Production Protobuf analysis | 799.821 | 799.36 | 366.414 | complete | not met |
| Production full CSV export | 1207.795 | 1206.97 | 44.949 | complete | not met |
| Legacy analysis of complete CSV view | 79.800 | 79.58 | 361.516 | complete | met |

Analysis reports 4,032 tasks, complete packet timestamp information and 512
port-directions. These are single descriptive measurements, not stable speedup
claims. The old QueueBatch collection CPU of 240.90 s remains an old single
observation and will not serve as the new collection comparison's denominator.
The primary raw input is 3,086,992,999 bytes including required schema/manifest.

Python is 3.12.3 with protobuf 7.35.1, pinned to CPU15. The tools pin is
`e4167b16a10bdeec1df53cecc1a4ae299806f697`; the control main pin is
`87d6a74589365d207f16601d8e2dbb0227f7a3b5`. Exact argv, environment, resources,
per-file evidence and reports are in the linked JSON and archive below.

## Method and retained limitations

The launcher, tools and required scripts were checked from README/QUICK_START.
Preparation verified the frozen evidence index, exact input hashes, raw inventory,
schema and canonical. Matching tools were copied with `git archive`; the reference
checkout and old outputs were read-only. A shared exclusive flock covered the
whole measurement sequence and final verification. Each command had a 3,600 s
watchdog, a 16 GiB output budget and an 8 GiB free-space reserve. No native helper
performed analysis or export; the production Python commands published complete
results themselves. The normal export wrote the complete CSV files to disk.

The first attempt was externally interrupted before measurements/reports completed.
Its staging and logs remain; it is not a timeout or a completed baseline. The
execution environment changed before the valid retry: `/tmp` and its lock path
were absent and available filesystem space changed from about 36 to 258 GiB.
The required lock was recreated, versions/dependencies rechecked, and a fresh
package used. The interrupted attempt is not compared for performance.

The valid retry started before live budget monitoring and wrapper provenance were
hardened. Its old production tools and command supervisor remained unchanged
during execution. Initial provenance is preserved, and a clearly marked
[supplemental audit](supplemental-launch-audit.json) binds both view oracles to the
verified original evidence tar, records the reconstructed launch wrapper and
retained old helper, and distinguishes later changes. This run used static budget
preflight, repeated free-space observations and final output-budget checks; it did
not retroactively use the later live monitor. Future prepared runs check exact
driver/helper hashes and enforce the budget while running. These wrapper changes
do not change the frozen production reader or its successful measured CLI work.

Old negative results remain: the original 300 s analysis/export attempts were
incomplete; original one-row QueueBatch replay grew 46.37%; complete native-helper
view hashes were oracles, not production Python completion. No historical fixture
or report was regenerated to conceal a difference.

## Real-record collection replay

Production Python extracted the first 65,536 records of each real
`PortTrace_node_0_port_0` and `QueueTrace_node_0_port_0` stream. The extractor
retains typed JSON, exact expected CSV, private binary input, original stream
metadata, selection range and hashes. Its bounded source status is unchecked;
the separate full baseline establishes complete archive validation.

The C++ helper reads that private typed input and calls the existing recorder.
It does not decode Protobuf input or implement an offline acceleration kernel.
Each family/format has exactly five outputs and five measurement entries. All
1,310,720 output records, presence values and stream order match, and every
complete CSV view matches its original hash. CPU includes Initialize, Record,
Finalize, manifest publication and Release; input loading is outside that inner
boundary. Full helper-process CPU/wall/RSS is recorded separately.

| Family | Representation | Archive bytes per repetition | Inner CPU median ms |
| --- | --- | ---: | ---: |
| Port | CSV | 1590205 | 5.996 |
| Port | PB v1 | 746936 | 4.115 |
| Queue | CSV | 3362176 | 10.466 |
| Queue | PB v1 | 2844682 | 8.335 |

PB sizes include schema/manifest. These short replay measurements are descriptive;
they do not replace a matched complete simulation collection comparison.

## Verification, review and artifact boundary

- The pinned tools' 49 Protobuf/history/recovery/QueueBatch tests passed.
- All three resource-supervision tests passed, including actual sparse-file budget
  breach, monitor-query failure and inner-timeout grandchild cleanup. The initial
  test run exposed a `/proc` disappearance race in its stopped-child assertion;
  that failure is retained, and the corrected narrow rerun passed.
- The existing two benchmark-summary regressions passed. Main/tools source patches
  from the frozen evidence both apply-check against the declared starting points.
- The final hardened replay passed, with real CSV and typed comparisons for every
  registered repetition. Its helper compiled with `-Wall -Wextra -Werror` against
  the existing pinned-source v1 library; source/build/dependency identities are saved.
- Independent Standards and Spec reviews found no remaining code defects after
  repetition, process-group, oracle and provenance checks were strengthened.

The [18-family anchor inventory](../historical-anchors.json) contains nonempty
historic production fixtures for all families. The large workload contains only
Task, Packet, Port, Queue and Lifecycle; the other 13 remain explicitly outside
that workload's coverage. New encoding coverage is still pending.

Compact artifacts:

- [Baseline results](baseline-results.json), [all verified views](verified-views.json),
  [report hashes](report-inventory.json), [baseline provenance](baseline-provenance.json).
- [Replay results](replay-results.json), [format anchors](format-version-anchors.json),
  [artifact index](artifact-index.json), [evidence archive](evidence.tar.gz).
- Exact old inputs and patches: `control-inputs.tar.gz`, `control-inputs-sha256.json`,
  `control-source-main.patch`, `control-source-tools.patch`, with the original
  trusted `control-artifact-index.json` retained.

The compact archive contains frozen tools, complete resource/command logs, original
input/raw inventories, both final reports, source snapshots, interrupted/failing
attempt evidence, and bounded real replay inputs/expected views/first PB outputs.
It excludes the 11 GiB full CSV view and old full raw, whose exact local paths are
in the artifact index. All large local outputs remain available; no old data was
deleted. Reproduction commands are in the [parent guide](../README.md).

## Knowledge Sources

- ADR0033, `doc/protobuf-trace-fields.md`, and frozen version 1/1 fixtures: inherited
  field, CSV, presence, ordering and completion semantics.
- The pinned QueueBatch report, inputs, patches and archive: version 2/2 anchor,
  exact original case and retained limitations.
- `trace-observability.md` and `controlled-experiment-method.md`: fixed evidence,
  preregistration, output/resource boundaries and visible negative results.
- `dev-knowledge/specification/` was unavailable; this ticket adds no protocol
  interpretation and does not claim to have consulted it.
