.. _roce-model:

RoCE module model
=================

``src/roce/`` is an independent ns-3 module with a one-way dependency on
``unified-bus``.  The current implementation sends a preconfigured Reliable
Connection (RC) QP's single-packet Write through Ethernet ports, an IPv4
switch, and a target executor.  The requester completes after receiving the
wire RC ACK or an executor-error NAK.

Code organization
-----------------

The layout follows the responsibilities in ``src/unified-bus/``:

* ``CMakeLists.txt`` registers the module, public headers, and tests.
* ``model/roce-net-device.*`` implements Ethernet framing, the composed
  egress queue, serialization, and receive delivery.
* ``model/roce-switch.*`` implements static IPv4 forwarding, TTL handling, and
  next-hop Ethernet addresses.
* ``model/roce-queue-pair.*`` stores node-local RC connection and outstanding
  operation state.
* ``model/protocol/roce-header.*`` defines BTH, RETH, and AETH wire fields.
* ``model/protocol/roce-transport.*`` implements RC Write/ACK processing and
  execution/completion interfaces.
* ``helper/roce-network-helper.*`` installs ports, switches, and transport
  services.
* ``test/roce-single-write-test.cc`` covers public submission, network
  delivery, wire format, queue behavior, lifecycle, dispatch, and executor
  failure.
* ``examples/`` contains the runnable configuration and workload entry.

Public headers retain their ``roce-`` filename when exported as
``ns3/roce-*.h``.  UB protocol source files do not import or select RoCE
types.

Running the configured case
---------------------------

.. code-block:: console

   $ python3.12 ./ns3 configure --enable-modules=roce --enable-tests --enable-examples \
       --disable-mpi --disable-mtp --disable-werror --disable-precompiled-headers -d default -G Ninja
   $ python3.12 ./ns3 build -j12
   $ python3.12 ./ns3 run --no-build \
       'openusim-network-example --NetworkProtocol=ROCE_V2 --case-path=scratch/roce-single-write'

``NetworkProtocol`` selects the complete network before installation.  The
example defaults to ``UB`` and invokes the existing UB case runner when the
option is omitted or explicitly set to ``UB``.

The RoCE case configures payload bytes (0..4096), initial send/receive PSN,
link bit rate, propagation delay, switch processing delay, and fixed execution
delay.  It uses two endpoints, one switch, static IPv4/MAC addresses, and a
QP pair allocated before traffic.  QPNs are node-local and allocated
monotonically from 3 through ``0xfffffe``.

Execution and completion
------------------------

``RoceTransportService::Write`` accepts a local QPN, caller work-request ID,
remote address, rkey, and payload.  Synchronous admission rejection returns
``false``.  This stage permits one outstanding Write per QP, up to the
configured RDMA payload PMTU.

An executor receives a ``RoceExecutionRequest`` and an asynchronous callback
accepting ``RoceExecutionResult``.  The service applies its fixed execution
delay before calling the executor.  A default executor reports abstract
success.  A successful execution emits ``ExecutionCompleted`` and an RC ACK
with AETH syndrome ``0x1f``.  An executor failure emits an RC ACK/NAK with
AETH syndrome ``0x63``; the requester turns that response into exactly one
``RoceCompletionStatus::EXECUTION_ERROR`` completion.  A repeated executor
callback is ignored after the operation reaches its terminal state.

``RoceCompletion`` carries local QPN, work-request ID, operation, terminal
status, payload length, and an optional returned data reference.  A workload
callback consumes this record; a later CQ can use the same boundary.  Disposing
the service cancels scheduled execution and reports ``ABORTED`` for accepted
pending requests.  A late external executor callback becomes inert.

``TransportAcknowledged`` records the requester accepting a successful RC ACK;
it is distinct from ``ExecutionCompleted``.  Delaying final success ACK until
execution completes is this model's conservative policy.  It is not a claim
that RC ACK universally implies memory visibility.

Wire format and byte accounting
-------------------------------

The current path emits RC RDMA Write Only (``0x0a``) with BTH and RETH, and RC
ACK (``0x11``) with AETH.  BTH QPN/PSN are 24-bit network-order fields.  AETH
uses syndrome ``0x1f`` for success and ``0x63`` for remote operation error.
IPv4 uses DF and UDP destination port 4791, with a stable source port per QP
and zero UDP checksum.  A request's source IP and destination QPN identify its
configured peer context; RC BTH contains no source QPN.

IB payload padding aligns to four bytes and is followed by a four-byte ICRC
placeholder.  IPv4 and UDP lengths include ICRC.  Ethernet adds a 14-byte
header, minimum-frame padding if needed, and a four-byte FCS placeholder.
Numeric ICRC/FCS validation is outside this stage.

For a five-byte Write, three bytes of IB padding produce a 48-byte UDP
datagram, a 68-byte IPv4 datagram, and an 86-byte Ethernet frame.  The ACK
frame is 66 bytes.  At 8 Gbps, two 7 ns propagation delays, 11 ns switch
processing, 50 ns fixed target delay, and a send at 100 ns, completion is
536 ns.  An additional 30 ns executor delay moves it to 566 ns.

Current network-resource scope
------------------------------

Ports compose the existing byte-limited FIFO queue and opaque link without
inheriting ``UbPort``.  A full egress queue rejects a new submission and does
not remove previously accepted frames.  The switch decrements TTL and rewrites
Ethernet next-hop addresses while RC fields remain opaque in transit.
Forwarding drops expose malformed input, missing route, TTL expiry, and egress
rejection.

This stage uses FIFO service for the single-packet path.  Multi-source
VOQ/SP/DWRR integration, shared buffer/headroom admission, retries, and loss
recovery follow in subsequent tickets.  The existing UB runner and UB protocol
algorithms keep their current code paths.  Send, Read, Atomic, full MR/RQ/CQ,
ECN/CNP, and Ethernet PFC are later tickets.

Specification sources
---------------------

Wire rules were checked against IBTA Architecture Specification Volume 1
Release 2.1:

* BTH: Fig. 67 p.266, opcode Table 38 p.268, fields pp.272--274.
* RETH: Fig. 70 p.275 and DMA length p.276.
* AETH: Fig. 72 p.277, ACK/credit Table 48 pp.365--366, MSN C9-148
  pp.384--385.
* RoCEv2 IPv4/UDP: Annex 17, CA17-6 p.2116 and CA17-21 p.2119 include ICRC
  in lengths.
* Send/Write ACK acceptance versus target execution: section 9.7.5.1.6
  pp.361--362.

The reviewed copy is ``/Users/ytxing/Zotero/storage/2J5MWFUK/RoCE.pdf``.  The
source is external to this repository.
