# TEN Prediction Analysis

This report is generated from the frozen per-run TEN records.

- rankings are ascending by predicted completion time
- exact equal completion times are tie groups; no arbitrary tie-break is applied
- pairwise agreement compares the relation (`first_faster`, `second_faster`, or `tie`) between quantums
- a potential tie means at least one of the three quantums has exact equal predicted completion time
- an incomplete pair remains `inconclusive` and is not counted as agreement

- blocks: 20
- pairwise rows: 400
- all-three pair rows: 200
- potential ties: 4
