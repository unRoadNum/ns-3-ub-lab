## Batch Reuse Map

Pre-refactor commit: 645a43136d142ad7161a4b7cca9c624b3da79329
Semantic batch: Per-operation CTP endpoint-port constraints
Old active symbols: UbApp::SendCtpUrmaTraffic, UbJetty::GenWqeSegment,
  UbCtpTransportService::BuildDataPacketWithTaSsn,
  UbCtpTransportService::SelectOutPort, UbCtpTransportService::HandleReceivedPacket
Old call paths: traffic record -> runtime task -> app -> WQE -> WQE segment -> CTP packet/queue
Continuous code blocks reused: Existing CTP packet builder, routing lookup, queue admission,
  response construction, CNA/EID header parsing
Reuse mode: Preserve active algorithms and move endpoint constraints into the existing CTP
  WQE/segment sport and dport fields; do not add endpoint fields or presence bits to either type
Required lifecycle adaptations: Encode wildcard as UINT8_MAX and explicit CNA16 ports as 0..14
  when the CTP WQE is created; copy existing sport/dport during segmentation and reverse the
  request values on the inbound operation used to build a response
Preserved ordering and observable behavior: Entity/VL keys, Jetty reuse, congestion state, queue
  keys, packet header order, explicit-port CNA encoding, wildcard Primary CNA behavior
Existing characterization: CTP compact-header, local response, delayed response, endpoint-port,
  queue and congestion unit tests in src/unified-bus/test/ub-test.cc
Explicit behavior changes: Explicit Task ports cannot affect later or concurrent wildcard Tasks;
  Entity selection moves from traffic rows to App/Jetty control-plane configuration
Excluded paths: RTP, LDST, routing algorithms, congestion algorithms, transport header formats
Focused validation: unified-bus test suite filtered to CTP endpoint-port tests, then targeted
  unified-bus build/test and representative CTP simulations
Re-approval triggers: Any required change to packet parsing order, Entity/VL keys, queue scheduling,
  congestion state, ACK semantics, or RTP/LDST paths

## Current Diff Scope

- Entity registry and runner provisioning: `ub-controller.{h,cc}`, `ub-utils.{h,cc}`,
  `ub-traffic-gen.{h,cc}`, `ub-network-address.h`, `ub-app.h`, and `ub-case-runner.cc`.
- Per-operation endpoint execution: `ub-app.cc`, `protocol/ub-ctp.{h,cc}`,
  `protocol/ub-routing-process.{h,cc}`, and `ub-switch.{h,cc}`.
- Characterization and regressions: `src/unified-bus/test/ub-test.cc`.
- Active cases: five migrated CTP `traffic.csv` inputs and the new
  `scratch/ctp-endpoint-ports` fixture. The `rtp-ctp-micro-ctp-entity-keys` case retains active
  Entity/VL coverage with priorities 7 and 8. Twelve CTP cases referenced by the routing-strategy
  command manifests also pin the supported default EID 1.
- User contract: `scratch/README.md`, `scratch/README_en.md`, `QUICK_START.md`, the two OpenUSim
  toolchain references, and ADR 0022.
- Operational evidence: this task brief. Generated `runlog/` and `output/` artifacts remain ignored.

## Validation

- The toolchain probe resolved this worktree as the repository root, found the existing Ninja
  cache and built runners, and found no worktree-local Python environment. Python checks and trace
  parsing reuse `/Users/ytxing/Documents/ns-3-ub-next-0803/.venv` without installation.
- `ninja -C cmake-cache unified-bus-test test-runner` passed after the shared Entity validator and
  order-independent restricted-filter changes.
- Focused suites passed: routing 2/2, CTP input 8/8, endpoint 16/16, transaction 19/19, and
  lifecycle 13/13. Expected death-test abort diagnostics were emitted by child processes only.
- The complete `unified-bus` suite passed with exit 0.
- Python lifecycle tests passed 38/38 and OpenUSim skill-document tests passed 20/20.
- `scratch_ub-quick-example` rebuilt from the current diff. Direct Ninja does not export the
  documentation alias `ub-quick-example`; this was a target-name/tooling issue, not product failure.
- Representative simulations passed only when they printed `Simulation finished`: active
  Entity/VL 2/2, migrated 32-host Clos 16/16, endpoint local 7/7, and endpoint MTP 7/7.

## Batch Reuse Map: Restricted Routing Candidates

Pre-refactor commit: 645a43136d142ad7161a4b7cca9c624b3da79329
Semantic batch: CTP source-Entity candidate restriction without changing unrestricted forwarding
Old active symbols: UbRoutingProcess::GetOutPort, LookupCandidatePorts, SelectCandidate
Old call paths: RTP/LDST/CTP and switch forwarding -> GetOutPort -> PortSetView -> selector
Continuous code blocks reused: The complete fallback lookup and selector block from GetOutPort
Reuse mode: Keep the old PortSetView path for unrestricted calls; allocate filtered vectors only
  when GetOutPortRestricted supplies an allow-list
Required lifecycle adaptations: None
Preserved ordering and observable behavior: Candidate ordering, primary fallback, route class,
  hash/RR/adaptive selection, excluded ingress port and all unrestricted callers
Existing characterization: unified-bus-routing plus the hot-path allocation observation API
Explicit behavior changes: Restricted calls remove ports outside the sorted Entity member list
Excluded paths: Endpoint-route lookup semantics, routing table contents and selector algorithms
Focused validation: unified-bus-routing
Re-approval triggers: Any change to selector algorithms, routing table representation, endpoint
  lookup fallback or unrestricted candidate order

## Batch Reuse Map: CTP Entity Provisioning

Pre-refactor commit: 645a43136d142ad7161a4b7cca9c624b3da79329
Semantic batch: Host-owned CTP Entity registry and pre-traffic provisioning
Old active symbols: UbUtils topology setup, UbController ownership, ub-case-runner setup ordering
Old call paths: case setup -> topology/ports/routes -> transport setup -> traffic registration
Continuous code blocks reused: Existing NodeList host discovery, UbPort discovery, and runner setup
  sequencing
Reuse mode: Add one controller-owned registry and a two-phase validate/install adapter at the
  runner setup boundary; reuse node and port identities without changing their lifecycle
Required lifecycle adaptations: Registry construction occurs after ports/routes and freezes before
  traffic; default mode creates EID 1 with all local encodable UB ports
Preserved ordering and observable behavior: Node/device creation, route creation, RTP/LDST setup,
  runtime traffic scheduling and all packet algorithms
Existing characterization: Controller Entity lifecycle plus the internal UbUtils default-provisioning
  seam
Explicit behavior changes: the standard runner always provisions default EID 1; additional Entities
  are programmatic controller/App configuration only; all topology/config errors fail before any
  registry installation
Excluded paths: Runtime Entity mutation/deletion, traffic-facing Entity selection and switch routing
Focused validation: unified-bus-ctp-input
Re-approval triggers: Runtime registry mutation, new packet fields, Node/UbPort identity changes or
  Entity selection in traffic.csv

## Batch Reuse Map: Wildcard Destination Entity Routing

Pre-refactor commit: 645a43136d142ad7161a4b7cca9c624b3da79329
Semantic batch: Keep Primary CNA on wire while routing wildcard CTP traffic to one member port of
  the destination Entity
Old active symbols: UbCtpTransportService::SelectOutPort, UbSwitch::ParseCtpPacketHeader,
  UbSwitch::ForwardDataPacket(ParsedCtpHeaders), UbSwitch::GetCtpRoutingKey
Old call paths: CTP source route selection -> packet build; switch CTP parse -> routing lookup -> VOQ
Continuous code blocks reused: Existing EIDH parsing order from CTP receive, existing endpoint-route
  lookup, existing CTP RoutingKey construction and multipath selector
Reuse mode: Read the existing DEID and LBF fields, deterministically resolve one sorted destination
  Entity member, and feed its existing endpoint IP into the existing endpoint-route lookup
Required lifecycle adaptations: Every destination Host registry is frozen before traffic; source and
  switches may read the destination registry but never mutate it
Preserved ordering and observable behavior: Primary CNA remains on wire for wildcard destination,
  explicit Port CNA is unchanged, selector and candidate order are unchanged, Entity/VL state keys
  do not gain ports
Existing characterization: CTP CNA header boundary, CTP routing-key and switch-forwarding tests
Explicit behavior changes: A wildcard destination for a subset Entity follows a route ending at one
  of that Entity's member ports instead of an arbitrary Host ingress port
Excluded paths: RTP/LDST forwarding, CTPH/EIDH/CNA layout, route-table generation, congestion keys
Focused validation: unified-bus-ctp-endpoint and unified-bus-routing
Re-approval triggers: New wire metadata, packet tags, route-table schema changes, or selector changes

## Batch Reuse Map: Traffic Port Validation Boundary

Pre-refactor commit: 645a43136d142ad7161a4b7cca9c624b3da79329
Semantic batch: Preserve shared traffic endpoint-port input while applying CNA16 limits only to CTP
Old active symbols: ParseUint32Field, SetTrafficRecordField, SetTrafficRecordViewField,
  UbApp::SendCtpUrmaTraffic
Old call paths: traffic.csv -> TrafficRecord/TrafficRecordView -> RuntimeTask -> RTP, CTP or LDST
Continuous code blocks reused: Existing uint32 parser and existing CTP WQE construction checks
Reuse mode: Parse optional traffic ports as uint32 for every transport; validate 0..14 at the CTP
  App boundary before Entity membership and uint8 conversion
Required lifecycle adaptations: None
Preserved ordering and observable behavior: RTP and LDST port range, wildcard versus explicit zero,
  traffic row width validation, CTP WQE sentinel conversion and Entity membership checks
Existing characterization: unified-bus-ctp-input parser tests and unified-bus-ctp-endpoint App tests
Explicit behavior changes: Port 15 and larger survive the shared parser but fail if the Task enters CTP;
  old 11-column Entity and 13-column Entity-plus-port headers both fail explicitly
Excluded paths: RTP/LDST send semantics, CTP packet headers, routing and Entity registry definitions
Focused validation: unified-bus-ctp-input and unified-bus-ctp-endpoint
Re-approval triggers: Any need to narrow RTP/LDST port ranges or change the traffic.csv public schema

## Validation Update: Traffic Port Validation Boundary

- Red: `unified-bus-ctp-input` aborted in `ParseTrafficPortField()` on source port 15.
- Green: shared materialized and streaming parsers preserve port 15; CTP App rejects source and
  destination port 15 before Entity membership with a CNA16-specific error.
- `ninja -C cmake-cache unified-bus-test` passed.
- `./build/utils/ns3.44-test-runner --test-name=unified-bus-ctp-input --verbose` passed 10/10.
- `./build/utils/ns3.44-test-runner --test-name=unified-bus-ctp-endpoint --verbose` passed 15/15.

## Validation Update: Restricted CTP Routing and Receive Gate

- `./build/utils/ns3.44-test-runner --test-name=unified-bus-routing --verbose` passed 2/2;
  unrestricted lookups report no temporary filter allocations while restricted lookups do.
- Current CTP send path intersects source Entity members with endpoint routing candidates and
  resolves wildcard destination ports from the frozen peer Entity registry; the endpoint suite
  covers both behavior and empty-intersection failure diagnostics.
- Current receive path validates frozen local Entity, actual ingress UB port, membership, and
  explicit DCNA equality before creating state or dispatching DATA/TAACK/CNP; the endpoint suite
  covers DATA, TAACK, CNP, READ response, and explicit-port mismatch.
- Direct service sends validate both source and destination Entity registries before an explicit
  source port can return early; `unified-bus-ctp-endpoint` passes 16/16 with this regression case.

## Batch Reuse Map: Active Case Migration and Endpoint Fixture

Pre-refactor commit: 645a43136d142ad7161a4b7cca9c624b3da79329
Semantic batch: Separate standard default-Entity CTP cases from endpoint-port coverage
Old active symbols: ub-case-runner traffic registration, five top-level CTP traffic.csv inputs
Old call paths: case directory -> traffic.csv parser -> standard UbApp -> CTP Entity 1
Continuous code blocks reused: topology, routes, network attributes, task rows, phases and runner
Reuse mode: remove only traffic-facing Entity/endpoint columns from legacy Entity cases; add a small
  two-host/two-port case using the existing CSV topology and CTP runner
Required lifecycle adaptations: default provisioning supplies EID 1 on every UB_DEVICE host;
  endpoint fixture remains 11 columns and exercises the runner's internal default provisioning
Preserved ordering and observable behavior: all migrated task fields, task IDs, sizes, delays,
  phase dependencies, routing policy and transport state remain unchanged
Existing characterization: legacy CTP runner cases and endpoint unit tests
Explicit behavior changes: standard cases no longer select Entity or endpoint through traffic rows;
  endpoint fixture covers wildcard, explicit port 0/1, sequential and same-phase concurrent tasks
Excluded paths: historical evidence directories, RTP/LDST cases, topology/routing algorithms
Focused validation: parser, legacy CTP cases, new endpoint fixture in local runtime
Re-approval triggers: any need to change a task row beyond removing the disallowed columns or to
  expose Entity IDs in traffic.csv

## Scope Reassessment: Active Entity/VL Pressure Coverage

- The lifecycle input under `tests/unified_bus_lifecycle/cases/medium-ctp-entity-vl-pressure`
  belongs to the immutable reference manifest. Its traffic file and historical Entity-0 network
  attributes are reference evidence, not an active current-runner case, so this change does not
  rewrite its registered input or output hashes.
- Removing traffic-facing Entity IDs from `scratch/rtp-ctp-micro-ctp-entity-keys` would otherwise
  collapse its two tasks onto the same Entity/VL key. The second task therefore moves from VL 7 to
  VL 8 while retaining its source, destination, size, delay, phase, and operation.
- The active simulation now exercises default Entity 1 across two VLs. Multiple Entities on one
  Host remain covered through the controller/App public seam, and endpoint constraints remain in
  the separate `scratch/ctp-endpoint-ports` fixture.
- This is the only active-case field change beyond removing the rejected Entity/endpoint columns;
  no production state key, selector, packet format, or historical baseline changes with it.

## Validation Update: Full-Suite Fixture Migration

- The initial full-suite abort was not a production order-dependence defect. A temporary suite that
  replayed the full prefix through `UbAppCtpEndpointConstraintsDoNotLeakBetweenTasksTest` passed,
  and boundary diagnostics showed that the endpoint-leak regression itself retained its exact
  endpoint route and passed.
- The first failing caller was the following legacy routing-policy fixture, which installed only a
  Primary-CNA route. Wildcard destination Entity resolution now performs an exact endpoint lookup,
  so the fixture was migrated to install the equivalent port-0 endpoint route.
- Additional legacy direct-service fixtures used nonexistent or unprovisioned peer Entities.
  They were migrated to create frozen peer registries; no production fallback or validation bypass
  was added. The packet-spray TAACK fixture also installs the peer endpoint route on both intended
  response candidates.
- `./build/utils/ns3.44-test-runner --test-name=unified-bus-ctp-transaction --stop-on-failure
  --verbose` passed 19/19.
- `./build/utils/ns3.44-test-runner --test-name=unified-bus-ctp-lifecycle --stop-on-failure
  --verbose` passed 13/13.
- `./build/utils/ns3.44-test-runner --test-name=unified-bus --stop-on-failure --verbose` passed the
  complete suite in 0.475 seconds after the final terminology cleanup. Abort diagnostics in its
  output are expected child
  process checks and the suite exit code was 0.
- The temporary diagnostic suite and all `[DEBUG-ctp-order]` output were removed. Repository search
  finds no shared PortHint maps, APIs, or calls in active source and documentation.

## Validation Update: Toolchain and Representative Simulation

- Repository root: `/private/tmp/ns3-ub-ctp-entity-port-selection`.
- Python validation reused
  `/Users/ytxing/Documents/ns-3-ub-next-0803/.venv/bin/python` (Python 3.12.12); no environment or
  package installation was performed.
- `python -m unittest discover -s tests/unified_bus_lifecycle -p 'test*.py'` passed 38/38.
- `python -m unittest tests.openusim_skills.test_skill_docs` passed 20/20.
- The existing Ninja cache was reconfigured with `NS3_MTP=ON`, `NS3_TESTS=ON`, `NS3_MPI=OFF`, and
  `NS3_ENABLED_MODULES=unified-bus`; `ub-quick-example` then built successfully with `-j 8`.
- Local `scratch/ctp-endpoint-ports` simulation exited 0, printed `Simulation finished`, processed
  7/7 tasks, and reported complete packet timestamp information for all 7 tasks.
- The same fixture with `--mtp-threads=2` exited 0, printed `Simulation finished`, processed 7/7
  tasks, and reported complete packet timestamp information for all 7 tasks.
- `scratch/rtp-ctp-micro-ctp-entity-keys` exited 0, printed `Simulation finished`, and completed
  both tasks using default Entity 1 across VL 7 and VL 8.
- `scratch/clos_32hosts-4leafs-8spines_ctp-entities` exited 0, printed `Simulation finished`, and
  completed 16/16 tasks without interpreting removed Entity IDs as endpoint ports.
- Missing optional Boost, GTK, Doxygen, Sphinx, GSL, and Eigen dependencies were configure-time
  warnings for disabled or optional modules, not product-test failures.

## Preliminary Review Closeout

- Standards and Spec reviews were run independently against `645a4313`.
- Default Entity provisioning delegates membership discovery and validation to the controller-owned
  side-effect-free helpers before installation.
- Restricted routing filtering no longer depends on a sorted caller allow-list; the routing suite
  includes an unsorted allow-list regression.
- Public Entity registry, provisioning, and restricted-routing interfaces now carry Doxygen.
- Production source and public headers contain no `PortHint` API, map, or parameter name; the only
  remaining prose reference describes the removed implementation in ADR context.
- The historical lifecycle baseline remains byte-contract evidence and is not rewritten. Active
  Entity/VL, multi-Entity controller/App, and endpoint-port coverage are separated as described in
  the scope reassessment above.
- Final pre-review `git diff --check 645a4313` passed. Whole-file clang-format is not a valid gate
  for this branch because unchanged baseline regions produce thousands of violations; no bulk
  formatting or unrelated churn was introduced.

## Final Review Fixes and Revalidation

- Standards follow-up: default Entity member discovery now belongs to
  `UbController::CollectDefaultCtpEntityPorts()` and is shared by the runner's preflight and
  installation steps, removing duplicated host-port enumeration without changing validation or
  installation order.
- Spec follow-up: `UbCtpReadResponseReversesEndpointPortsTest` now covers an explicit Port-CNA
  request under `PER_PACKET_SHORTEST_PATHS` and asserts both reversed SCNA/DCNA values and inherited
  response routing type. Together with the existing explicit per-flow and wildcard per-packet
  cases, this closes the requested response matrix.
- `./build/utils/ns3.44-test-runner --test-name=unified-bus-ctp-endpoint --stop-on-failure
  --verbose` passed 16/16; expected abort diagnostics came only from death-test child processes.
- `./build/utils/ns3.44-test-runner --test-name=unified-bus --stop-on-failure --verbose` passed the
  complete suite with exit 0.
- `ninja -C cmake-cache -j 8 scratch_ub-quick-example` confirmed the production runner was current.
- The endpoint fixture passed in local and two-thread MTP modes with 7/7 tasks, complete packet
  timestamps, exit 0, and `Simulation finished` in both runs.
- The migrated 32-host Clos CTP fixture passed 16/16 tasks with complete packet timestamps, exit 0,
  and `Simulation finished`, while provisioning default Entity 1 through the shared controller
  helper.

## Internal Default Provisioning Follow-Up

- The standard runner now calls `UbUtils::CreateDefaultCtpEntities()` without a filename. No Entity
  CSV name, parser, schema, or case-file lookup remains in production source, active tests, or user
  documentation.
- The runner validates every Host's default EID 1 membership before installing any registry, then
  installs and freezes the all-local-port Entity. Programmatic `UbController::CreateCtpEntity()` and
  separate `UbApp`/Jetty Entity IDs retain complete multi-Entity and overlapping-port capability.
- Repository searches found no legacy Entity-file API, filename, parser, or schema in active source,
  tests, or documentation. Historical traffic records with Entity columns remain evidence inputs
  and are rejected if passed to the current runner.
- `ninja -C cmake-cache -j 8 scratch_ub-quick-example` and
  `ninja -C cmake-cache -j 8 unified-bus-test test-runner` both passed on the final worktree.
- Focused suites passed with exit 0: CTP input 8/8, CTP endpoint 16/16, and routing 2/2. The complete
  `unified-bus` suite also passed with exit 0; abort output came only from expected death-test child
  processes.
- OpenUSim skill-document tests passed 20/20 and lifecycle Python tests passed 38/38 using the
  existing main-worktree `.venv`; no environment was created or modified.
- The endpoint fixture passed in local and two-thread MTP modes with 7/7 tasks, and the migrated
  32-host Clos fixture passed 16/16. All three runs exited 0, printed `Simulation finished`, and
  reported complete packet timestamps.
- Independent review found twelve runnable routing-strategy CTP cases that still overrode the App's
  Local and Peer Entity IDs to the now-reserved value 0. Their `network_attribute.txt` snapshots
  were migrated to EID 1; immutable result/evidence copies were left unchanged.
- All five routing-validation CTP smoke commands and all seven routing-suitability CTP transport
  commands were rerun individually. Every run exited 0, completed its single task, printed
  `Simulation finished`, and reported complete packet timestamps.
- The current runtime attribute query reports both `UbApp::LocalEntityId` and
  `UbApp::PeerEntityId` defaulting to 1, so regeneration through the runtime parameter catalog
  preserves the migration.
