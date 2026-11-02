# refine-late-xlarge-c10-t5-r3

Planning mode: experiment-group.

## Goal and control

Block: refine. Changed variable: ECN/PFC and feedback interval interaction. Overrides: `{"KminBytes": "32768", "KmaxBytes": "65536", "PfcXoffBytes": "262144", "PfcXonBytes": "131072", "PfcEnabled": "1", "CnpIntervalNs": "10000", "RateIncreaseTimerNs": "5000", "RateAi": "40Mbps", "AlphaGain": "0.0625", "AlphaUpdateIntervalNs": "5000"}`.

## Topology and workload

Five endpoints, single switch, four flows from 0..3 to 4, each 128 MiB in 16 equal pipelined WRITEs, flow starts at 1000 + source×2000000 ns. Preconfigured RC QPs, static IPv4 routes. RoCE native case format; UB CSV/TP generation is not applicable.

## Prediction

Exploratory response: changing feedback/recovery balance may increase steady aggregate payload throughput; measure fairness rather than assuming it. A throughput increase with Jain below 0.98 does not meet the tuning goal.

## Evidence and metrics

Unique WRITE payload at destination PhyRxEnd, before RC acceptance, de-duplicated by flow/PSN; zero bins filled during analysis. Same observation settings for all cases. Completed bytes, drops and release counters provide separate checks. Steady interval is middle 60% of the common-active interval, aligned to 100 us.

## Execution

See package run-ledger.md. Inputs are roce.conf and workload.txt.
