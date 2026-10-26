# RoCE module: single-packet RC Write

`src/roce/` is an independent ns-3 module with a one-way dependency on `unified-bus`.
The current implementation sends a preconfigured RC QP's single-packet Write through two
Ethernet ports, an IPv4 switch, and a target executor, then completes the requester after a wire
RC ACK. The module uses standard ns-3 Ethernet, IPv4 and UDP serialization and the existing
`UbLink` carrier and `UbEgressQueue` implementation.

## Code organization

The layout follows the responsibilities in `src/unified-bus/`:

| Location | Responsibility |
| --- | --- |
| `CMakeLists.txt` | Register the module with `build_lib`, public headers and tests |
| `model/roce-net-device.*` | Ethernet framing, composed egress queue, serialization and receive delivery |
| `model/roce-switch.*` | Static IPv4 forwarding, TTL and next-hop Ethernet addresses |
| `model/roce-queue-pair.*` | Node-local RC connection and outstanding-operation state |
| `model/protocol/roce-header.*` | BTH, RETH and AETH wire fields |
| `model/protocol/roce-transport.*` | RC Write/ACK processing and semantic execution/completion interfaces |
| `helper/roce-network-helper.*` | Install ports, switches and transport services |
| `test/roce-single-write-test.cc` | Public submission, actual network delivery and wire-format tests |
| `examples/` | Runnable configuration and workload entry |
| `doc/` | Model scope, configuration and implementation notes |

Public headers retain their `roce-` filename when exported as `ns3/roce-*.h`.
UB protocol source files do not import or select RoCE types.

## Run the configured case

```sh
python3.12 ./ns3 configure --enable-modules=roce --enable-tests --enable-examples \
  --disable-mpi --disable-mtp --disable-werror --disable-precompiled-headers -d default -G Ninja
python3.12 ./ns3 build -j12
python3.12 ./ns3 run --no-build \
  'openusim-network-example --NetworkProtocol=ROCE_V2 --case-path=scratch/roce-single-write'
```

`NetworkProtocol` selects the complete network before installation. The example defaults to `UB`
and invokes the existing UB case runner when this option is omitted or explicitly `UB`:

```sh
python3.12 ./ns3 run --no-build \
  'openusim-network-example --case-path=scratch/2nodes_single-tp'
```

The RoCE case's `roce.conf` configures payload bytes (0..4096), initial send/receive PSN,
link bit rate, link propagation delay, switch processing delay and fixed execution delay.
The example uses two endpoints, one switch, static IPv4/MAC addresses, and a QP pair allocated
before traffic. QPNs are node-local and allocated monotonically from 3 through `0xfffffe`.
A subsequent QP on the same endpoint receives the next QPN; neither QPN nor a work-request ID
is recovered from a private packet tag.

## Execution and completion

`RoceTransportService::Write` accepts a local QPN, caller's work-request ID, remote address,
rkey and payload. Synchronous admission rejection returns `false`. This stage permits one
outstanding Write per QP, up to the configured RDMA payload PMTU.

`RoceExecutionRequest` contains operation, local QPN, address, rkey, byte length and data reference.
An executor receives the request and an asynchronous callback accepting `RoceExecutionResult`.
The service applies its fixed execution delay once before calling the executor; any additional
executor delay also delays the ACK. A default executor reports abstract success. The target
service accepts completion once and generates the response. The rkey is carried to this interface;
permission and MR lookup belong to a future memory model.

`RoceCompletion` carries local QPN, work-request ID, operation, terminal status, payload length and
an optional returned data reference. A workload callback consumes this record; a later CQ can use
the same boundary. Write returns no data. Disposing the service cancels scheduled execution and
reports `ABORTED` for its accepted pending requests. A late external executor callback becomes inert.

`ExecutionCompleted` records successful abstract target execution. `TransportAcknowledged` records
the requester accepting the corresponding successful RC ACK. These are different events. Delaying
final success ACK until execution completes is this model's conservative policy; it is not a claim
that RC ACK universally implies memory visibility.

## Wire format and byte accounting

The current path emits RC RDMA Write Only (`0x0a`) with BTH and RETH, and RC ACK (`0x11`) with AETH.
BTH QPN/PSN are 24-bit network-order fields. AETH uses syndrome `0x1f` (ACK with invalid credit field)
and a message sequence number incremented once for each newly completed message. IPv4 uses DF and
UDP destination 4791, with a stable source port per local QP and zero UDP checksum. A request's
source IP and destination QPN identify its configured peer context; RC BTH contains no source QPN.

IB payload padding aligns to four bytes and is followed by a four-byte ICRC placeholder.
IPv4 and UDP lengths include ICRC. Ethernet adds a 14-byte header, minimum-frame padding if needed,
and a four-byte FCS placeholder. Numeric ICRC/FCS validation is outside this stage.
The port serializes the frame plus eight preamble/SFD bytes and holds the port for a further
12-byte interframe gap. IFG delays the next frame, not reception of the current frame. Queue bytes
count the serialized Ethernet frame, including FCS, and exclude preamble/IFG.

For a five-byte Write: three bytes IB pad, UDP 48 bytes, IPv4 68 bytes and Ethernet frame 86 bytes.
The ACK frame is 66 bytes. At 8 Gbps, two links of 7 ns propagation, 11 ns switch processing,
50 ns fixed target delay, and a send at 100 ns, completion is 536 ns. An extra 30 ns executor delay
moves it to 566 ns.

## Current network-resource scope

Ports compose the existing byte-limited FIFO queue and opaque link, without inheriting `UbPort`.
A full egress queue rejects a new submission and does not remove previously accepted frames.
The switch decrements TTL and rewrites Ethernet next-hop addresses, while RC fields remain opaque
in transit. Forwarding drops expose malformed input, missing route, TTL expiry and egress rejection.

This stage uses FIFO service for the single-packet path. Multi-source VOQ/SP/DWRR integration,
shared buffer/headroom admission, retries and loss recovery follow in subsequent tickets. The UB
allocator is currently bound to UB ports; this module does not claim to use that allocator yet.
The existing UB runner and UB protocol algorithms keep their current code paths.

RoCE runtime validation in this ticket is serial. Parallel carrier interfaces were established in
ticket 01; RoCE QP/runtime concurrency is part of later integration validation. The current service
supports the successful Write path and executor failure response; it does not yet recover a lost
Write or ACK. Send, Read, Atomic, full MR/RQ/CQ, ECN/CNP and Ethernet PFC are later tickets.

## Specification sources

Wire rules were checked against IBTA Architecture Specification Volume 1 Release 2.1:

- BTH: Fig. 67 p.266, opcodes Table 38 p.268, fields pp.272–274.
- RETH: Fig. 70 p.275 and DMA length p.276.
- AETH: Fig. 72 p.277, ACK/credit Table 48 pp.365–366; MSN C9-148 pp.384–385.
- RoCEv2 IPv4/UDP: Annex 17, CA17-6 p.2116 and CA17-21 p.2119 include ICRC in lengths.
- Send/Write ACK acceptance versus target execution: §9.7.5.1.6 pp.361–362.

The copy reviewed is `/Users/ytxing/Zotero/storage/2J5MWFUK/RoCE.pdf`; the source is external to
this repository. [IBTA specification access](https://www.infinibandta.org/ibta-specification/).
