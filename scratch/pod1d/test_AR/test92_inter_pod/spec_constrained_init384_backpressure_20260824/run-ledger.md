# Run ledger

| case | status | return code | observation |
| --- | --- | ---: | --- |
| case01_standard_init384 | success | 0 | FCT 822.696061 us; no source Access pressure |
| case08_fault_init384 | incomplete | 1 | pressure reaches 1440:1 and endpoint72; RTP/OOO no-progress |

- This package differs from `spec_constrained_backpressure_20260824` only in `CbfcInitCreditCell: 6553 -> 384` and generated case identifiers/paths.
- Both MTP16 cases launched concurrently at 2026-08-24 14:42:50+08:00.
- Standard completed 1/1 task; run 22.653952 s, total 23.357876 s.
- Fault completed 0/1 task and stopped at the 10 ms no-progress timeout; run 15.484029 s, total 16.311934 s.
- Fault selective-pressure evidence: core first BLOCK 36.925138 us, source lower first BLOCK 157.975464 us, `1440:1` first BLOCK 213.722510 us, endpoint72 first BLOCK 216.436717 us.
- Fault source Access evidence: port1 BLOCK 89/min credit 6; healthy ports BLOCK 0/min credit 141; port1 traffic 25.5913% below the healthy mean.
- Fault RTP accounting closes at the window: `68352 sent - 2816 contiguous received = 65536 outstanding`.
