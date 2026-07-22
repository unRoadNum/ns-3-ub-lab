# Experiment Plan

## Planning Mode

- `experiment-group`
- study type: `interaction-study`
- comparison mode: `absolute-sweep`
- baseline: none
- all 30 matrix rows use `role: sweep`

## Claim

For a fixed 100-host Ring AllReduce workload and fixed network/runtime controls, physical
topology and communication-domain size have a practically meaningful interaction effect on
the topology-aware completion-time lower bound, simulated makespan, and theory attainment.

## Simulator Boundary

- OpenUSim provides simulation-derived behavior, not physical-hardware measurements.
- The formal pre-run bound is the case-driven topology-aware phase lower bound reconstructed
  from generated traffic, topology, routes, and resolved attributes.
- The algorithm-only Ring formula is a sanity reference, not the formal topology-aware bound.
- The lower-bound model ignores protocol headers, control frames, queueing, flow-control
  stalls, congestion-control convergence, retransmissions, and reduce-compute cost.
- Multiple eligible paths use an optimistic splittable-flow relaxation in theory; simulation
  uses runtime `HASH` selection. The resulting gap is expected and must remain explicit.
- Balanced trace changes logging and post-processing cost, not simulated network semantics.

## Factors And Matrix

- factor A, `physical_topology`:
  - `ring`: 100-host physical ring
  - `fullmesh`: 100-host direct full mesh
  - `2dfm10x10`: 10 by 10 hosts; every row and every column is internally full-mesh
  - `clos10l10s`: 100 hosts, 10 leaf switches, 10 spine switches, 10 hosts per leaf,
    full leaf-to-spine connectivity
  - `df-p5a4h1g5`: classic Dragonfly with `p=5`, `a=4`, `h=1`, `g=5`, canonical-pairwise
    global links, and 100 hosts
- factor B, `comm_domain_size`: `4`, `5`, `10`, `20`, `50`, `100`
- every case covers all 100 hosts with equal-sized, non-overlapping communication domains
- domain count by size: `25`, `20`, `10`, `5`, `2`, `1`
- rank mapping is linear: domain `k` contains consecutive host IDs
  `k*comm_domain_size .. (k+1)*comm_domain_size-1`
- matrix order is topology-major in the order above, then communication-domain size ascending

## Fixed Controls

- workload algorithm: `ar_ring`
- data size: `32MB/rank`
- rank mapping: `linear`
- phase delay: `0ns`
- host count: `100`
- every physical link: `400Gbps`, `10ns`
- switch forward delay: `1ns`
- routing algorithm: `HASH`
- shortest-path candidates only
- path source:
  - Ring, Full Mesh, 2D Full Mesh, Clos: automatic all-shortest-path generation
  - Dragonfly: deterministic MIN path over the canonical-pairwise layout
- transport channel mode: `on-demand`
- observability: `balanced`
- remaining UB attributes: one shared runtime-catalog default snapshot resolved during preparation
- runtime RNG: one run per case, `rng-run=10`, timing-offset windows set to zero
- execution order: sequential; do not run builds or simulations concurrently

## Prediction And Reason

### Pre-Registered Prediction

- The six communication-domain sizes will not produce parallel performance curves across all
  five physical topologies after accounting for the algorithm-only Ring size term.
- Full Mesh will be the least sensitive to communication-domain placement because every Ring
  neighbor transfer has a direct physical link.
- The 2D Full Mesh will show locality alignment at domain sizes 5 and 10; larger domains cross
  row boundaries, while size 4 creates some boundary-straddling domains.
- Clos will show locality alignment at sizes 5 and 10 within one leaf; size 4 creates some
  boundary-straddling domains and sizes 20, 50, and 100 cross progressively more leaves.
- Dragonfly will align with one router at size 5 and one group at size 20; size 10 stays within
  two routers in one group, size 4 creates some router-boundary crossings, and sizes 50 and 100
  cross groups.
- The physical Ring will follow a different trend: linear domains stay on contiguous arcs, but
  domains smaller than 100 contain a multi-hop logical-ring closure, while size 100 aligns the
  logical and physical closure edge.
- Theory and simulation interaction residuals should broadly agree in direction when topology
  capacity and path structure dominate. Queueing and protocol behavior may amplify simulation
  penalties without changing the theory ordering.

### Reason

Linear rank mapping makes communication-domain boundaries coincide or conflict with rows,
leaf attachments, Dragonfly router/group boundaries, and physical-ring closure structure at
different sizes. Those topology-specific alignment points create the proposed interaction.

## Falsification Signals

- For theory and simulation separately, compute the log-additive interaction residual:

  `I(t,d) = log(T(t,d)) - topology_mean(t) - domain_size_mean(d) + grand_mean`.

- Interpret `exp(I)-1` as the percentage departure from a purely multiplicative two-main-effect
  model. `abs(exp(I)-1) >= 5%` is the pre-registered practical interaction threshold.
- The main interaction claim is weakened or rejected if the topology curves are approximately
  parallel and interaction residuals are generally below 5% after accounting for the Ring size
  term.
- A topology-locality prediction is rejected if its row, leaf, router, or group alignment points
  show no relative topology penalty change with valid evidence.
- The Full Mesh prediction is rejected if it is not the least domain-size-sensitive topology and
  the input, route, and metric evidence is valid.
- The joint theory/simulation explanation is weakened if their interaction structures remain
  directionally inconsistent across valid cases.
- A simulation faster than the theoretical lower bound is an anomaly, not immediate scientific
  falsification. Check units, payload definitions, route resolution, phase dependencies, and
  makespan extraction first.
- Missing inputs, incomplete routes, failed cases, missing metrics, or fixed-control drift produce
  `inconclusive`, not an invented conclusion.
- With one fixed RNG seed, the 5% threshold is practical rather than statistical; no p-values or
  statistical-significance claims are planned.

## Evidence Plan

- primary theory metric: `completion_time_lower_bound` (`theory-derived`)
- primary simulation metric: whole-case AllReduce makespan over all 100 hosts (`trace-derived`)
- primary comparison: `completion_time_attainment = T_theory_lower_bound / T_sim`
- secondary per-rank effective bandwidth: `32MB / makespan`
- secondary aggregate payload bandwidth: `100 * 32MB / makespan`
- diagnostic proxy: matching theoretical bottleneck source-port run-average `Tx` utilization
- `task_statistics.csv` is task-level timing evidence; one task's throughput must not represent
  the whole AllReduce
- `throughput.csv` is per-port-direction evidence; it must not be treated as an end-to-end metric
- analyze the complete absolute table and preserve failed, skipped, paused, negative, and
  inconclusive rows

## Checkpoint Policy

- `checkpoint_policy: pause_for_user`
- `manual_approval_gate: false`
- normal checkpoint success does not pause execution
- pause when preparation invalidates a matrix row, theory exposes an input anomaly, required
  evidence is absent, simulation is faster than the lower bound, fixed controls drift, or early
  evidence contradicts the pre-registered prediction strongly enough to require a matrix review
- do not rank, prune, or delete matrix rows automatically

## Pre-Run Theory

- `pre_run_theory: enabled`
- user approval authorizes input preparation plus case-local theory calculation only
- theory must run independently for every preparation-ready row in matrix order
- theory failures do not automatically skip a case or abort later rows
- simulation requires a later complete run/skip selection and separate explicit approval

## Artifact Contract

### Package-Level Planning Artifacts

- `experiment-plan.md`
- `matrix.yaml`
- `command-manifest.yaml`
- `run-ledger.md`
- `cases/<case-id>/experiment-spec.md`
- `execution-selection.yaml` must not exist until the user selects future simulation cases

### Required Case Inputs After A Future Preparation Approval

- `node.csv`
- `topology.csv`
- `routing_table.csv`
- `traffic.csv`
- full resolved `network_attribute.txt`
- `transport_channel.csv` is intentionally absent in `on-demand` mode

### Case-Local Theory Artifacts

- `output/theory_summary.json`
- `output/theory_report.md`

### Simulation And Comparison Artifacts

- exact command, return code, start/end time, runtime switches, and explicit failure text
- console log and `runlog/`
- `output/task_statistics.csv`
- `output/throughput.csv`
- `output/validation_summary.json`
- `output/validation_summary.csv`
- `output/validation_report.md`

No package-level theory summary is allowed. Cross-case tables are reconstructed in matrix order
from case-local structured artifacts.

## Planning-Only Generation Contract

- purpose: persist the approved experiment-group design without preparing inputs or running work
- outputs: only the package-level planning artifacts and per-case `experiment-spec.md` files
- overwrite policy: fail rather than overwrite an existing package root
- forbidden actions: create case CSVs, create preparation scripts, calculate theory, create
  `execution-selection.yaml`, configure/build ns-3, or execute a simulation

## Startup Readiness

- required source, tool-submodule, smoke-case, and runner artifact paths were found read-only
- intended runtime is WSL Ubuntu with Python 3.12
- standard `cmake-cache/` is currently missing
- WSL Python currently lacks required `tqdm`; preparation used native Windows Python
- WSL Python currently lacks optional `scipy`; pre-run theory used native Windows Python with
  SciPy for cases that exposed multiple eligible paths
- an existing non-standard `build-wsl/CMakeCache.txt` has MTP enabled and does not satisfy the
  standard startup gate
- the runtime parameter catalog was present and fresh, so preparation did not refresh it or query
  ns-3; simulation startup readiness remains unresolved

## Analysis Notes

- all 30 case inputs passed prepare-only validation
- all 30 case-local pre-run theory calculations succeeded in matrix order
- pre-run theory prediction status: first four topology curves coincide under the ideal bound;
  Dragonfly diverges at communication-domain sizes 50 and 100 due to inter-router contention
- prediction-vs-simulation status: `not-run`
- pre-run theory decision: enabled on `2026-07-21`
- simulation execution remains unauthorized
