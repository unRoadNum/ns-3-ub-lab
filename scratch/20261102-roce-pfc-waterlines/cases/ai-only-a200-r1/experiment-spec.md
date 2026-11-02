# ai-only-a200-r1

Planning mode: experiment-group.

## Goal and control

Block: ai-only. Changed variable: RateAi. Overrides: `{"KminBytes": "32768", "KmaxBytes": "65536", "PfcXoffBytes": "262144", "PfcXonBytes": "131072", "PfcEnabled": "1", "CnpIntervalNs": "10000", "RateIncreaseTimerNs": "2000", "RateAi": "200Mbps", "AlphaGain": "0.0625", "AlphaUpdateIntervalNs": "5000"}`.

## Topology and workload

Five endpoints, single switch, four flows from 0..3 to 4, each 128 MiB in 16 equal pipelined WRITEs, flow starts at 1000 + source×2000000 ns. Preconfigured RC QPs, static IPv4 routes. RoCE native case format; UB CSV/TP generation is not applicable.

## Prediction

Exploratory response: changing feedback/recovery balance may increase steady aggregate payload throughput; measure fairness rather than assuming it. A throughput increase with Jain below 0.98 does not meet the tuning goal.

## Evidence and metrics

Unique WRITE payload at destination PhyRxEnd, before RC acceptance, de-duplicated by flow/PSN; zero bins filled during analysis. Same observation settings for all cases. Completed bytes, drops and release counters provide separate checks. Steady interval is middle 60% of the common-active interval, aligned to 100 us.

## Execution

See package run-ledger.md. Inputs are roce.conf and workload.txt.

## Single-factor plan

See [ai-only-plan.md](../../ai-only-plan.md). Role: treatment. Control: AI400Mbps with matching RngRun. Lower AI reduces PFC updates and cumulative pause while keeping steady >=90Gbps, Jain >=0.98 and bin Jain p10 >=0.95. No PFC reduction, impaired throughput/fairness, incomplete operations/bytes, or drops.
