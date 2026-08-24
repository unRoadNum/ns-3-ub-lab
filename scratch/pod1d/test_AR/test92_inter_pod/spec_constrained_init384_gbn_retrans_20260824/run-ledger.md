# Run ledger

| case | exit | tasks | FCT | wall-clock run | result |
| --- | ---: | ---: | ---: | ---: | --- |
| case01_standard_gbn | 0 | 1/1 | 822.696061 us | 23.761555 s | success |
| case08_fault_gbn | 0 | 1/1 | 3089.581566 us | 74.662779 s | success |

- Both cases ran concurrently with 16 MTP threads each.
- Task and CBFC traces were enabled; queue and lifecycle traces remained disabled.
- Expected original data packets per case: `536870912 / 4096 = 131072`.
- Standard sent exactly 131072 packets, so the GBN timer never caused retransmission.
- Fault sent 458276 packets, giving `458276 - 131072 = 327204` retransmissions.
