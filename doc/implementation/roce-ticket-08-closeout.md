# RoCE Ticket 08: Ethernet PFC pause and recovery

Completed: 2026-10-29. Implementation commit: `acea838f`.

RoCE ports now implement opt-in Ethernet priority flow control. PFC defaults
to disabled. The switch enables its attached ports through `PfcEnabled`;
direct endpoint users enable each device independently. The configured
example enables both endpoint and switch ports together.

The MAC Control frame uses EtherType `0x8808`, opcode `0x0101`, destination
`01:80:c2:00:00:01`, the reserved/enable octets and eight network-order
16-bit quanta values. Reserved enable bits are ignored on receive. Each
physical port has eight independent pause deadlines, including priority zero.
An enable bit of zero leaves that priority unchanged; enabled zero resumes
immediately. Nonzero quanta sets the deadline to reception time plus
`512 * quanta / local_line_rate`. Refresh replaces the previous deadline,
including a shorter deadline, and cancels the old expiry event.

A PFC frame occupies the existing byte-limited port queue and actual link.
Its complete frame is 64 bytes; physical busy time accounts for 84 byte times
including preamble/SFD and IFG. MAC Control has independent eligibility while
data classes are paused. Physical queue capacity can delay or reject a
control submission, which the switch retries at its next refresh evaluation.
Port queue occupancy includes control frames; shared fabric ingress,
shared-pool and headroom counters account for forwarded IPv4 data.

The existing `UbEgressQueue` stores all frames. A small stable first-eligible
removal operation skips paused classes without changing the order of retained
items. The normal all-eligible path still uses the original FIFO operation.
An in-flight frame finishes, already accepted paused frames stay queued, and
new paused submissions return backpressure. Device expiry or resume wakes
the original sender and shared allocator. SP/DWRR source qualification uses
the existing output adapter; a pause arriving after grant selection is checked
again before output submission and the VOQ remains intact.

The switch directly uses the existing fixed, dynamic and paper-dynamic PFC
decision hooks and shared buffer/headroom admission. Ingress admission and
release, plus periodic refresh, reassess all inputs because thresholds can
depend on global usage. Global egress changes are reflected at the next
active refresh. Configuration exposes `PfcMode`, fixed Xoff/Xon byte
thresholds, pause quanta and refresh interval. Refresh must be positive and
shorter than the configured pause duration on every switch link.

PFC does not change RC retransmission, operation ordering, DCQCN pacing or
ACK/CNP class mapping. Protocol control packets still obey their Ethernet
priority. Sustained bidirectional PFC can stall work whose first packet has
not been submitted, so no initial RTO can be assumed. Persistent insufficient
headroom can exhaust RC retries. A bounded output blockage followed by
available capacity allows the existing RC replay path to recover.

Port disposal cancels pause expiry, and switch disposal cancels refresh.
Synchronous trace callbacks can dispose owners without later access to cleared
resources. The transmitter is reserved before dequeue callbacks, so a callback
that enqueues PFC cannot start overlapping frames. If a synchronous callback
supersedes a switch enable/disable request, the older per-port broadcast stops
and every port retains the newer setting.

Validation on local macOS arm64/default, serial execution, Ninja `-j4`,
MPI/MTP disabled:

- `roce-pfc`: **37/37**, including normal and `MallocScribble=1` runs.
- All **14 focused suites** pass: eight RoCE suites plus `unified-bus`,
  `unified-bus-switch-voq`, `unified-bus-network-resources`,
  `unified-bus-flow-control`, `unified-bus-lifecycle` and
  `unified-bus-lifecycle-storage`.
- Real-link coverage includes all enable bits, 0/1/65535 quanta, reserved
  fields, independent expiry, longer/shorter refresh, lost resume, actual
  serialization/propagation, in-flight completion, retained FIFO order,
  other-priority progress, grant races and control-capacity retry.
- Both SP and DWRR run fixed/dynamic/paper-dynamic incast. Adequate headroom
  drains without loss. A 256-byte headroom case observes real admission loss
  and RC recovery after a configured 20-us output blockage; persistent loss
  separately reports retry exhaustion. The transient stress case has an
  explicit 64-replay budget for its 16-segment operation.
- A finite bidirectional pause observation distinguishes stalled unsent work
  from completion or failure; explicit resume restores both directions.
  Six device trace-disposal phases and switch enqueue/occupancy disposal
  cases pass. A deterministic red/green regression covers a configuration
  callback that re-enables PFC during an older disable broadcast.
- **12 configuration checks** pass. Default and all three PFC policies keep
  the configured five-byte Write completion at `time_ns=546`.
- Final full build succeeds. Final serial unit regression is **185/186**,
  zero crashes. The sole existing failure is `pcap-file`, whose
  `src/network/test/known.pcap` fixture is absent. Exact XML is retained locally.
- `clang-format --dry-run --Werror` and `git diff --check` pass. Independent
  Standards and Spec reviews, including the corrective increment, report
  zero residual findings. Source stayed stable throughout each review.
  The root agent separately compared the old shared FIFO/accounting paths.

Primary sources: final IEEE Std 802.3-2012 section 31.4.1.3, p.519;
Annex 31A, pp.747--751; normative Annex 31D, pp.766--769 and Fig.31D-1;
final IEEE Std 802.1Qbb-2011 sections 36.1.2--36.1.3.3, pp.16--18 and
Fig.36-2. These establish the modeled codec and MAC Control timer behavior;
PHY-specific reaction limits, DCBX negotiation, MACsec and frame preemption
remain outside this model. FCS verification remains abstract.

Commands, logs, normative notes, test results and review records remain local
under `.scratch/roce-rc/validation/ticket08-pfc/`. Ticket 09 is the next serial
integration task: combined operations, reliability and congestion-control
scenarios, followed by its planned parallel-runtime acceptance. The separate
DCQCN paper-reproduction validation remains deferred.
