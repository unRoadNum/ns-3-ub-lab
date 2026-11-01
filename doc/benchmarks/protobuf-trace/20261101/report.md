# Protobuf trace performance observations

Source: immutable planned matrix, per-case measurements and full content comparisons.
Collection wall time covers launch through exit. Warmups and support cases are excluded from primary summaries.

| Block | Treatment | n | Wall median [min,max] s | Raw bytes | Bytes/event | Analysis median s |
| --- | --- | --- | --- | --- | --- | --- |
| clos-balanced | candidate-csv | 5 | 3.3842 [3.2402, 3.6766] | 161468364 | 42.29 | 1.1341 |
| clos-balanced | protobuf | 5 | 3.1373 [3.1170, 3.3269] | 126310965 | 33.08 | 17.9353 |
| clos-balanced | baseline-csv | 5 | 3.3938 [3.3449, 3.7993] | 161468364 | 42.29 | 1.0759 |
| clos-detailed | candidate-csv | 5 | 4.7598 [4.4243, 4.7899] | 191788821 | 47.44 | 1.1387 |
| clos-detailed | protobuf | 5 | 4.2169 [3.9391, 4.2982] | 149293589 | 36.93 | 20.7405 |
| clos-detailed | baseline-csv | 5 | 4.6981 [4.4872, 4.9171] | 191788821 | 47.44 | 1.0859 |

## Pre-registered comparisons

- clos-balanced/candidate-csv: `matched`; {"classification": "matched", "median_byte_reduction_percent": 0.0, "median_wall_reduction_percent": 0.2830002887693306, "paired_wall_ratios": [0.9971699971123067, 0.9686716529407118, 0.9771765404116942, 0.9857272436123332, 0.9492856241564731], "raw_bytes_reduced": false, "space_classification": "matched", "time_classification": "inconclusive", "time_ranges_separated": false}
- clos-balanced/protobuf: `matched`; {"classification": "matched", "median_byte_reduction_percent": 21.77355249601711, "median_wall_reduction_percent": 7.558529293323413, "paired_wall_ratios": [0.9244147070667659, 0.9326609419300275, 0.9184374729038447, 0.89196425185659, 0.8698161410751292], "raw_bytes_reduced": true, "space_classification": "matched", "time_classification": "matched", "time_ranges_separated": true}
- clos-detailed/candidate-csv: `matched`; {"classification": "matched", "median_byte_reduction_percent": 0.0, "median_wall_reduction_percent": -1.3138577182395528, "paired_wall_ratios": [1.0221644398145902, 1.0131385771823955, 0.9947682451197198, 1.0201781042721554, 0.8997778627452155], "raw_bytes_reduced": false, "space_classification": "matched", "time_classification": "inconclusive", "time_ranges_separated": false}
- clos-detailed/protobuf: `matched`; {"classification": "matched", "median_byte_reduction_percent": 22.157303944216856, "median_wall_reduction_percent": 10.241346108007276, "paired_wall_ratios": [0.894934492568888, 0.8384461124486309, 0.8757752057634446, 0.9210284958224897, 0.8605661478879286], "raw_bytes_reduced": true, "space_classification": "matched", "time_classification": "matched", "time_ranges_separated": true}

## Offline costs

Analysis and optional CSV export are additional wall time, excluded from collection.
| Block | PB analysis / original analysis | PB export median s |
| --- | --- | --- |
| clos-balanced | 16.67x | 24.2879 |
| clos-detailed | 19.10x | 28.6303 |

## Every planned observation

| Case | Status | Classification | Collection s | Raw bytes | Reason |
| --- | --- | --- | --- | --- | --- |
| clos-balanced-x64-warmup-baseline-csv | success | matched | 3.418731652003771 | 161468364 |  |
| clos-balanced-x64-warmup-candidate-csv | success | inconclusive | 3.291552123002475 | 161468364 |  |
| clos-balanced-x64-warmup-protobuf | success | inconclusive | 3.1248291640004027 | 126310965 |  |
| clos-balanced-x64-1-candidate-csv | success | matched | 3.384241061998182 | 161468364 |  |
| clos-balanced-x64-1-protobuf | success | matched | 3.137320836998697 | 126310965 |  |
| clos-balanced-x64-1-baseline-csv | success | matched | 3.393845655002224 | 161468364 |  |
| clos-balanced-x64-2-protobuf | success | matched | 3.1197005710055237 | 126310965 |  |
| clos-balanced-x64-2-baseline-csv | success | matched | 3.344946090001031 | 161468364 |  |
| clos-balanced-x64-2-candidate-csv | success | matched | 3.2401544579988695 | 161468364 |  |
| clos-balanced-x64-3-baseline-csv | success | matched | 3.3937786120004603 | 161468364 |  |
| clos-balanced-x64-3-candidate-csv | success | matched | 3.3163208429978113 | 161468364 |  |
| clos-balanced-x64-3-protobuf | success | matched | 3.1169734520008205 | 126310965 |  |
| clos-balanced-x64-4-candidate-csv | success | matched | 3.6765683890043874 | 161468364 |  |
| clos-balanced-x64-4-protobuf | success | matched | 3.3268509050030843 | 126310965 |  |
| clos-balanced-x64-4-baseline-csv | success | matched | 3.72980295799789 | 161468364 |  |
| clos-balanced-x64-5-protobuf | success | matched | 3.3047156680040644 | 126310965 |  |
| clos-balanced-x64-5-baseline-csv | success | matched | 3.799326676002238 | 161468364 |  |
| clos-balanced-x64-5-candidate-csv | success | matched | 3.6066461950031226 | 161468364 |  |
| clos-detailed-x64-warmup-baseline-csv | success | matched | 4.626768775000528 | 191788821 |  |
| clos-detailed-x64-warmup-candidate-csv | success | inconclusive | 4.465113256999757 | 191788821 |  |
| clos-detailed-x64-warmup-protobuf | success | inconclusive | 4.02310530700197 | 149293589 |  |
| clos-detailed-x64-1-candidate-csv | success | matched | 4.586650817000191 | 191788821 |  |
| clos-detailed-x64-1-protobuf | success | matched | 4.015745276999951 | 149293589 |  |
| clos-detailed-x64-1-baseline-csv | success | matched | 4.487194661000103 | 191788821 |  |
| clos-detailed-x64-2-protobuf | success | matched | 3.939077486997121 | 149293589 |  |
| clos-detailed-x64-2-baseline-csv | success | matched | 4.698068758996669 | 191788821 |  |
| clos-detailed-x64-2-candidate-csv | success | matched | 4.759794697994948 | 191788821 |  |
| clos-detailed-x64-3-baseline-csv | success | matched | 4.815074974998424 | 191788821 |  |
| clos-detailed-x64-3-candidate-csv | success | matched | 4.789883682999061 | 191788821 |  |
| clos-detailed-x64-3-protobuf | success | matched | 4.216923276995658 | 149293589 |  |
| clos-detailed-x64-4-candidate-csv | success | matched | 4.760945839996566 | 191788821 |  |
| clos-detailed-x64-4-protobuf | success | matched | 4.298236520997307 | 149293589 |  |
| clos-detailed-x64-4-baseline-csv | success | matched | 4.6667790850042365 | 191788821 |  |
| clos-detailed-x64-5-protobuf | success | matched | 4.231469678001304 | 149293589 |  |
| clos-detailed-x64-5-baseline-csv | success | matched | 4.917076611003722 | 191788821 |  |
| clos-detailed-x64-5-candidate-csv | success | matched | 4.4242766840034164 | 191788821 |  |
| small-minimal-x1-support-baseline-csv | success | matched | 0.364617855004326 | 395249 |  |
| small-minimal-x1-support-candidate-csv | success | inconclusive | 0.3689538969993009 | 395249 |  |
| small-minimal-x1-support-protobuf | success | inconclusive | 0.3706140720023541 | 325600 |  |
| small-balanced-x1-support-baseline-csv | success | matched | 0.39343771600397304 | 1653810 |  |
| small-balanced-x1-support-candidate-csv | success | inconclusive | 0.3804848310028319 | 1653810 |  |
| small-balanced-x1-support-protobuf | success | inconclusive | 0.3767091870031436 | 1313260 |  |
| mpi-x1-support-baseline-csv | success | matched | 0.37028099199960707 | 30489 |  |
| mpi-x1-support-candidate-csv | success | inconclusive | 0.37929889900260605 | 30489 |  |
| mpi-x1-support-protobuf | success | inconclusive | 0.3760848889942281 | 32040 |  |
| hybrid-x1-support-baseline-csv | success | matched | 0.3730050510057481 | 30489 |  |
| hybrid-x1-support-candidate-csv | success | inconclusive | 0.37009307800326496 | 30489 |  |
| hybrid-x1-support-protobuf | success | inconclusive | 0.37078364100307226 | 32040 |  |

## Interpretation limits

Measured on one Linux VMware host. Logical file bytes include schema/manifest and legacy rerouting raw streams; they are not fsync durability or physical disk traffic measurements.
The primary time rule is non-overlap of observed five-run ranges, not a statistical population confidence interval. Small/MPI/hybrid observations have one repeat and cannot establish stable speedups.
MPI GNU-time RSS is a launcher/descendant maximum, not simultaneous total memory across ranks. Existing phase summaries exclude some teardown; the derived gap and external full-process timer retain that cost.
Offline analysis/export are separate costs. No sampling, event-field omission, row sorting or timestamp normalization is allowed to improve results.
Known broader Clos DAG local-vs-MPI canonical and missing known.pcap limitations are recorded separately in doc/implementation/protobuf-trace.md; this experiment does not resolve them.
