# Run ledger

| case | exit | tasks | FCT | wall-clock run | result |
| --- | ---: | ---: | ---: | ---: | --- |
| case01_standard_selective | 0 | 1/1 | 1482.788571 us | 48.129649 s | success |
| case08_fault_selective | 0 | 1/1 | 3228.514111 us | 117.476939 s | success |

- Both cases ran concurrently with 16 MTP threads each.
- Both retained task and CBFC traces only; queue and lifecycle traces remained disabled.
- Source Access data-transmission accounting: standard `237309`, fault `469843`.
- Expected originals per case: `536870912 / 4096 = 131072` packets.
- Additional transmissions therefore equal selective retransmissions: standard `106237`,
  fault `338771`.
