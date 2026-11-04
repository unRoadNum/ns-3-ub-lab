# Run ledger

Sequential production invocations; no retries. Exact commands: command-manifest.yaml.

| Case | Status | Exit | Wall s |
| --- | --- | --- | --- |
| two-node-next-csv | success | 0 | 0.42676590400515124 |
| two-node-current-csv | success | 0 | 0.4302627150027547 |
| two-node-current-protobuf | success | 0 | 0.537635640008375 |
| two-node-current-batch | success | 0 | 0.4787266269850079 |
| clos32-next-csv | success | 0 | 0.5076443500001915 |
| clos32-current-csv | success | 0 | 0.508725913008675 |
| clos32-current-protobuf | success | 0 | 0.7414312000037171 |
| clos32-current-batch | success | 0 | 0.6052015489840414 |
| alltoall64-packet-next-csv | success | 0 | 170.1734949859965 |
| alltoall64-packet-current-batch | success | 0 | 182.52407652599504 |
| alltoall64-full-next-csv | success | 0 | 389.695533969003 |
| alltoall64-full-current-batch | success | 0 | 655.4825861630088 |
