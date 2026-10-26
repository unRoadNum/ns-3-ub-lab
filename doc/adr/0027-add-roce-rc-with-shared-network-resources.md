# Add RoCE RC transport with shared network resources

Status: Architecture and resource-lifetime decisions accepted, 2026-10-26.
Ticket 01 resource interfaces are implemented. RoCE protocol classes follow in subsequent tickets.
See [resource interfaces](../../src/unified-bus/doc/roce-resource-interfaces.md) for the implemented
APIs and validation results.

OpenUSim will select UB or RoCEv2 for an entire simulation network. The initial RoCE model covers RC
Write, Send, Read, Compare-and-Swap and Fetch-and-Add, with abstract asynchronous target execution.
MR/rkey enforcement and full RQ/CQ behavior remain later extensions; Send assumes receive resources
are available. This scope was selected with the user.

Use a node-local `RoceTransportService` and `RoceQueuePair` objects. Requester and Responder are
roles within a QP, not compulsory separately allocated objects. New RoCE classes use the `Roce`
prefix and specification's QP vocabulary. The main configuration concept is `NetworkProtocol`,
selected for the complete network. `RoceTransportService` is installed on an ordinary ns-3 `Node`;
it is separate from the `RoceNetDevice` that represents a network port.

Give the RoCE network its own `RoceNetDevice` and `RoceSwitch` TypeIds so topology types and protocol
defaults are explicit. `RoceSwitch` parses Ethernet/IP/UDP forwarding fields and owns RoCE-specific
ECN/PFC handling; it does not interpret RDMA opcodes during transit. Reuse serialization header types
from ns-3 and reuse the existing queue, buffer, routing-candidate, and arbitration mechanisms where
they are genuinely protocol-neutral. A complete `InternetStack` is not required for this custom
forwarding path. Link delivery uses the existing UbLink/UbRemoteLink through opaque NetDevice
endpoints and receive callbacks; queue access uses a standalone UbEgressQueue header.

Reliability and congestion algorithms are reused through the smallest necessary extraction from
their current active paths. UB codecs retain UB wire semantics; RoCE codecs supply BTH and the
operation-specific headers. Their concrete mismatch is the wire layout, RC operation sequencing,
Read response PSN allocation and Write/Send acknowledgement completion, so a distinct codec and
operation policy are necessary. Reuse existing generic tools directly. Extract small equivalent mechanisms only when both
protocols need them; do not require generalizing the complete UB retransmission controller.

ADR 0021's allocator timing remains authoritative. ADRs 0024–0026 retain authority for UB transaction
rules and execution. A shared semantic execution interface, if extracted, preserves their one-time
delay and asynchronous completion behavior while leaving response construction to each protocol.
ADR 0020's owner-local resource lifetime principles apply: QP owners cancel their events and finish
or fail accepted work. Packet traces are evidence, not lifecycle authority.

The trade-off is a small amount of protocol adaptation at existing facilities in exchange for one
resource model and one implementation of shared mechanisms. RoCE-specific protocol state stays local
to the new transport service and QPs, rather than accumulating branches inside UB TA processing.

The network uses the RoCE-aware device/switch path over shared forwarding resources, with standard
ns-3 IPv4/UDP header serialization. RoCE devices compose the existing queue and opaque carrier interfaces. Multi-source arbitration
adaptation follows the first real RoCE callers in tickets 02/03.

Confirmed forwarding and concurrency decisions (2026-10-26): RoceSwitch uses L3 IP forwarding
with a per-hop TTL decrement and Ethernet next-hop address updates from preconfigured addressing,
neighbor and route data. Write/Send operations pipeline within the send window; Read/Atomic
outstanding limits are separately configurable and default to one. RC acceptance, execution and
completion ordering remain distinct.

QP resource lifetime follows the current TP channel management pattern. The standard driver requests
closure after the last planned use of a QP that it created and owns; externally managed QPs are
closed by their owner. New admission stops on closure, while accepted protocol work progresses
until the RC-specific release conditions are met. Resource registration, notifications and cleanup
ordering may share existing mechanisms; UB transport states and release predicates are not imposed
on RC. This models management actions separately from protocol error propagation.

Confirmed network and runtime scope (2026-10-26): model data/control packet loss, duplication and
reordering. TTL expiry and missing routes produce reasoned drop observations; RC handles the
resulting loss through retries. Path MTU is preconfigured and checked against known paths; ICMP
and dynamic PMTU discovery are later extensions. Configurable DSCP mapping selects traffic class
and PFC priority 0..7. ACK/CNP default to the associated data class, with explicit overrides.
Final first-release acceptance includes serial, MTP and MPI execution, including packet delivery,
QP state updates on the owning execution context and resource release.

QP scheduling follows the existing TP scheduling structure with configurable algorithms: SP/DWRR
between traffic classes and RR between eligible QPs within a class. Per-QP scheduling remains an
extension point; the existing inter-class DWRR must not be described as per-QP weighted service.
Reuse eligibility checks and arbitration commit/backpressure accounting with RC-specific eligibility.
Dynamic link failure, recovery and route convergence are later scope; first-release network faults
include the agreed packet-level failures, buffer overflow, missing routes and TTL expiry.

Confirmed first-release scheduling scope: inter-class SP/DWRR and intra-class QP RR.
Per-QP weighted service is a later extension.

Confirmed congestion/flow-control reuse: DCQCN rate/alpha/recovery/pacing algorithms and PFC
fixed/dynamic threshold plus buffer/headroom mechanisms are shared through narrow adapters.
RoCE owns QP bindings, IP ECN, CNP and Ethernet PFC frame/timer behavior. Basic protocol cases
leave DCQCN/PFC disabled while RC reliability stays enabled; cases enable either or both explicitly.
CBFC and CAQM are outside the first-release RoCE path.

Confirmed operation variants: ordinary Write, Send, Read, and 64-bit Compare-and-Swap and
Fetch-and-Add. Immediate-data and invalidation variants are later extensions.

Backend/specification review clarification (2026-10-26): ordinary RC SEND First carries no total
message length. Receive-resource admission accepts an unknown total length, tracks received bytes,
and determines final length at Last/Only using receiver-local state. RC Send/Write ACK indicates
acceptance into the responder fault domain, not necessarily a completed memory write (IBTA Vol.1
section 9.7.5.1.6). The first-release model delays final success acknowledgement until abstract
execution completes as an explicit conservative policy; cumulative and implicit acknowledgements
must follow that policy. This does not establish general RC memory visibility guarantees.
ACK/CNP sharing the data class does not guarantee progress under persistent PFC. Acceptance cases
observe completion, failure or stall within a finite scenario interval, including pauses before the
first transmission when RTO may not yet be active. Link-local PFC control transmission is independent
of the paused data class. Arbitrary-topology PFC deadlock freedom is not claimed.

Implementation specification refinement (2026-10-26): use per-node monotonic QPN allocation in
[3, 0xFFFFFE] without reuse during a simulation; exhaustion is a creation error. QPN 2 is reserved
for MRC in IBTA Release 2.1; the upper exclusion is this model's allocation policy. Read suffix
retries retain original per-PSN response opcodes. Read and Atomic share an outstanding limit and
response-record FIFO, default one; later valid new requests advance retention, duplicate requests
do not. Pending execution remains protected from premature eviction.
Pacing uses Ethernet wire-rate: interval = 8*(frameBytes+20)/rate; port serialization uses the same
byte basis at link rate, without adding pacing as a second serialization delay. Buffer and DWRR
accounting use frameBytes. Local-QP Write/Send data and Read responses share its outbound congestion
state; protocol control packets use independent window eligibility and physical link accounting.

Low-intrusion implementation layout (2026-10-26): place RoCE-specific model, installation helpers
and tests in an independent src/roce module, with a one-way dependency on unified-bus resources.
Register the module with its first production class in ticket 02.
Existing UB protocol files do not depend on RoCE types. Network construction selects the protocol;
shared mechanisms depend on neither protocol's headers or transport objects. Existing generic
helpers remain in place. Only newly extracted implementations with actual UB and RoCE callers
use model/common, introduced as needed. Prefer composition and narrow resource queries/notifications
over generalizing entire switches, ports or transport-channel managers. The first extraction task
is limited to the single-Write network path. RC owns its descriptors and protocol retry decisions;
DCQCN shares rate calculations while protocol adapters own feedback and event bindings.

Ticket 01 isolates the egress queue declaration without moving its implementation or changing
attributes and traces. Existing UB Attach/TransmitStart remain the UB entry points; the generic
carrier carries serialized bytes and does not interpret either protocol.

RoCE file organization follows unified-bus: module CMakeLists.txt registers the library, model/
contains port/switch and resource objects, and model/protocol/ contains wire headers, codecs and
transport processing. Tests, runnable examples and documentation live in test/, examples/ and doc/.
Installation helpers use helper/ following ns-3 conventions. Public files use the roce- prefix;
each class remains in the file matching its responsibility rather than growing one combined model.
