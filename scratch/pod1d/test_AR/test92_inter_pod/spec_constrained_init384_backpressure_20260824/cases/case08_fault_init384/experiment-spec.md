# case08_fault_init384

- Fault plane-1 link at 112Gbps; one `72 -> 0` 512 MiB flow.
- CBFC `384/160/4/1`; RTP `65536/4096/2048`; retransmission disabled.
- Status: incomplete at the 10 ms no-progress timeout.
- Selective pressure reaches source Access: `1440:1` BLOCK 89, minimum credit 6; healthy Access BLOCK 0; endpoint72 BLOCK 2082.
- AR reduces port1 traffic to `74.4087%` of the healthy-port mean.
- RTP still stalls at exactly 65536 outstanding packets because the 2048 OOO window cannot recover without retransmission.
