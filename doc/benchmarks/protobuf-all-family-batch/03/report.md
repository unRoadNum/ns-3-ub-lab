# Task/Packet development evidence

Ticket03 gates pass. This extends development3/3 to four families; the remaining14 stay explicit
unsupported paths. Ordinary Protobuf remains1/1 and CSV is still default. Formal QueueBatch CPU,
all-family coverage, four-mode acceptance and full new Python processing remain later work.

Three actual TP/CTP/LDST cases ran in CSV/v1/v3. Every raw CSV, canonical result and both automatic
reports match; CSV before/after this ticket is also byte identical. Task/Packet native boundary
fixtures cover1/1024/1025 rows, all18 Packet optionals including0/absent/max, open Unicode labels,
signed time extremes, raw/columns and owner movement. Whole-block validation rejects bad last rows,
dictionary excess, presence/dense/time errors before exposing any row; quota validates the suffix.
Historical1/1 and2/2, CSV quoting and old statistics filtering/formulas remain unchanged.

Each real-prefix replay uses8193 ordered original records and exactly five repetitions. All typed
values and full actual CSV bytes match. CPU covers Initialize/Record/Finalize/publication/Release;
typed input loading is excluded from that clock but remains in process RSS. Bytes include schema,
manifest, framing and footer. These are bounded descriptive comparisons with v1, not formal
whole-simulation acceptance against QueueBatch.

| Family | Format | Archive B | Median replay CPU s | Peak process RSS KiB |
| --- | --- | ---: | ---: | ---: |
| Task | csv | 318701 | 0.001230 | 22616 |
| Task | protobuf | 276893 | 0.000970 | 22692 |
| Task | protobuf-batch | 74350 | 0.000820 | 22868 |
| Packet | csv | 499494 | 0.002159 | 24728 |
| Packet | protobuf | 362444 | 0.001455 | 24724 |
| Packet | protobuf-batch | 113923 | 0.001121 | 24892 |

Final validation: complete ON/OFF builds; writer/recorder/four batch tests;60 Python reader/history/
recovery/batch tests; three-format production checks; seven runner tests (one ON capability skip);
42 parameter/reference tests; runtime catalog query with146 entries and false selector default;
OFF CSV smoke and preserved prior-evidence checks for unsupported PB and development-with-CSV.
The final profile-cache fix reran the42 affected tests. No C++/replay source changed afterward.

Retained failures: expected initial new-family reader red; dictionary-cardinality red; initial
test-runner launcher target misresolution after successful implementation build; stale-catalog
timestamp reds and a separate missing-PYTHONPATH invocation. The initial replay is preserved under
the scratch ledger; final measurements above come from the final build. No threshold was lowered.

[Independent reviews](review.md) found and verified one shared catalog-freshness fix.
[Provenance](provenance.json) and [inventory](inventory.json) hash compact sources/evidence.
Both source patches apply against their recorded bases. The source archive contains changed main
and tools files; evidence includes exact logs/ledgers, before/final production cases, real typed
inputs and first-run CSV/raw archives. All repeated outputs remain new-only in the scratch package.
The original control, historical evidence and unrelated three-way case remain untouched.
