.. _roce-model:

RoCE module model
=================

``src/roce/`` is an independent ns-3 module with a one-way dependency on
``unified-bus``.  The current implementation sends a preconfigured Reliable
Connection (RC) QP's Write, Send, Read, CAS or Fetch-and-Add through Ethernet ports, an IPv4 switch,
and a target executor. Write/Send data and Read responses larger than the
configured path MTU use First, Middle and Last packets. Write/Send complete
after a valid RC ACK; Read and Atomic complete after their explicit response data arrives. An
executor error produces a remote operation error NAK.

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
* ``model/protocol/roce-header.*`` defines BTH, RETH, AETH, AtomicETH and AtomicAckETH wire fields.
* ``model/protocol/roce-transport.*`` implements RC Write/Send/Read/Atomic processing and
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
* ``test/roce-read-recovery-test.cc`` covers Read result assembly, suffix retry,
  replay retirement, mixed confirmation order and callback lifecycle.
* ``test/roce-atomic-replay-test.cc`` covers CAS/FAA original values, pending and
  completed duplicates, shared Read/Atomic FIFO retirement and lifecycle.
* ``test/roce-dcqcn-test.cc`` covers per-QP ECN/CNP, shared rate calculations,
  wire pacing, traffic-class isolation, incast, recovery and owner shutdown.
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

The RoCE case configures ``Operation WRITE`` (default), ``SEND``, ``READ``, ``CAS`` or ``FAA``,
``PathMtu`` (1..4096, default 4096), ``RetryTimeoutNs`` (default 1000),
payload bytes, initial send/receive PSN,
link bit rate, propagation delay, switch processing delay, and fixed execution
delay. By default it uses two endpoints, one switch, static IPv4/MAC addresses,
and a QP pair allocated before traffic. QPNs are node-local and allocated
monotonically from 3 through ``0xfffffe``.

Mixed workload and reports
--------------------------

The RoCE-only quick entry uses the same driver without a protocol selector:

.. code-block:: console

   $ python3.12 ./ns3 build -j6 roce-quick-example
   $ python3.12 ./ns3 run --no-build \
       'scratch/roce-quick-example --case-path=scratch/20261029-roce-demos/01-line-rate'

``scratch/roce-demos/README.md`` is the stable index for the RoCE examples and
experiment packages. The four runnable five-endpoint cases are documented in
``scratch/20261029-roce-demos/README.md``:
16-QP line-rate aggregation, oversubscribed incast with ECN/DCQCN/PFC,
bidirectional mixed operations, and reliable recovery after a data-frame loss.
Each case records predictions and has a standard-library runner that saves
reports and compares observed completion and network metrics with those
predictions. These examples use ``roce-quick-example`` and the RoCE runner,
``RoceNetDevice``, and ``RoceSwitch``. They read ``roce.conf`` and
``workload.txt``; they do not use the Unified Bus traffic/TP case path.

The formal mixed case uses two 100-Gbps sources and an 8-Gbps target on one
switch, four paired QPs, three priorities and eight Write/Send/Read/CAS/FAA
operations. Its small egress queue exercises the existing RC recovery path.
Run it through the same entry point:

.. code-block:: console

   $ build/src/roce/examples/ns3.44-openusim-network-example-default \
       --NetworkProtocol=ROCE_V2 --case-path=src/roce/examples/cases/mixed

``SourceCount`` (default one, 1..253) creates that many sources plus one final
endpoint. All endpoints may submit work, including the final endpoint for
bidirectional traffic. ``UplinkDataRate`` sets source link rates and defaults
to ``DataRate``, which sets the final endpoint's link rate. ``Workload`` selects
a file relative to the case directory, with nine whitespace-separated columns:

.. code-block:: text

   # source peer qpn peerQpn wr operation bytes dscp start_ns
   0 2 3 13 1 WRITE 32771 0 100
   0 2 3 13 2 SEND 4099 0 100
   0 2 4 14 1 READ 4099 8 100
   0 2 4 14 2 CAS 8 8 500000

Endpoint indices start at zero. Each local QPN has one consistent peer, peer
QPN and data DSCP. Work-request IDs are unique per local QPN. Atomic lengths
must be eight bytes. ``Operation``, ``PayloadBytes`` and ``ReadBytes`` configure
the original single-operation case when no workload file is supplied.

``PortMtu`` (default 9000) limits the complete IPv4 datagram; ``PathMtu`` is
the maximum transport payload segment. Before installing the topology, the
driver checks the largest datagram in both directions, including IB padding,
headers and ICRC. This is a check of a known static path, not dynamic PMTU
discovery. ``EgressQueueBytes`` optionally overrides each switch port's byte
capacity. ``StopTimeNs`` (default 2000000) bounds observation; the mixed case
uses 5000000 to include the existing one-millisecond ACK replay retention.

Each ``RESULT`` identifies endpoint/QPN/work-request/operation, terminal status,
submission/completion time, FCT, completed bytes and requested payload bytes.
``STALLED`` means admitted work remained incomplete when observation ended;
``REJECTED`` means synchronous admission failed. These are distinct from RC
retry exhaustion or executor failure. FCT is completion minus submission time;
unfinished work reports -1. The process exits zero only when every planned
operation succeeds, all local QPs are removed and owner-context checks pass.

Each ``PORT`` reports actual ``PhyTxBegin`` frames, frame bytes, wire bytes,
wire time and received nonzero PFC pauses. Index ``2*i`` is endpoint i's port;
``2*i+1`` is its switch-facing port. Frame bytes include Ethernet header,
padding and FCS; wire bytes add 20 per frame, and wire time sums the physical
serialization time at that port's rate. Control packets and retransmissions
are included on every transmitting hop; these totals are not application
goodput. ``ENDPOINT`` reports executions, received CNP, below-line-rate updates,
owner-context errors and released QPs. ``SWITCH`` reports ECN marks and drop
counts by ``RoceSwitch::DropReason`` (2: no route, 3: TTL expiry).

``PORT`` also reports ``rate_bps``, ``first_tx_ns`` and ``last_tx_end_ns``.
The latter includes the last frame's full serialization time. A port's busy
ratio is ``wire_time_ns / (last_tx_end_ns - first_tx_ns)`` for a nonempty
window; idle ports use -1 for both timestamps. This window excludes resource
retention after traffic finishes and includes gaps between transmitted frames.
The quick demo runner separately computes payload goodput over the operation
submission-to-completion window. It does not divide bytes by ``StopTimeNs``.

The appended ``pfc_pause_episodes`` counts transitions into an applied pause for
each port/priority; nonzero refreshes extend the current episode.  The appended
``pfc_paused_priority_ns`` sums those pause intervals across priorities, clipped
to the simulation stop time.  A zero-quanta resume or timer expiry ends an
interval.  This is applied pause time, not a measurement of blocked useful work.
``pfc_pauses`` continues to count every nonzero update, including refreshes.
``SWITCH peak_ingress_queue_bytes`` is the maximum observed occupancy of any
one ingress queue, using the existing QueueManager trace.  ``TIMELINE`` reports
the first ECN mark, CNP TX/RX, below-line-rate update and applied PFC assert/resume
times; an absent event is -1.  Its PFC time is when the device applies the
received pause, not when the switch first crosses XOFF.  In MPI these endpoint
event minima include only endpoints local to the reporting rank.

For SERIAL Write-only experiments, ``--flow-stats-file=path.csv`` enables an
optional receiver observer; ``--flow-bin-ns=10000`` sets its bin width. The sparse
CSV reports unique and duplicate payload bytes per source/destination QP and
time bin. Analysis must fill absent bins with zero. It uses the production
IPv4/UDP decoder and BTH/RETH types, counting first-arrival PSNs at ``PhyRxEnd``
before RC acceptance, rather than controller rates or operation completions.
The observer assumes each flow stays within one PSN cycle; the long-flow incast
experiments use at most 128 MiB per flow. See
``scratch/20261030-roce-dcqcn-sweep/README.md`` for the sweep and time-series plots.

The driver owns each configured pair. Every terminal operation notifies both
endpoint owners; only the last planned use closes each local QP. Existing
replay timers and pending control work drain before explicit release. Atomic
results are released only after all planned operations of the pair have
terminated. Incomplete work at the finite observation boundary is reported
before service disposal. It does not count as a successful managed release.

``Fault`` is an optional deterministic acceptance impairment, default ``NONE``.
``TTL`` sets selected Write/Send frames to TTL one; ``NO_ROUTE`` omits the final
endpoint route. ``DROP_DATA`` and ``DUPLICATE_DATA`` affect the first selected
data frame. ``REORDER_DATA``, ``REORDER_RESPONSE``, ``REORDER_CONTROL`` (ACK/CNP)
and ``REORDER_CNP`` hold the first matching frame for 2000 ns. Other matching
frames proceed, and ``FAULT hits/overtook`` reports actual impairment. Link
faults use endpoint zero's local link and the first workload row's QPN, so
that row must originate at endpoint zero. The normal codec and transport
remain in use. The broader operation-specific loss/replay cases are covered
by the eight RoCE unit suites.

Parallel execution and acceptance
---------------------------------

Enable the existing parallel runtimes locally:

.. code-block:: console

   $ python3.12 ./ns3 configure --enable-modules=roce --enable-tests --enable-examples \
       --enable-mpi --enable-mtp --disable-werror --disable-precompiled-headers -d default -G Ninja
   $ ninja -C cmake-cache -j4
   $ build/src/roce/examples/ns3.44-openusim-network-example-default \
       --NetworkProtocol=ROCE_V2 --case-path=src/roce/examples/cases/mixed --execution=MTP --mtp-threads=2
   $ mpiexec -n 2 build/src/roce/examples/ns3.44-openusim-network-example-default \
       --NetworkProtocol=ROCE_V2 --case-path=src/roce/examples/cases/mixed --execution=MPI
   $ mpiexec -n 2 build/src/roce/examples/ns3.44-openusim-network-example-default \
       --NetworkProtocol=ROCE_V2 --case-path=src/roce/examples/cases/mixed --execution=HYBRID --mtp-threads=2
   $ build/utils/ns3.44-test-runner-default --suite=roce-network-example --verbose

``SERIAL`` is the default. MPI and HYBRID require exactly two ranks; sources
and switch belong to rank zero and the final endpoint to rank one. The helper
uses the existing ``UbRemoteLink`` between different ranks. MTP maps each node
to its owner logical process; HYBRID combines that mapping with MPI rank
ownership. Submission, completion, execution, feedback, close and release run
in the corresponding node context. The driver uses one simulator run; it does
not repartition nodes or restart parallel simulation to drain resources.

The supported MPI interface is the default granted-time-window interface
(``DistributedSimulatorImpl``, or ``HybridSimulatorImpl`` with MTP). The driver
rejects ``NullMessageSimulatorImpl`` because its management notifications need
the existing causal-control interface. Paired terminal notifications use that
interface in owner context and are simulation management, outside modeled
Ethernet traffic. Frame delivery still uses the real serialized packet path.
The granted-time-window receiver sizes each receive to the serialized MPI
message, including delivery metadata and packet tags, rather than assuming a
2000-byte maximum. The switch consumes its private next-hop tag before sending
the output copy; the original VOQ head retains it on egress rejection.

The system suite invokes ``test/test-network-example.py`` in every compiled
execution mode. It checks the four DCQCN/PFC combinations, bidirectional QP
closure, default timing, 4096-byte PMTU delivery, known-MTU boundaries, finite
stall reports, TTL/no-route retry exhaustion, real loss/duplicate/reordering,
owner contexts and managed release. MPI/HYBRID use two actual processes.
Protocol-specific unit suites supply the remaining detailed first-version
matrix, including Atomic at-most-once execution and PFC pause/refresh cases.
DCQCN paper-reproduction experiments remain a separate deferred validation
task; these tests establish implemented behavior rather than paper fidelity.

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
success. A successful execution emits ``ExecutionCompleted``. Write/Send
return an RC ACK with AETH syndrome ``0x1f``; Read/Atomic return their explicit
data responses with successful AETH where applicable.  An executor failure emits an RC ACK/NAK with
AETH syndrome ``0x63``; the requester turns that response into exactly one
``RoceCompletionStatus::EXECUTION_ERROR`` completion.  A repeated executor
callback is ignored after the operation reaches its terminal state.

``RoceCompletion`` carries local QPN, work-request ID, operation, terminal
status, payload length, and an optional returned data reference.  A workload
callback consumes this record; a later CQ can use the same boundary.  Disposing
the service cancels scheduled execution and reports ``ABORTED`` for accepted
pending requests.  A late external executor callback becomes inert.  Closing
a QP rejects new operations while accepted operations are allowed to drain.

When a retry timeout expires, the service replays the complete data operation up to
``MaxRetries`` times.  If egress backpressure interrupts the initial
submission, the request retains its next unsent segment and resumes there;
once all segments have been submitted, a retry starts from the first segment.
A responder keeps a completed ACK replay record for ``AckReplayTimeout`` (one
millisecond by default), which must cover the peer's retry window when the two
endpoints use different retry settings. A duplicate completed Write/Send produces
an ACK for the most recently completed new request, with the current MSN,
without invoking the executor again. Errors while handling duplicates do not
generate another NAK (C9-115); loss of an original error NAK can therefore end
in requester retry exhaustion. Execution failure or retry exhaustion completes all affected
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

Reliable Read
-------------

``Read(qpn, workRequestId, address, rkey, bytes)`` submits one Read through the
same QP request deque, transmitter, retry timer and completion callback as
Write/Send. The initial packet is one Read Request (``0x0c``) containing RETH
and no payload. It reserves ``max(1, ceil(bytes / PathMtu))`` PSNs for the
responses. A 1 MiB Read with PMTU 4096 therefore emits one initial request and
256 responses. Zero bytes still reserves one PSN and returns one empty Only
response. Reserved PSNs count toward the outstanding packet window. When a
posted queue contains Read, this model conservatively limits its aggregate
posted PSN range to less than half the 24-bit sequence space; Write/Send-only
posting keeps its existing admission behavior.

Responses use First/Middle/Last/Only (``0x0d/0x0e/0x0f/0x10``). First, Last and
Only carry AETH; Middle does not. First/Middle contain one PMTU of payload.
The requester accepts a contiguous prefix, ignores duplicates and retries from
the first missing response. For original request ``(P, A, B)`` and missing
segment ``k``, the retry uses PSN ``(P+k) mod 2^24``, address ``A+k*PMTU`` and
length ``B-k*PMTU``. The responder also accepts shorter subsets made of complete
original response packets, and stops at the requested end. It retains original
response PSNs, opcodes and payloads. Overlapping active retry ranges are merged;
disjoint subsets are sent without adding packets from the intervening gaps.
Retrying only a missing Last produces Last, never Only. A First may carry the responder's pre-increment MSN; Last/Only must
carry the incremented MSN and supply the explicit operation confirmation.

The existing asynchronous executor receives ``RoceOperation::READ``, address,
key and original byte count. A successful result may supply a packet of exactly
that size; an empty result selects zero-filled placeholder bytes. Successful
``completion.data`` contains the assembled data reference. An execution error
or incorrect result length produces a remote operation error NAK. That error
does not create a successful Read result; duplicate errors are silently discarded.
Duplicate Read classification uses current ePSN before
looking up retained data, so a new request after PSN wrap cannot use an old result.

``MaxReadOutstanding`` defaults to one and controls total Read plus Atomic admission independently
of the Write/Send ``SendWindow``. Configure identical PMTU and outstanding
depth at both peers before traffic. Each responder keeps a FIFO of that depth.
A duplicate reuses its record; a valid new Read or Atomic at capacity retires the oldest
record after its response has been submitted. Write/Send and local transmit
completion do not retire results, and Read/Atomic results have no millisecond
TTL. A pending or unsent result participates in QP drain. Closing an idle
Read-only QP releases its dormant cache. Atomic results require the explicit
management release described below; error and service disposal clear them.

This model caches the asynchronous Read result and invokes the executor once
per accepted original Read. That is a deterministic modeling policy, not the
Atomic exactly-once guarantee: the RC specification also permits regeneration
of Read data on retry. Atomic uses the same FIFO and requires at-most-once execution.

Mixed operations enter one FIFO executor. Earlier Write/Send execution finishes
before Read First/Only can implicitly acknowledge it. Later Write/Send ACKs,
including cached duplicate ACKs during a Read replay, follow all preceding
Read response submissions. A deferred ACK remains in its existing replay
record while device backpressure blocks it. The requester retains implicit
confirmation from a later Read until its preceding operation prefix can
complete. It completes in
submission order and requires every Read response byte; an ordinary ACK cannot
complete Read or skip a missing response. The FIFO execution policy is stronger
than the minimum ordering permitted by RC.

For a configured Read, set ``Operation READ``, ``ReadBytes 1048576``,
``PathMtu 4096`` and ``RetryTimeoutNs 10000000`` in ``roce.conf``. ``ReadBytes``
defaults to ``PayloadBytes`` when omitted and is valid only for READ. The
example's default executor returns placeholder data. ``roce-read-recovery``
tests returned bytes, loss and suffix replay, PSN wrap, window limits, mixed
ordering, FIFO retirement, independent/bidirectional QPs and owner shutdown
through actual devices, switch fabric and links.

Reliable 64-bit Atomic
-----------------------

``CompareSwap(qpn, workRequestId, address, rkey, compare, swap)`` and
``FetchAdd(qpn, workRequestId, address, rkey, add)`` submit one Atomic through
the existing operation deque, executor, packet pump and retry timer. Addresses
must be eight-byte aligned. Every Atomic consumes one PSN, regardless of PMTU.
CAS uses opcode ``0x13``; FAA uses ``0x14``. The 28-byte AtomicETH contains
64-bit VA, 32-bit R_Key, 64-bit Swap/Add and 64-bit Compare, in that order.
FAA emits zero in Compare. All multibyte fields are in network byte order.
A successful response uses opcode ``0x12`` with a 4-byte AETH and an 8-byte
AtomicAckETH containing the original remote value. An ordinary ACK cannot
complete an Atomic or skip its missing explicit response.

``RoceExecutionRequest`` passes ``swapAdd`` and ``compare`` as host-order
operands. The executor returns the original value in exactly eight
network-order bytes in ``RoceExecutionResult::data``. Empty data selects eight
zero placeholder bytes. The requester exposes the same eight bytes through
``completion.data``. A failed execution or result of any other length uses the
existing remote operation error NAK and completion path. A failed Atomic
duplicate is silently discarded rather than receiving another NAK; if the
original error NAK was lost, the requester can reach retry exhaustion.
The default executor
models successful abstract execution; it does not maintain memory, compare
values, or perform addition. Real MR checks and numerical memory operations
require an injected backend and are not validated by these network tests.

A valid new Read or Atomic reserves one slot in the shared FIFO before
asynchronous execution. Pending duplicates wait for the original callback;
completed duplicates return the saved original value. A duplicate matches the
connection's current duplicate PSN region, saved PSN and Atomic opcode. It
never revalidates the address, key or operands and never invokes the executor.
An opcode mismatch or retired Atomic is silently discarded. A later target
operation cannot change a retained original value. The duplicate Atomic AETH
uses the current MSN; the duplicate itself does not increment MSN. Read replay
preserves its original opcode and bytes, and also inserts the current MSN into AETH.

The FIFO depth is the shared ``MaxReadOutstanding`` limit (default one), with
the same value configured at both peers. Only valid new Read/Atomic admission
advances retirement; duplicates, Write/Send, transmit completion and elapsed
time do not. The Nth subsequent valid new Read/Atomic retires the original
record at depth N. Pending execution and unsent results remain part of QP
drain. QP close drains accepted work and continues serving retained Atomic
retries, including after the first response has been submitted or lost.
``IsIdle()`` means no active work; it does not authorize deletion of a dormant
Atomic result. A connection manager must close paired admission, establish
that all accepted operations have reached their terminal state and both peers
have drained, then call ``ReleaseClosedQueuePair(qpn)`` on a retained closed
QP. That call rejects an open or locally active QP and uses the original
cache/connection removal path. It returns false for an absent QP. The service
does not inspect another node's private connection state; establishing peer
drain is the manager's responsibility. Existing Write/Send/Read-only automatic
release remains available. Service disposal forcibly clears all records and
makes late callbacks inert. All operations use the model's conservative FIFO executor and ordered
completion policy. Full fence semantics and Operation In Progress NAK are
outside this implementation. Retry exhaustion reports failure but does not
prove that the remote Atomic was never executed.

The example accepts ``Operation CAS`` or ``Operation FAA``. ``SwapAddData``
is a decimal unsigned 64-bit operand (default one); ``CompareData`` is valid
only for CAS (default zero). Atomic length is always eight bytes. These
configuration examples use abstract zero original values, whereas
``roce-atomic-replay`` injects recognizable original values and observes actual
requests, responses, retries, shared FIFO retirement and mixed-operation gaps
through endpoints, switch fabric and links.

ECN, CNP and DCQCN
-----------------

Set ``DcqcnEnabled 1`` and ``EcnEnabled 1`` in ``roce.conf`` to enable endpoint
rate control and switch marking. Both default to zero. The switch samples the
selected output traffic class's VOQ plus queued egress frame bytes after ingress
processing. Processing reservations and other classes are excluded. ECT IPv4
packets use the shared UB RED marking probability: zero through ``KminBytes``,
linear to ``Pmax`` at ``KmaxBytes``, and one above that threshold. Non-ECT and
already-CE packets retain their ECN bits; marking preserves DSCP.

Valid CE packets generate an independent CNP for the configured peer QPN,
including valid packets that expose an RC sequence gap. Malformed packets do
not generate feedback. CNP uses opcode ``0x81``, 16 reserved zero bytes and
the triggering packet's P_Key. It traverses actual queues and links, so loss,
backpressure, serialization and propagation affect feedback. ``CnpIntervalNs``
(default 50000) limits successful CNP submissions per receiving QP; feedback
waits through temporary port rejection. Received CNP changes only its local
destination QP's rate state.

Each local QP's Write/Send data and Read responses share one outbound rate.
The paired QP independently controls the reverse direction. Read requests,
Atomic requests/responses, ACK/NAK and CNP use control qualification independent
of the Write/Send window and DCQCN pacing. They still use the real priority
queue and physical link. ``MaxReadOutstanding`` independently limits admitted
Read/Atomic work. This exemption is the model's control-traffic policy.
ACKs still follow preceding Read response submissions, including paced replays.

The shared ``DcqcnRateState`` implements the existing UB alpha, rate-cut,
recovery and pacing calculations. Each protocol owns its feedback codec and
events. RoCE configuration accepts ``InitialRate`` (zero selects line rate),
``AlphaGain`` (default 1/256), ``AlphaUpdateIntervalNs`` and
``RateIncreaseTimerNs`` (both default 55000), ``ByteCounterThreshold`` (default
10 MiB), ``FastRecoveryLimit`` (default five), ``RateAi`` (default 40 Mbps) and
``HyperAiRate`` (default 100 Mbps). Rates clamp to the local line rate. Timers
stop while idle and resume on the next controlled submission. The idle QP
retains its rate and alpha; its next packet uses that saved rate without
credit for elapsed idle time. Close drains accepted work; release, error,
QP disposal and service disposal cancel congestion events. A disposed QP is
terminal and reports ``IsError()`` true. A closed Write/Send/Read-only QP is
automatically released after its final pending CNP and replay records drain.

``Dscp`` selects data DSCP in 0..63. ``DscpPriority<N>`` maps DSCP N to Ethernet
priority 0..7 on endpoints and switches; the default map is priority zero.
``AckDscp`` and ``CnpDscp`` default to -1, which follows the related data class,
and accept an explicit DSCP override. Configure consistent mappings along the
path. ``DcqcnRate``, ``PacedCommit``, ``Cnp`` and switch ``EcnMarked`` traces
expose rate changes, successful pacing charges and feedback/marking events.

Ethernet priority flow control
------------------------------

Set ``PfcEnabled 1`` in ``roce.conf`` to enable PFC on the example's endpoint
ports and switch. The default is zero. Direct users enable each endpoint's
``RoceNetDevice::PfcEnabled`` and the switch's ``PfcEnabled`` attribute; the
switch setting also configures its attached ports. ``SendPfc(enable, quanta)``
sends a real link-local MAC Control frame, consumed by the neighboring port
rather than forwarded through IP.

The untagged frame has destination ``01:80:c2:00:00:01``, EtherType ``0x8808``,
opcode ``0x0101``, a reserved zero octet followed by the eight-bit enable mask,
and eight network-order 16-bit quanta values in priority order 0..7. All eight
values are present. Padding and the abstract FCS bring the frame to 64 bytes;
its transmitter is busy for 84 byte times, including preamble/SFD and IFG.
The existing byte-limited egress queue stores both data and MAC Control.
Control consumes physical queue capacity and wire time, with independent
eligibility when data priorities are paused. Port queue occupancy includes MAC
Control; fabric ingress/shared/headroom counters account for the forwarded
IPv4 frames committed from VOQs. Capacity rejection is retried by
the switch's next refresh evaluation.

Each receiving link has eight independent deadlines. An enable bit of zero
leaves that priority unchanged, including when its quanta field is zero. An
enabled zero immediately resumes the priority; nonzero quanta sets its deadline
to reception time plus ``512 * quanta / local_line_rate`` seconds. A refresh
replaces the previous deadline, so it can shorten or extend the pause. Expiry
resumes service even if a resume frame was lost. The receiver ignores the
reserved enable octet. PFC remains effective for priority zero.

A frame already transmitting finishes normally. The single shared egress
queue then selects the first eligible frame, retaining the order of the
remaining frames and the FIFO order within each class. A paused submission
returns device backpressure; an already accepted frame remains queued. The
shared SP/DWRR fabric skips paused sources and wakes on resume or expiry. A
pause arriving between source selection and its scheduled grant is checked
again before output submission. ACK/NAK/CNP and Read/Atomic control packets
remain subject to their configured Ethernet priority; MAC Control has its
own qualification.

``PfcMode`` selects the existing UB decision hook: ``FIXED`` (default),
``DYNAMIC`` or ``DYNAMIC_PAPER``. Fixed thresholds use ``PfcXoffBytes``
(default 65536) and ``PfcXonBytes`` (32768), measured in full-frame ingress
bytes, with ``0 < Xon < Xoff``. Dynamic policies use the shared queue manager's
existing reserve/shared/headroom configuration. ``SetPfcDecisionHook`` can
supply an existing hook explicitly. Ingress admission/release and periodic refresh reassess all inputs because
dynamic thresholds depend on global shared-buffer usage. Changes to global
egress occupancy enter that evaluation at the next active refresh.

``PfcQuanta`` defaults to 65535 and must be 1..65535 for generated pauses;
resume uses zero. ``PfcRefreshIntervalNs`` defaults to 50000 in ``roce.conf``
(the switch attribute is ``PfcRefreshInterval``). It must be positive and less
than the configured pause duration on every switch link. Continued congestion
refreshes pauses; ingress release crossing Xon sends a resume. Actual control
queueing and propagation may still cause a pause gap; ``PfcState(priority,
quanta, deadline)`` and physical packet traces expose the actual timing.
Device disposal cancels expiry events, and switch disposal cancels refresh.

PFC does not guarantee deadlock freedom or success under persistent packet
loss. In the tests, permanent insufficient headroom reaches bounded RC retry
exhaustion, while loss during a bounded output blockage recovers after that
blockage clears. Bidirectional sustained PFC can stall unsent operations:
if the first packet has not been submitted, its RTO has not started. Tests use
a finite observation window and explicitly release the pause before checking
progress. Thresholds, buffer limits, link rates and timers are configured by
the test, rather than inferred from a timeout alone.

Codec and timer behavior were checked against final IEEE Std 802.3-2012
section 31.4.1.3 (p.519), Annex 31A (pp.747--751), normative Annex 31D
(pp.766--769, Fig.31D-1), and IEEE Std 802.1Qbb-2011 sections 36.1.2--36.1.3.3
(pp.16--18, Fig.36-2). These references establish the modeled MAC Control
behavior; the model does not claim all PHY-specific reaction limits, MACsec,
frame preemption or negotiated DCBX behavior. As with other current frames,
numeric FCS verification is abstract.

Wire format and byte accounting
-------------------------------

The current path emits RC RDMA Write Only (``0x0a``) for a one-packet Write,
or RC Write First (``0x06``), Middle (``0x07``), and Last (``0x08``) for a
segmented Write.  RETH is carried by Only and First.  RC ACK (``0x11``) carries
an AETH.  BTH QPN/PSN are 24-bit network-order fields.  AETH uses syndrome
``0x1f`` for success, ``0x60`` for sequence error, ``0x61`` for invalid request,
and ``0x63`` for remote operation error. First/Middle payloads must fill PMTU;
Last payloads must contain 1..PMTU bytes. A zero-byte message uses Only.
Write, Send and Read admission is bounded by the inclusive 2^31-byte message limit.

A first PSN gap queues one Sequence Error NAK for the missing expected PSN,
after earlier complete operations finish. Further gaps are suppressed until a
valid new expected packet is accepted; valid duplicates may still receive their
normal responses. A corrected packet supersedes an unsent gap NAK. Invalid
length, opcode sequence or Atomic alignment queues an Invalid Request NAK,
drains earlier complete operations and results, and enters the QP error state
after the NAK is submitted. Egress backpressure retains the pending NAK.
The requester accepts a fatal NAK for an already transmitted packet even when
later segments of that request are still waiting for egress capacity.
IPv4 uses DF and UDP destination port 4791, with a stable source port per QP
and zero UDP checksum.  A request's source IP and destination QPN identify its
configured peer context; RC BTH contains no source QPN.
Receivers verify the IPv4 header checksum and require transport version zero.
The QP ``PKey`` attribute defaults to ``0xffff``. Receive checks require a nonzero
15-bit partition ID matching the QP and full membership at at least one peer.
Protocol packets use the local QP P_Key; CNP copies the triggering packet P_Key.
When congestion management is enabled, a valid CE-marked CNP both reduces the
local rate and queues CNP feedback under the same per-QP suppression interval.

IB payload padding aligns to four bytes and is followed by a four-byte ICRC
placeholder.  IPv4 and UDP lengths include ICRC.  Ethernet adds a 14-byte
header, minimum-frame padding if needed, and a four-byte FCS placeholder.
Numeric ICRC/FCS validation is outside this stage.

Let F include the Ethernet header, minimum-frame padding and FCS. Buffer and
DWRR accounting use F. Wire-rate pacing uses F+20 bytes, including eight
preamble/SFD bytes and twelve IFG bytes. At controlled rate R, each successful
device submission sets ``nextEligible = max(now, nextEligible) + 8*(F+20)/R``.
Retransmissions are charged again; rejected submissions do not consume pacing
credit. The device serializes at line rate and accounts IFG once; pacing is
the next submission's eligibility time, not another link serialization delay.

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
decisions for all eight Ethernet priorities. RoCE ports provide the Ethernet
PFC encoding, pause quanta, refresh and timer expiry described above. Full
MR/RQ/CQ/RNR semantics and numerical memory execution are later work.

Specification sources
---------------------

Read behavior is checked against IBTA Volume 1 Release 2.1 (July 31, 2026):
section 9.4.4, p.295 (C9-24/24.1, response layout and replay opcode);
section 9.4.5.3, pp.300--301 (Read/Atomic FIFO retention);
section 9.7.1, p.324 (C9-61, reserved PSN window);
sections 9.7.3.1 and 9.7.4.1.2, pp.329--330/339 (C9-66/C9-75, PSN reservation);
sections 9.7.5.1.2--1.4, pp.349--358 (implicit ACK, dependencies and suffix retry);
and section 9.7.7.1, p.385 (C9-148, MSN). Page numbers are printed page numbers.

Wire rules were checked against IBTA Architecture Specification Volume 1
Release 2.1:

* BTH: Fig. 67 p.266, opcode Table 38 p.268, fields pp.272--274.
* RETH: Fig. 70 p.275 and DMA length p.276.
* AtomicETH and AtomicAckETH: Figs. 71/73, pp.276--278;
  Atomic retry FIFO and duplicate validation: section 9.4.5.3, pp.300--303;
  duplicate results: o9-66--68, pp.359--360; current MSN: C9-149, p.388.
* AETH: Fig. 72 p.277, ACK/credit Table 48 pp.365--366, MSN C9-148
  pp.384--385.
* RoCEv2 IPv4/UDP: Annex 17, CA17-6 p.2116 and CA17-21 p.2119 include ICRC
  in lengths.
* RoCEv2 congestion management: Fig. 361 pp.2131--2132 (CNP layout),
  CA17-44--46 pp.2131--2132 (valid CE feedback, per-QP rate cut and recovery),
  and CA17-29 p.2124 (ignore BTH FECN/BECN).
* Send/Write ACK acceptance versus target execution: section 9.7.5.1.6
  pp.361--362.

The reviewed copy is ``/Users/ytxing/Zotero/storage/2J5MWFUK/RoCE.pdf``.  The
source is external to this repository.
