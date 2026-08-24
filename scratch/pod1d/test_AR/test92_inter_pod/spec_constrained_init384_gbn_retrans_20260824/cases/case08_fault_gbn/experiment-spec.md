# case08_fault_gbn

- Fault plane-1 link at 112 Gbps; one `72 -> 0` 512 MiB flow.
- CBFC `384/160/4/1`; RTP `65536/4096/2048`.
- Timeout-driven GBN enabled; fast TPNAK retransmission disabled.
- Status: completed; FCT `3089.581566 us`, throughput `1390.1453 Gbps`.
- Source Access transmitted 458276 data packets: 131072 original plus 327204 GBN retransmissions.
- Pressure reaches `1440:1`: 1213 BLOCK events, minimum credit 0;
  port 1 carries 54.3328% of the healthy-port mean.
