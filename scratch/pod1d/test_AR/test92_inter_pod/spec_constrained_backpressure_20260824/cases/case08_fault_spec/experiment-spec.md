# case08_fault_spec

- Fault plane-1 link: `1368:1 <-> 2736:0 = 112Gbps`.
- One `72 -> 0` 512 MiB URMA_WRITE flow, priority 7.
- RTP profile: `65536/4096/2048` for inflight/WQE segments/OOO window.
- CBFC profile: `6553/160/4/1` for initial credit/forced-return threshold/data grain/control grain.
- Status: incomplete; no-progress timeout at 10 ms, 0/1 task completed.
- Source sent `68352` packets while the receiver completed `2816` contiguous packets; the `65536`-packet difference equals the RTP inflight limit.
- `1440:1` minimum credit `6314`; Access and network CBFC BLOCK events `0`.
- Conclusion: pressure did not reach source Access; RTP receive-window/ACK progress stopped first.
