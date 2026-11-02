# Lifecycle/rerouting and complete18-family evidence

Ticket06 gates pass;6/9 implementation stages are ready for closeout. All18 development families
have current nonempty production recording, real column blocks, normal Python views, original CSV
references and recovery proof. OrdinaryPB1/1 and projectCSV default remain unchanged. Four-mode
closure, full new265M-record Python processing and formal performance/default release are pending.

Lifecycle retains ns time, original enums, ownerNode/ownerSequence and signed INT64_MIN counters.
Rerouting preserves original sentinel presence versus0, LastAck/ownership and all occupancy stages.
Private owned reconstruction/test rows project into old native record serializers; actual append
keeps existing borrowed observations. No new native archive decoder, protocol/ledger/sampling/
gate/summary/callback algorithm or recorder API was introduced. Whole-block time/column/domain
validation completes before first row exposure. Existing normalization and recovery stay shared.

Actual before/after lifecycle level cases retain every original CSV, metadata and canonical hash.
The existing LastAck scenario retains raw CSV, occupancy summary, both reports and canonical; its
independent checker passes both readable v1/v3 cases. Default callback CSV stays byte-identical.
Repeating old callback bodies1025 times produces Lifecycle2051 rows including final destroy,
rerouting2050 and occupancy4100. Summary remains four original stage rows. Both production teardown
codecs retain the final event, close exactly once and publish idempotent manifests.

Native tests cover1/1024/1025, raw/tail/column, native ns/ps extremes and delta overflow, same-time
order, owner transfer, enum/width/domain, signed counters, sentinel0/absence, open UTF8/quoted text
and large labels. Wrong owner/enum/column/mask/index/range/storage/time unit and truncation reject
the complete bad block; recovery stops before it and quotas still validate bad suffixes. Shared
budget fixtures measure normal reserve/pressure/peaks within1MiB and immediate exact zero current
payload/reserve after oversized rerouting/occupancy strings, then Finalize zero. RSS is separate.

Legacy native rerouting CSV does not escape comma/newline labels. That preexisting production
surface is unchanged. Representable Unicode labels compare actual native CSV/v1/v3 bytes; separate
delimiter-bearing native1025-row fixtures compare strict binary fields and complete CSV bytes
against old v1 Python export. No legacy encoder change or relaxed new-domain check was used.

Each replay row below uses1025 ordered real records and exactly five repetitions. Archive totals
include raw/schema/manifest and all framing/footer. Complete CSV bytes and binary fields match;
the shared probe also validates original values. CPU includes Initialize/Record/Finalize/manifest/
Release, excludes input loading; RSS includes input. These are descriptive bounded replays.

| Family | Format | Archive B | Median replay CPU s | Process peak RSS KiB |
| --- | --- | ---: | ---: | ---: |
| Lifecycle | csv | 78044 | 0.000418 | 22768 |
| Lifecycle | protobuf | 57785 | 0.000196 | 23184 |
| Lifecycle | protobuf-batch | 48099 | 0.000233 | 23072 |
| ReliableRerouting | csv | 214563 | 0.000572 | 22924 |
| ReliableRerouting | protobuf | 132094 | 0.000251 | 22856 |
| ReliableRerouting | protobuf-batch | 107309 | 0.000418 | 23032 |
| ReliableReroutingOccupancy | csv | 130266 | 0.000376 | 22452 |
| ReliableReroutingOccupancy | protobuf | 101886 | 0.000236 | 23064 |
| ReliableReroutingOccupancy | protobuf-batch | 56728 | 0.000266 | 22996 |

All three archive totals fall versus v1, while all three v3 CPU medians rise. Negative CPU results
remain visible. No whole-simulation improvement, stable performance or all-workload claim is made;
the later matched QueueBatch comparison remains a hard release gate.

The table below uses current3/3 producer/callback archives, all independently validated complete.
CSV hashes equal actual original native CSV for every stream. Raw stream bytes exclude shared
schema/manifest here; replay totals above include them. These cases are an18-family coverage
audit, not one workload or the large64-host dataset. All18 frozen v1 anchor hashes, schema hashes
and counts remain unchanged; [the audit](coverage-audit.json) records each path/hash/frame and the
producer, recorder, decoder, CSV and recovery suite. PKT/ACK/CONTROL are all included for family4.

| ID | Family | Records | Column blocks | Raw blocks | Stream bytes |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | Task | 498 | 63 | 0 | 5720 |
| 2 | Packet | 1240 | 152 | 77 | 26220 |
| 3 | Port | 8396 | 1289 | 3 | 63244 |
| 4 | AllPacket | 3075 | 51 | 0 | 55674 |
| 5 | Queue | 20864 | 1289 | 1 | 284406 |
| 6 | TPGPhase | 1025 | 17 | 0 | 12954 |
| 7 | PFC | 1025 | 64 | 0 | 17919 |
| 8 | PFC_DYNAMIC | 2050 | 64 | 0 | 23884 |
| 9 | CBFC | 11275 | 128 | 0 | 153832 |
| 10 | DCQCN_MARK | 12300 | 64 | 0 | 261877 |
| 11 | DCQCN_CNP | 2050 | 64 | 0 | 15042 |
| 12 | DCQCN_SENDER | 12300 | 64 | 0 | 474050 |
| 13 | CAQM_ACK | 1025 | 64 | 0 | 18885 |
| 14 | CAQM_SENDER | 1025 | 64 | 0 | 20873 |
| 15 | TP_DEBUG | 1025 | 64 | 0 | 48282 |
| 16 | Lifecycle | 2051 | 11 | 1 | 71321 |
| 17 | ReliableRerouting | 2050 | 34 | 0 | 189762 |
| 18 | ReliableReroutingOccupancy | 4100 | 34 | 0 | 176804 |

Final20 registered commands pass: ON/OFF targeted builds, writer/recorder/five batch tests,
lifecycle/lifecycle-trace/reliable-rerouting suites,90 affected Python tests with native helpers
active,42 reference/parameter checks, every family actual scenario/callback, two replay-oracle
regressions, OFF suites,45 final repetitions across nine helper invocations and the current18 audit.
CMake and tools descriptor bytes are identical; OFF has no libprotobuf dependency. The existing
ON missing-optional-dependency preflight skip remains visible in the recorder log. Native-helper
tests have no skip. Actual four-mode/failure propagation is explicitly later ticket07 work.

Retained failures: new families initially unsupported; collection helper needed direct ns3-core
link; generic native dispatch initially instantiated owned types; legacy ns3 header unused-parameter
warnings under helper-Wextra (installed headers now system includes, helper retains-Werror); one
old helper accidentally used after failed compile; CSV17/18 byte inventory assumed runlog existed;
and a test assumed unescaped legacy CSV could represent comma/newline labels. Each cause was
identified and fixed at its seam, preserving failed logs and old outputs. No unresolved failure
or performance threshold was hidden. All stageA/B/C independent reviews report no actionable defect.

[Provenance](provenance.json), [inventory](inventory.json), [validation](validation.json) and
[reviews](review.md) retain hashes and exact scope. Both source patches apply to their starting
trees. Source/evidence archives include changed main/tools code, ledgers/logs, before/default/final
cases for all families, typed inputs and first-run CSV/v1/v3 replay outputs. All repeated scratch
data and control/historical/unrelated outputs remain. No push/merge/new worktree/delegation occurred.
