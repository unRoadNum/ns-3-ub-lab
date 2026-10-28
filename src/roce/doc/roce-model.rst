.. _roce-model:

RoCE module model
=================

``src/roce/`` is an independent ns-3 module with a one-way dependency on
``unified-bus``.  The current implementation sends a preconfigured Reliable
Connection (RC) QP's Write or Send through Ethernet ports, an IPv4 switch, and a
target executor.  Data operations larger than the configured path MTU use First,
Middle, and Last packets; the requester completes after receiving the final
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
* ``model/protocol/roce-transport.*`` implements RC Write/Send/ACK processing and
  execution/completion interfaces.
* ``helper/roce-network-helper.*`` installs ports, switches, and transport
  services.
* ``test/roce-single-write-test.cc`` covers the single-packet compatibility
  path, network delivery, wire format, queue behavior, lifecycle, dispatch,
  and executor failure.
* ``test/roce-switch-fabric-test.cc`` covers shared VOQs, SP/DWRR and ingress
  RR, output backpressure and recovery, frame-byte accounting, PFC threshold
  queries, eight priorities, routing, and callback disposal.
* ``test/roce-write-recovery-test.cc`` covers segmentation, PSN wraparound,
  duplicate suppression, data/ACK loss recovery, retry exhaustion, and a
  multi-Write send window.
* ``test/roce-send-receive-test.cc`` covers Send wire encoding, abstract receive
  allocation/completion, recovery, mixed-operation ordering, and lifecycle.
* ``examples/`` contains the runnable configuration and workload entry.

Public headers retain their ``roce-`` filename when exported as
``ns3/roce-*.h``.  UB protocol source files do not import or select RoCE
types.

Running the configured case
---------------------------

.. code-block:: console

   $ python3.12 ./ns3 configure --enable-modules=roce --enable-tests --enable-examples \
       --disable-mpi --disable-mtp --disable-werror --disable-precompiled-headers -d default -G Ninja
   $ python3.12 ./ns3 build -j4
   $ python3.12 ./ns3 run --no-build \
       'openusim-network-example --NetworkProtocol=ROCE_V2 --case-path=scratch/roce-single-write'

``NetworkProtocol`` selects the complete network before installation.  The
example defaults to ``UB`` and invokes the existing UB case runner when the
option is omitted or explicitly set to ``UB``.

The RoCE case configures ``Operation WRITE`` (default) or ``Operation SEND``,
``PathMtu`` (1..4096, default 4096), ``RetryTimeoutNs`` (default 1000),
payload bytes, initial send/receive PSN,
link bit rate, propagation delay, switch processing delay, and fixed execution
delay.  It uses two endpoints, one switch, static IPv4/MAC addresses, and a
QP pair allocated before traffic.  QPNs are node-local and allocated
monotonically from 3 through ``0xfffffe``.

Execution and completion
------------------------

``RoceTransportService::Write`` accepts a local QPN, caller work-request ID,
remote address, rkey, and payload.  Synchronous admission rejection returns
``false``.  ``RoceTransportService::Send`` accepts a local QPN, work-request ID and payload.
Write and Send share one ordered request queue and up to ``SendWindow``
outstanding data operations per QP.
Each data operation is segmented at ``PathMtu`` bytes and retains its first and final
PSN until a matching final ACK or NAK arrives.  The default send window is 16;
callers can set it to 1 for serialized submission.
Once a data operation is admitted, temporary egress backpressure keeps the request in
the QP replay record until its segments can be sent; it does not discard an
already sent prefix.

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
pending requests.  A late external executor callback becomes inert.  Closing
a QP rejects new Writes and Sends and Sends while accepted operations are allowed to drain.

When a retry timeout expires, the service replays the complete data operation up to
``MaxRetries`` times.  If egress backpressure interrupts the initial
submission, the request retains its next unsent segment and resumes there;
once all segments have been submitted, a retry starts from the first segment.
A responder keeps a completed ACK replay record for ``AckReplayTimeout`` (one
millisecond by default), which must cover the peer's retry window when the two
endpoints use different retry settings.  A duplicate segment is ignored, and
a duplicate final segment replays the saved ACK/NAK without invoking the
executor again.  Execution failure or retry exhaustion completes all affected
local requests with the corresponding error and puts the QP into error state,
so subsequent Writes and Sends are rejected.

``TransportAcknowledged`` records the requester accepting a successful RC ACK;
it is distinct from ``ExecutionCompleted``.  Delaying final success ACK until
execution completes is this model's conservative policy.  It is not a claim
that RC ACK universally implies memory visibility.

Send receive resources
----------------------

Ordinary Send uses Only (``0x04``), or First/Middle/Last (``0x00/0x01/0x02``),
without RETH. ``SetReceiveResourceDecision`` installs a receiver-local callback.
Its ``RoceReceiveContext`` identifies the local QPN, first PSN and arrived bytes;
``totalBytes`` is empty for First and known for Only. Last determines the final
message length from accepted wire payloads. Retransmissions reuse the context
without invoking the decision again or counting duplicate bytes.

Before the resource-decision callback, the first message packet and its PSN are
registered as in flight. If the callback closes the QP, that accepted message
continues; the QP is released after execution and response cleanup.

The callback returns ``RoceReceiveResource`` with an abstract buffer reference,
capacity and ``ACCEPTED`` result. The default supplies an empty reference packet
and maximum 32-bit capacity. The buffer is an identity/reference for the
executor, not a simulated DMA write; assembled wire payload remains in
``RoceExecutionRequest::data`` and the resource is ``receiveBuffer``. The reference
survives until execution or terminal cleanup. The configured capacity must fit
the complete message. A missing reference or insufficient capacity stops the
simulation with a diagnostic; resource shortage/RNR is not a supported result.
A future shortage result must include the corresponding RNR and retry behavior.

``AbstractReceiveAllocated`` reports local QPN, first PSN and initially arrived
bytes once. ``AbstractReceiveCompleted`` reports local QPN, first PSN and final
bytes once after successful execution, before the final ACK. These trace names
and descriptions identify the abstraction: real RQ entries, CQ posting and RNR
are not simulated. Execution failure produces the existing remote-operation
error NAK instead of a successful receive completion.

On the same QP, Write and Send packets share the PSN stream and send window.
Later operations may reach the wire before earlier operations complete. Complete
messages enter one FIFO executor queue; final success ACKs are sent after
execution, and cumulative ACKs complete submitted operations in order. This is
the same conservative execution/ACK policy used by Write.

For a configured Send case, copy ``scratch/roce-single-write/roce.conf`` and add
``Operation SEND``. Set ``PayloadBytes 10000``, ``PathMtu 4096`` and
``RetryTimeoutNs 100000`` for three packets with a timeout longer than the network
round trip, then run the same example with that case directory.

Wire format and byte accounting
-------------------------------

The current path emits RC RDMA Write Only (``0x0a``) for a one-packet Write,
or RC Write First (``0x06``), Middle (``0x07``), and Last (``0x08``) for a
segmented Write.  RETH is carried by Only and First.  RC ACK (``0x11``) carries
an AETH.  BTH QPN/PSN are 24-bit network-order fields.  AETH uses syndrome
``0x1f`` for success and ``0x63`` for remote operation error.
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
546 ns.  An additional 30 ns executor delay moves it to 576 ns.

Current network-resource scope
------------------------------

Ports compose the existing byte-limited FIFO queue and opaque link without
inheriting ``UbPort``.  A direct device submission is rejected when the egress
queue is full and does not remove previously accepted frames.  An admitted
transport Write keeps its replay record and waits for later retry opportunities.
The switch decrements TTL and rewrites Ethernet next-hop addresses while RC
fields remain opaque in transit.
Forwarding drops expose malformed input, missing route, TTL expiry, and egress
rejection and output MTU rejection.

RoCE and ``UbSwitch`` use the same ``UbSwitchFabric`` VOQ owner, buffer and
headroom accounting, ``UbQueueManager`` occupancy queries, and SP/DWRR
allocator.  The adapter submits the routed datagram with an explicit full
Ethernet-frame accounting length.  The allocator commits the egress enqueue
before removing the VOQ head or advancing a service grant; rejected output
submissions retain FIFO order and scheduler state.  This path does not parse
UB or RoCE wire fields inside the shared fabric.

The fabric completes processing-to-VOQ transfers through one operation:
it updates the existing queue manager before inserting the packet, preserving
trace order and the protocol's accounting convention.  Its queue container
views are read-only; queue membership is changed through fabric operations.
Each allocator output owns one event record for its pending grant,
notifications and active source.  Closing a switch calls the fabric's local
``Shutdown`` operation; ns-3 aggregate disposal remains with the outer owner.

IPv4 DSCP maps to Ethernet priority 0 by default.  A switch can configure each
DSCP to priority 0..7; the adapter maps those priorities to internal traffic
classes 1..8, leaving class 0 for UB's existing control traffic.  SP/DWRR
selects classes and round-robin arbitration selects eligible ingress VOQs
within a class.  Output suspension and queue-capacity backpressure retain
queued packets and resume service when the output becomes available.

The shared fabric exposes per-priority headroom, occupancy and PFC threshold
decisions for all eight Ethernet priorities.  Ethernet PFC MAC Control frame
encoding, pause quanta, refresh and timer expiry remain in ticket 08.  ECN,
CNP and DCQCN adaptation remain in ticket 07.  Read, Atomic, and full MR/RQ/CQ/RNR semantics are later work.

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
