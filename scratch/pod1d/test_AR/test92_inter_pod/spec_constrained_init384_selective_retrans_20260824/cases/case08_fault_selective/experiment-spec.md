# case08_fault_selective

- Fault plane-1 link at 112 Gbps; one `72 -> 0` 512 MiB flow.
- CBFC `384/160/4/1`; RTP `65536/4096/2048`.
- Selective retransmission and fast selective retransmission enabled; automatic 1024-bit TPSACK.
- Status: completed; FCT `3228.514111 us`, throughput `1330.3232 Gbps`.
- Source Access transmitted 469843 data packets: 131072 original plus 338771 retransmissions.
- Pressure still reaches `1440:1`: 1445 BLOCK events, minimum credit 0;
  port 1 carries only 54.7076% of the healthy-port mean.
