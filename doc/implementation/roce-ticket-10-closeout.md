# RoCE Ticket 10 closeout: shared switch fabric and UB owner lifecycle

Implementation commit: `04c136fda6e4a7a4bc89d86f9ef08b813e331fef` on `feat/roce-model`.
Baseline: `b7daf0d0dd9b70eabaa5bf35d3d8c412249900f6`.

Ticket 10 connected RoCE forwarding to the UB-owned shared switch fabric. RoCE and UB now use the same VOQ storage, queue-manager accounting, headroom, SP/DWRR arbitration, ingress RR selection, output backpressure, and PFC threshold queries. RoCE passes an explicit full Ethernet-frame accounting length to the shared path. The architecture follow-up consolidated the shared allocator event ownership and processing-to-VOQ transfer path.

The closeout batch fixed a pre-existing UB lifecycle defect found during the architecture review. If a synchronous egress enqueue, flow-control, or queue-occupancy callback disposes the owning switch, an already accepted egress packet remains accepted and later commit stages stop. If only the allocator stops, the committed packet still completes accounting and ingress release. Fourteen SP/DWRR tests cover three callback stages, direct and scheduled entry, and runs without external queue/allocator references.

## Validation

- `ninja -C cmake-cache -j4` passed.
- `unified-bus-switch-voq` passed normally and with `MallocScribble=1`; the allocator-only RR/DWRR reentrant-stop tests passed.
- The standalone owner-dispose reproduction passed. The no-external-resource control and dispose variants passed under `MallocScribble=1`.
- All nine affected suites passed: `unified-bus`, `unified-bus-flow-control`, `unified-bus-network-resources`, `unified-bus-lifecycle`, `unified-bus-examples`, `unified-bus-reliable-rerouting`, `roce-switch-fabric`, `roce-single-write`, and `roce-write-recovery`.
- The serial unit run passed 180/181 suites. `pcap-file` remains blocked because `src/network/test/known.pcap` is absent.
- Three complex scenarios ran twice each. All tasks completed with zero packet drops. Generated files, stderr, exit codes, and stdout outside the user-approved real-clock and duration fields matched the pre-refactor results.
- Independent read-only review found no concrete correctness gaps in the owner-close repair. `git diff --check` passed.

Validation artifacts remain in the local `.scratch/roce-rc/validation/ticket10-owner-close-fix/` directory. MPI/MTP were not run. No changes were pushed.
