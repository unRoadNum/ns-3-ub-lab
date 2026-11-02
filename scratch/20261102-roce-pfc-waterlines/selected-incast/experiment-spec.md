# Selected long-flow incast

Source: `scratch/20261102-roce-pfc-waterlines/cases/refine-late-xlarge-c10-t5-r1`.

Four sources to endpoint4, one switch, 128 MiB/flow, 16 pipelined Writes/flow, starts 1000+source×2ms ns. ECN32/64KiB, PFC256/128KiB, CNP10us, recovery5us, AI40Mbps, alpha1/16 every5us. All other inputs match the registered source. The three independent RngRun1/2/3 results and selection criteria are in `../selection.json` and `../RESULTS.md`. The receiver observer measures first unique Write payload before RC acceptance; report throughput and fairness using the middle60% common-active interval aligned to100us.
