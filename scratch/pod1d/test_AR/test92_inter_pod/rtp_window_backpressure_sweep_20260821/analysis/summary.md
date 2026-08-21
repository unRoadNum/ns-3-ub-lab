# test92 RTP window backpressure sweep

| case | profile inflight/WQE/OOO | observed inflight | FCT (us) | slow VOQ (B) | 2760 BLOCK events | 2760 affected/peak-concurrent | 2760 max VOQ (B) | 1440:1 BLOCKs | healthy Access blocked | port1 min credit | healthy min credit | port1/healthy | progress | status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| window_16k_control | 16000/1000/16384 | 16000 | 1628.049372 | 1770830 | 12 | 6/2 | 4174 | 0 | 0 | 99 | 143 | 0.998599 | 2760-uplink | control |
| window_32k | 32768/2048/65536 | 32768 | 1344.412370 | 1845404 | 159 | 35/10 | 4174 | 99 | 0 | 0 | 141 | 0.818281 | 1440:1 | matched |
| window_48k | 49152/3072/65536 | 49149 | 1107.728819 | 1845404 | 219 | 36/10 | 4174 | 178 | 0 | 0 | 119 | 0.669794 | 1440:1 | matched |
| window_64k | 65536/4096/131072 | 63830 | 1038.556567 | 1845404 | 204 | 36/10 | 4174 | 195 | 0 | 0 | 119 | 0.626942 | 1440:1 | matched |

## Outcome

- The smallest fully matched profile is `32768/2048/65536`: pressure reaches `1440:1` selectively and port1 share falls below 95%.
- window_32k: observed inflight 32768; 2760 peak concurrency 10/36; Access port1/healthy 0.818281; healthy Access blocked 0; classification `matched`.
- window_48k: observed inflight 49149; 2760 peak concurrency 10/36; Access port1/healthy 0.669794; healthy Access blocked 0; classification `matched`.
- window_64k: observed inflight 63830; 2760 peak concurrency 10/36; Access port1/healthy 0.626942; healthy Access blocked 0; classification `matched`.
- Console scans found no drop, buffer-full, OOO-window, deadlock, abort, assertion, or parser failure.
- Queue maxima and CBFC state are trace-derived; FCT is measured from task statistics.
- Packet, port, lifecycle, and congestion-control traces were disabled.
