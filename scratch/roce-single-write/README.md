# Single-packet RoCEv2 RC Write

Run with the `roce` module and examples enabled:

```sh
python3.12 ./ns3 run --no-build \
  'openusim-network-example --NetworkProtocol=ROCE_V2 --case-path=scratch/roce-single-write'
```

The configured 5-byte Write crosses one IPv4 switch. A default abstract target executor completes
after 50 ns. The requester receives a real RC ACK at 536 ns. Change `ExecutionDelayNs` in
`roce.conf` to observe the effect on completion time.

See [model scope and interfaces](../../src/roce/doc/roce-model.md).
