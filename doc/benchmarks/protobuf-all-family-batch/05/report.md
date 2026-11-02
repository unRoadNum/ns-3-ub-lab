# Scalar-family development evidence

Ticket05 gates pass for nine families7–15. Fifteen development families are supported; Lifecycle
and both rerouting families, four-mode/full processing and formal performance remain later work.
OrdinaryPB1/1 and projectCSV default remain unchanged. No protocol/gate/summary/algorithm changed.

Actual old callback bodies repeated1025 times produce10 nonempty streams,1025–12300 rows each and
64 column blocks each. Default before/after CSV bytes match; CSV/v1/v3 typed fields and every CSV
byte match, including category gates, CAQM suppression, actual credit cells and TP-debug gating.
ActualTP/CTP/LDST cases preserve canonical output and both automatic reports across formats.

Native fixtures cover all nine families1/1024/1025, raw/column/tail, exact presence/signed extremes,
quoted UTF8/empty labels, large raw singletons, owner transfer and bad whole-block recovery.
Double bits retain -0, subnormals, extrema, infinities, signed NaN payloads and rounding neighbors;
public six-decimal presentation stays the old contract. Malformed length/mask/dictionary/range/
storage and truncation cases expose no row from the bad block. Shared budget fixtures verify
normal reserve/pressure/peaks within1MiB, exact zero current payload/reserve immediately after large
CBFC/TP-debug records, and Finalize release. RSS is measured separately from accounting bounds.

Each row below uses1025 ordered real callback records and exactly five repetitions. Complete CSV
bytes, binary presence and original raw double bits match. Bytes include raw/schema/manifest and
framing/footer. CPU includes Initialize/Record/Finalize/publication/Release, excludes input loading.
RSS includes input. This bounded replay does not replace the formal matched QueueBatch simulation.

| Family | Format | Archive B | Median replay CPU s | Process peak RSS KiB |
| --- | --- | ---: | ---: | ---: |
| Pfc | csv | 49244 | 0.000196 | 22728 |
| Pfc | protobuf | 44463 | 0.000193 | 23092 |
| Pfc | protobuf-batch | 26961 | 0.000161 | 22924 |
| PfcDynamic | csv | 33421 | 0.000179 | 22604 |
| PfcDynamic | protobuf | 36793 | 0.000207 | 22732 |
| PfcDynamic | protobuf-batch | 21844 | 0.000167 | 22816 |
| Cbfc | csv | 46195 | 0.000232 | 22760 |
| Cbfc | protobuf | 45095 | 0.000221 | 22692 |
| Cbfc | protobuf-batch | 25146 | 0.000195 | 22852 |
| DcqcnMark | csv | 46354 | 0.000336 | 22520 |
| DcqcnMark | protobuf | 41652 | 0.000174 | 22812 |
| DcqcnMark | protobuf-batch | 34122 | 0.000168 | 22660 |
| DcqcnCnp | csv | 24124 | 0.000129 | 22656 |
| DcqcnCnp | protobuf | 31151 | 0.000193 | 22868 |
| DcqcnCnp | protobuf-batch | 18192 | 0.000156 | 22872 |
| DcqcnSender | csv | 98699 | 0.000487 | 22900 |
| DcqcnSender | protobuf | 75479 | 0.000235 | 22876 |
| DcqcnSender | protobuf-batch | 51988 | 0.000213 | 22848 |
| CaqmAck | csv | 38995 | 0.000174 | 22520 |
| CaqmAck | protobuf | 36270 | 0.000172 | 22964 |
| CaqmAck | protobuf-batch | 27999 | 0.000170 | 22736 |
| CaqmSender | csv | 44128 | 0.000187 | 22632 |
| CaqmSender | protobuf | 36276 | 0.000201 | 22848 |
| CaqmSender | protobuf-batch | 29096 | 0.000170 | 22848 |
| TpDebug | csv | 105765 | 0.000342 | 22588 |
| TpDebug | protobuf | 72145 | 0.000221 | 22908 |
| TpDebug | protobuf-batch | 54230 | 0.000225 | 22808 |

All nine archive totals fall versus v1. FinalTP-debug CPU rises from.000221 to.000225s; other final
medians fall. Initial Mark/CAQM/TP-debug negative samples remain in the evidence archive. At this
submillisecond scale these are descriptive observations, with no stable performance claim.

Final ON/OFF targeted builds, five batch tests, recorder/writer,76 affected Python tests,42 reference/
parameter checks, actual callback/runner tests, two replay-oracle regressions, OFF suites and final
135 replay repetitions (27 helper invocations) pass. Descriptor bytes match exactly; OFF dependencies contain no libprotobuf.
The final native Python suite has no native-helper skips; existing ON optional-dependency preflight
skip remains visible in its recorder log. Four-mode release gates are explicitly not covered here.

Retained failures: initial missing ScalarBatch/unsupported kinds; a test wrongly equating legacyCSV
empty reason with binary presence; upb repeated uint64 rejecting a test bool; and two reusable
replay-oracle regressions for present-empty CBFC reason and matching NaN presentation. The checker
now retains exactCSV bytes/full count, strict binary presence and strict raw-double bits, allowing
NaN only in public field equality. Both independent reviews confirm the sameP2 issue resolved.
Production CSV/float semantics were not changed. All failed logs and initial results remain.

[Reviews](review.md), [provenance](provenance.json) and [inventory](inventory.json) record sources,
patches, hashes and completion. Both patches apply to their starting trees. Archives retain changed
main/tools source, logs/ledgers, before/after/default and final real cases, typed inputs and first
CSV/v1/v3 replay outputs. All repeated scratch outputs, original controls/history and unrelated
threeway data remain untouched. No push/merge/new worktree/delegated implementation occurred.
