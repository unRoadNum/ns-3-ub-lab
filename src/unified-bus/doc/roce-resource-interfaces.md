# RoCE resource interfaces

RoCE production classes belong in a separate `src/roce` ns-3 module. That module can depend on
`unified-bus`; UB protocol processing does not depend on RoCE. Register the new module when its
first production class is introduced. The resource interfaces below are available now; they do
not implement RoCE headers, QPs, RC operations or Ethernet port timing.

## Opaque frame delivery

`UbLink` accepts a `NetDevice` and its frame receive callback:

```cpp
link->AttachEndpoint(device, receiveCallback);
link->TransmitPacket(frame, device, serializationTime);
Ptr<NetDevice> peer = link->GetPeerDevice(device);
```

Two distinct devices attach to each link. The carrier does not parse or rewrite frame bytes.
`serializationTime` is supplied by the transmitting port. Delivery occurs after serialization plus
link propagation delay in the destination node's simulator context. The transmitter separately
accounts for its busy interval, including any gap after the frame.

`UbRemoteLink` implements the same transmit entry through `MpiInterface::SendPacket`. Remote
attachment aggregates or reuses the device's `MpiReceiver` and connects the supplied receive
callback. A concrete device must also expose its channel, node and interface index correctly for
ns-3's parallel topology and lookahead handling. The opaque callback alone is not a complete
`NetDevice` implementation.

Existing UB callers continue using `Attach(Ptr<UbPort>)` and `TransmitStart`. Packet-level UB
reliable rerouting continues through its original attempt/receipt path. `TransmitPacket` rejects
bypassing an armed UB rerouting link; remote links reject nonzero rerouting attempt tokens.
The legacy remote transmit observer accepts UB endpoints only.

## Egress queue

Include `ns3/ub-egress-queue.h` to use `UbEgressQueue` without including `ub-port.h` and the UB
transport/switch declarations that it pulls in. `ub-port.h` includes the standalone declaration
for existing callers. Queue methods remain in `ub-port.cc`, preserving the logging component.

The queue retains its existing `PacketEntry` tuple (ingress port, priority, packet), byte capacity,
FIFO behavior, `MaxEgressBytes` attribute and `UbEnqueue`/`UbDequeue` traces. Enqueue already encoded
frames; the queue does not add protocol headers. Check capacity before a scheduling commit so
backpressure does not become a rejected enqueue/drop. The owning protocol performs switch-buffer
accounting and chooses when frames leave the queue.

## Remaining integration

The first RoCE endpoint/device uses these carrier and queue interfaces. Multi-source arbitration,
per-traffic-class backlog queries and congestion-state extraction are introduced with their real
callers. Existing TP descriptors and RC QP state remain protocol-specific.

## Validation

Implementation commit: `a5c09ad6` (ticket 01).

The `unified-bus-network-resources` suite exercises opaque bytes, bidirectional serialization and
propagation timing, destination context, the existing UB entry, and remote callback registration
when MPI is compiled. Existing switch-VOQ, URMA, port-rate and rerouting suites cover UB behavior.
The ticket record additionally contains a two-rank consumer using ordinary devices without a UB
controller, switch or packet parser.

Validated on Ubuntu 24.04 with MPI and MTP compiled, tests and examples enabled:

```sh
python3.12 ./ns3 configure --enable-modules=unified-bus --enable-tests \
  --enable-examples --enable-mpi --enable-mtp --disable-werror \
  --disable-precompiled-headers -d default -G Ninja
python3.12 ./ns3 build -j12
build/utils/ns3.44-test-runner-default --suite=unified-bus-network-resources --verbose
build/utils/ns3.44-test-runner-default --suite=unified-bus-examples-smoke --verbose
python3.12 test.py --no-build --constrain=unit --jobs=1 --verbose-failed
```

The build passed, all three resource cases and six example smoke cases passed, and all UB unit
suites passed. The complete enabled unit selection passed 177 of 178 suites. The native
`pcap-file` suite failed opening `src/network/test/known.pcap`, which is absent from this checkout;
the first failure is at `pcap-file-test-suite.cc:1249`. The network module was unchanged.

The separate two-rank MPI consumer passed byte, destination-context and 139 ns delivery checks on
both ranks (100 ns send time + 32 ns serialization + 7 ns propagation). A standalone queue-header
consumer also compiled. MTP runtime concurrency was not tested in this ticket.

Validation artifacts from 2026-10-26 are on `ecs-2-24x48` under
`/home/xingyitao/tasks/openusim-roce-ticket01-20261026/`: `logs/` contains results and
`opaque-mpi-smoke.cc` contains the external consumer.
