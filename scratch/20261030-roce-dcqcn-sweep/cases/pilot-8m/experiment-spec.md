# pilot-8m

Planning mode: experiment-group.

## Goal and control

Block: pilot. Changed variable: none. Overrides: `{}`.

## Topology and workload

Five endpoints, single switch, four equal 8 MiB WRITEs from 0..3 to 4, starts at 1000 ns. Preconfigured RC QPs, static IPv4 routes. RoCE native case format; UB CSV/TP generation is not applicable.

## Prediction

Runtime canary: four operations complete and unique receiver bytes equal requested bytes.

## Evidence and metrics

Unique WRITE payload at destination PhyRxEnd, before RC acceptance, de-duplicated by flow/PSN; zero bins filled during analysis. Same observation settings for all cases. Completed bytes, drops and release counters provide separate checks. Steady interval is middle 60% of the common-active interval, aligned to 100 us.

## Execution

See package run-ledger.md. Inputs are roce.conf and workload.txt.
