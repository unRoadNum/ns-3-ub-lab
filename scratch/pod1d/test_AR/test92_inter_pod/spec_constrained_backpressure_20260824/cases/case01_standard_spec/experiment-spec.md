# case01_standard_spec

- Standard plane-1 link: `1368:1 <-> 2736:0 = 224Gbps`.
- One `72 -> 0` 512 MiB URMA_WRITE flow, priority 7.
- RTP profile: `65536/4096/2048` for inflight/WQE segments/OOO window.
- CBFC profile: `6553/160/4/1` for initial credit/forced-return threshold/data grain/control grain.
- Status: success, 1/1 task completed; FCT `822.229248 us`.
- CBFC network BLOCK events: `0`.
