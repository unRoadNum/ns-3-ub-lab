# AllPacket/TPG development evidence

Ticket04 gates pass. Development3/3 now supports six families;12 remain later work. Ordinary PB1/1
and CSV default are unchanged. This is not four-mode, full processing or formal performance release.

Actual TP/LDST runner cases pass CSV/v1/v3 comparison of every CSV byte, canonical output and both
automatic reports. Before/after CSV and canonical match. Actual private callback implementations
produce1025 rows each of PKT/ACK/CONTROL/TPG; all typed fields and real CSV bytes match. Each stream
has17 column frames (including the tail), showing early pressure boundaries under the shared owner.
The callback fixture follows existing test friendship/global restoration; no packet parser oracle,
protocol behavior or subscription gate changed.

Native fixtures cover1/1024/1025, raw/columns, empty/single/multiple hops, optional0/absent/max,
uint64 UID, signed ps/ns extremes, quoted Unicode/empty labels,40k-hop/member arrays, large strings,
near-target sparse zero-node paths and owner movement. Whole blocks reject bad lengths, leftover
flat values, indexes, masks, endpoint/dense shapes and original domains before exposing rows.
Public recovery and quota suffix validation remain intact.

Each replay below uses1025 ordered real callback records and exactly five repetitions. Every typed
field and actual full CSV byte matches the production view. Archive bytes include all raw/schema/
manifest/framing/footer. CPU covers Initialize/Record/Finalize/publication/Release, excluding input
loading; RSS includes input. These descriptive v1 comparisons do not replace the final matched
whole-simulation comparison with QueueBatch.

| Family/stream | Format | Archive B | Median replay CPU s | Peak process RSS KiB |
| --- | --- | ---: | ---: | ---: |
| AllPacketPKT | csv | 37419 | 0.000480 | 22476 |
| AllPacketPKT | protobuf | 38632 | 0.000238 | 22580 |
| AllPacketPKT | protobuf-batch | 31853 | 0.000248 | 22536 |
| AllPacketACK | csv | 48694 | 0.000497 | 22640 |
| AllPacketACK | protobuf | 47857 | 0.000242 | 22820 |
| AllPacketACK | protobuf-batch | 32006 | 0.000268 | 22824 |
| AllPacketCONTROL | csv | 38444 | 0.000505 | 22476 |
| AllPacketCONTROL | protobuf | 34544 | 0.000248 | 22788 |
| AllPacketCONTROL | protobuf-batch | 27611 | 0.000231 | 22584 |
| TPGPhase | csv | 39986 | 0.000259 | 22416 |
| TPGPhase | protobuf | 44311 | 0.000200 | 22824 |
| TPGPhase | protobuf-batch | 24285 | 0.000165 | 22756 |

PKT and ACK bounded CPU increases are retained; CONTROL/TPG decreases. All byte totals decrease.
No throughput, protocol or collection-strength threshold was changed to obtain these results.

Final validation passes complete ON/OFF builds, writer/recorder/five batch tests,66 Python checks,
42 parameter/reference checks, OFF recorder/batch suites, exact descriptor comparison and no OFF
libprotobuf dependency. Native Python verification peak RSS43036KiB is separate from accounting.
The focused budget fixture observes normal reservation/pressure/peaks <=1MiB, then exact zero
current payload and temporary reserve immediately after each oversized record, and zero Finalize.

Retained failures include relative fixture CLI path resolution, initial unsupported new classes,
private callback compile access (fixed with narrow test friendship), a TPG pressure fixture too
short to exercise pressure, large old-CSV stdlib field cap, test-local csv-module shadowing, and a
postcheck matching the word protobuf in the output-directory path. The legacy CSV counterpart
fixture temporarily raises its configurable field cap and restores it; production defaults and new
Protobuf limits remain unchanged. The dependency check now examines library names. The latest
completed checks reuse prior successful builds/unchanged simulations; every failed ledger remains.

[Independent reviews](review.md) verified the stronger immediate-release assertions and CSV fixture
fix. [Provenance](provenance.json) and [inventory](inventory.json) hash sources/evidence. Both source
patches apply to their recorded bases. Source archive contains changed main/tools files; evidence
contains logs/ledgers, before/final runner and callback cases, real typed inputs and first-run
CSV/raw archives. All repeated scratch results and original control/historical data are preserved.
