# RoCE Ticket 09: mixed-operation network acceptance

Completed: 2026-10-29. Implementation commit: `d3fe0cdc`.
Pre-change reference: `b632ee02`.

The formal `openusim-network-example` entry point accepts a workload containing
WRITE, SEND, READ, CAS and FAA across multiple sources, peers and paired QPs.
The existing default UB entry remains available. The supplied mixed case sends
eight operations through a two-source incast with three priorities and a slower
shared output. Its acceptance runs DCQCN/PFC off, either enabled separately,
and both enabled together.

Workload rows identify source, peer, local/peer QPN, work request, operation,
payload length, DSCP and submission time. The entry point validates known-path
MTUs against complete IPv4 datagrams in both directions, including transport
headers, payload padding and ICRC. Output includes each operation's status,
completion time and FCT; actual physical frames, frame bytes and wire time;
and endpoint/switch evidence for execution, retries, ECN/CNP, PFC, drops and
QP release. Physical wire accounting includes 20 byte times per actual frame
for preamble/SFD and IFG, on each traversed link, including control and retries.

Each QP closes after its final planned submission. A paired manager waits for
terminal outcomes on both sides, polls the existing drain condition and calls
`ReleaseClosedQueuePair` in the owner node context. Atomic replay resources
remain until the pair satisfies the existing release conditions. Management
notifications across ranks use the existing causal-control channel; these are
simulator management messages and do not count as simulated Ethernet traffic.
A finite observation reports pending operations as STALLED. Disposal callbacks
after the observation are excluded from runtime results. Successful execution
requires successful operations, released QPs and zero owner-context errors.

SERIAL, MTP, MPI and HYBRID execute the same formal workload. MPI constructs
rank-local work and uses `UbRemoteLink` between ranks; MTP state updates run
on the owning logical process. The granted-window MPI receive boundary now
probes the serialized message size before receiving it, removing the previous
2000-byte buffer truncation exposed by real 4096-PMTU RoCE packets. Timestamp,
node/device decoding and owner scheduling use the existing receive path.
RoCE consumes its private local next-hop tag on the outgoing packet copy, so
that tag is absent from cross-rank serialization and a rejected VOQ head
retains its routing decision.

Real carrier fault modes cover data loss/duplication, data/Read response/ACK/
CNP reordering, TTL expiry and no route. Reordering evidence records a later
frame overtaking a held frame. TTL/no-route tests observe switch drop reasons
and bounded RC retry exhaustion. The example rejects fault configurations
whose first workload source is not the configured fault link's source zero.
The MPI driver supports the granted-window and hybrid simulators; it rejects
`NullMessageSimulatorImpl`, whose receive path is outside this change.

Validation used local macOS arm64/default with MPI and MTP enabled, one build
or test command at a time, and Ninja `-j4`:

- Final full build passes. C++ formatting and `git diff --check` pass.
- `roce-network-example` passes SERIAL, MTP (two threads), MPI (two ranks)
  and HYBRID (two ranks, two threads), also with `MallocScribble=1`.
  Coverage includes the four control combinations, all five operation names,
  bidirectional shared-QP work, actual faults, owner checks and explicit release.
- The default five-byte Write retains completion at 546 ns and FCT 446 ns.
  Its four physical frames total 304 frame bytes and 384 wire bytes.
  An 8195-byte transfer with PMTU 4096 crosses the MPI carrier without
  truncation and checks exact aggregate frame and wire byte counts.
- Known-path MTU boundaries, finite STALLED observation, real drop/retry
  failure, duplicate execution suppression and feedback reordering pass.
- All eight existing RoCE unit suites and seven focused UB unit/lifecycle/
  rerouting suites pass. Six MTP/MPI remote-event, ownership-validation and
  causal/link-order suites pass. Four UB MPI/hybrid launcher suites pass.
- Serial full unit regression is **185/186**, with zero crashes. The sole
  failure is the existing `pcap-file` fixture absence at
  `src/network/test/known.pcap`.
- Independent final Standards and Spec reviews report no residual new-code
  findings. The reviewed implementation stayed unchanged during review.

The full `unified-bus-examples` system suite still fails its existing canonical
local/MPI comparison after 32 passing subcases. Tasks 12 and 14 finish at
2653/2658 ns in opposite order across those modes. A separately compiled MPI
dynamic library from `b632ee02` reproduces the same failure; loader logs verify
that both ranks loaded the old library. Extracted local output bytes match
before/after, and extracted MPI output bytes match before/after. This suite is
recorded as an existing failure, not as passing acceptance. The framework
stops that suite at the failing child; its seven remaining scenario invocations
were executed independently with their existing configuration/traffic and pass,
including the cross-rank dependent DAG and spoofed-MPI-environment case.

The optional generic `mpi-example-simple-2` could not execute: the current
module selection excludes `nix-vector-routing`, so its `simple-distributed`
binary is not generated. UB and RoCE examples do execute on real MPI ranks.
Launcher-based checks use the existing Python 3.12 PATH shim because Python
3.14 rejects this repository launcher's positional argparse action.

This completes the first-version integration ticket with the above existing
regression and environment limitations recorded. Existing protocol recovery,
congestion-control algorithms and wire formats remain the implementation
basis. Default target execution is abstract; full MR/RQ/CQ, real memory value
semantics, dynamic PMTU/routing and external RNIC interoperability remain
outside this model. Strong per-packet CNP marking can leave a larger workload
STALLED within a finite observation; the recorded stress observation is not
claimed as eventual completion. The separate DCQCN paper-reproduction task
remains deferred.

Sources and acceptance boundaries: ADR 0027, the module's `roce-model.rst`,
previous operation/PFC closeouts, and the existing UB remote-link and MPI
causal-control implementation. Local commands, results, old-library comparison
and review records are under
`.scratch/roce-rc/validation/ticket09-integration/`; these artifacts are not
tracked in Git. No push was performed.
