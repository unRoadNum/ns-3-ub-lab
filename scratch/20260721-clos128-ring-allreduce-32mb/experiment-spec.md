# Experiment Spec

## Planning Mode

- `single-case`
- Package root: `scratch/20260721-clos128-ring-allreduce-32mb/`
- Current scope: completed simulation, trace parsing, and post-run theory comparison
- Case-input preparation: completed in `prepare-only` mode on `2026-07-21`
- Simulation execution: completed on `2026-07-21` with `--mtp-threads=8`

## Goal

- Evaluate the theoretical performance bounds and simulated performance of one
  128-rank Ring AllReduce on a 128-host, two-layer Clos fabric.
- Compare simulation completion time and bandwidth with topology-aware theoretical
  lower and upper bounds using consistent payload definitions.
- Preserve enough task and port evidence to investigate the theory-to-simulation gap
  without enabling full per-packet tracing.

## Topology

- Family: `clos-spine-leaf`
- `host_num`: `128`
- `leaf_sw_num`: `8`
- `spine_sw_num`: `16`
- Hosts per Leaf: `16`
- Host-to-Leaf connectivity: each host connects to exactly one Leaf.
- Leaf-to-Spine connectivity: every Leaf connects to all 16 Spines.
- Host-to-Leaf bandwidth: `400Gbps`
- Leaf-to-Spine bandwidth: `400Gbps`
- Host-to-Leaf propagation delay: `20ns`
- Leaf-to-Spine propagation delay: `20ns`
- Link multiplicity: one link per planned adjacency.
- Forwarding delay: `1ns` in the generated `node.csv`.
- Per-Leaf downlink capacity: `16 * 400Gbps = 6.4Tbps`.
- Per-Leaf uplink capacity: `16 * 400Gbps = 6.4Tbps`.
- Oversubscription at each Leaf: `1:1`.

## Topology Realization

- Realization mode: `supported-family`
- Planned node IDs:
  - hosts: `0..127`
  - Leaves: `128..135`
  - Spines: `136..151`
- Planned physical adjacencies:
  - 128 host-to-Leaf links
  - 128 Leaf-to-Spine links
  - 256 total links
- The case-local `generate_topology.py` imports
  `scratch/ns-3-ub-tools/net_sim_builder.py` as a library.
- Route generation must use the automatic compressed route-table path.
- Do not copy or modify a `user_topo_*.py` example.
- Topology files were generated after explicit `prepare-only` approval.

## Workload

- Family: `ar_ring`
- Generator: `scratch/ns-3-ub-tools/traffic_maker/build_traffic.py`
- `host_num`: `128`
- `comm_domain_size`: `128`
- Communication domains: one domain containing all hosts.
- Rank count: `128`
- `data_size`: `32MB` per rank for one collective.
- Exact generator conversion: `33,554,432` bytes per rank.
- `rank_mapping`: `linear`
- Planned rank-to-host mapping: rank `i` maps to host `i` for `i in 0..127`.
- `phase_delay`: `0ns`
- Operation type: generator-native `URMA_WRITE`.
- Priority: generator-native default (`7`).
- Generated schedule: `254` phases and `32,512` transfer tasks.
- The generated `traffic.csv`, including its exact byte conversion, phase IDs, and
  dependency DAG, is the formal workload source of truth.
- Do not hand-write `traffic.csv` for this built-in workload.

## Routing Intent

- `routing_algorithm`: `ADAPTIVE`
- `use_shortest_paths`: `true`
- `path_source`: `auto-path-finder`
- Route-table format: compressed ranges are allowed.
- Non-shortest route candidates are not allowed.
- Cross-Leaf traffic is expected to expose 16 equal-cost shortest Spine choices.
- Runtime adaptive path selection is part of the simulated behavior; it must not be
  replaced by a fixed-path assumption during simulation.

## Network Overrides

- Explicit semantic overrides:
  - `ns3::UbRoutingProcess::RoutingAlgorithm = "ADAPTIVE"`
  - shortest-path-only candidate selection enabled
- All other Unified Bus protocol, flow-control, congestion-control, queue, allocator,
  and VL parameters remain at the current runtime defaults.
- `network_attribute.txt` is a full resolved catalog snapshot, not a patch copied from
  an existing case.
- Parameter source: `.openusim/project/parameter-catalog.json`, generated previously by
  `runtime-query-v1` and reused without invoking ns-3 because the cache was newer than
  the existing UB binary, the current UB runtime sources were unchanged, and the
  writer's cache check reported it as current.
- Resolved shortest-path key:
  `ns3::UbTransportChannel::UseShortestPaths = "true"`.
- The `balanced` observability preset is an attribute overlay and does not change the
  intended network semantics.

## Transport Channel Mode

- `transport_channel_mode`: `on-demand`
- `transport_channel.csv` is not expected and must not be required.
- Compressed route generation must write topology configuration without precomputed
  transport channels.

## Observability

- Preset: `balanced`
- Intended parsed evidence:
  - `task_statistics.csv`, including task timing evidence needed for completion time
  - `throughput.csv`, providing per-port-direction run-average throughput evidence
- Full per-packet, per-hop tracing is not requested.
- The preset was resolved through the repo-local observability helper rather than by
  hardcoding trace-switch keys in the topology or workload generators.
- Stronger logging may increase wall-clock and post-processing cost, but observability
  must not be interpreted as changing simulated network throughput semantics.

## Theory Validation Plan

- All required case inputs now exist for formal pre-run theory validation:
  `traffic.csv`, `topology.csv`, `routing_table.csv`, `network_attribute.txt`, and
  `node.csv` when available.
- Formal model: topology-aware, case-driven phase model.
- `route_mode`: `auto`
- Because cross-Leaf transfers have multiple eligible shortest paths, the theoretical
  model is expected to use an optimal splittable-flow relaxation. If so, SciPy is an
  optional preparation-time requirement; equal path splitting is not an acceptable
  fallback.
- Treat theoretical completion time as an optimistic lower bound and bandwidth as an
  upper bound. The result is not an exact prediction of the runtime `ADAPTIVE` path
  trajectory.
- Planned theory metrics:
  - `completion_time_lower_bound`
  - `per_rank_effective_bandwidth_upper_bound`
  - `aggregate_payload_bandwidth_upper_bound`
  - `wire_bandwidth_upper_bound`
  - bottleneck phase and resource
- Planned post-run metrics:
  - simulated completion time
  - simulated bandwidth using matching payload definitions
  - completion-time attainment: theory lower bound divided by simulated time
  - bandwidth attainment: simulated bandwidth divided by theory upper bound
- The registered algorithm-only Ring formula may be reported as a sanity reference.
  The case-driven result remains the formal bound.
- AllReduce schedule conformance is not validated independently; the generated phase
  DAG is consumed as provided.
- Standard theory exclusions include protocol headers and control frames, queueing,
  flow-control stalls, congestion-control convergence, retransmissions, and reduce
  compute cost.

### Pre-Run Theory Result

- Status: `success`
- Validation date: `2026-07-21`
- Command:
  `python .codex/skills/openusim-theory-validate/scripts/theory_validate.py --case-dir scratch/20260721-clos128-ring-allreduce-32mb --mode pre`
- Model: `case-driven topology-aware phase`
- Support level: `verified`
- Rank count: `128`
- Bytes per rank: `33,554,432`
- Total modeled wire bytes: `8,522,825,728`
- Phase count: `254`
- Completion-time lower bound: `1,331,691.52ns` (`1.33169152ms`)
- Per-rank effective-bandwidth upper bound: `201.5748031496071Gbps`
- Aggregate payload-bandwidth upper bound: `25,801.57480314971Gbps`
- Wire-bandwidth upper bound: `51,200.000000000204Gbps`
- Bottleneck phase: `0`
- Bottleneck type: `link`
- Bottleneck resource: `0:0->128:0`
- Per-phase lower bound: `5,242.88ns`
- Longest modeled path-delay bound: `83ns`, comprising `80ns` link delay and
  `3ns` switch processing delay.
- Route solver: `scipy.optimize.linprog-highs`
- Multipath phases: `254/254`
- SciPy used: `yes`
- Compressed routing coverage:
  - 404 total route rows
  - 144 exact rows
  - 260 range rows
- Algorithm-only Ring sanity reference: `1,331,691.52ns`; this is reference-only
  even though it equals the case-driven result for this case.
- Schedule validation: `not-performed`; the generated phase DAG was consumed as-is.
- Host injection and receive limits were not modeled because no separate confirmed
  host-capacity constraints were available.
- Solver warning: multipath LP is an optimistic splittable-flow relaxation; the
  configured non-spray routing may attain a slower simulated result.

## Expected Artifacts

- Created planning artifact:
  - `experiment-spec.md`
- Prepared case inputs:
  - `generate_topology.py`
  - `node.csv`
  - `topology.csv`
  - `routing_table.csv`
  - `traffic.csv`
  - `network_attribute.txt`
- Intentionally omitted case input:
  - `transport_channel.csv`
- Pre-run theory outputs:
  - `output/theory_summary.json`
  - `output/theory_report.md`
- Produced simulation and parser outputs:
  - `runlog/` with 842 trace files
  - `output/task_statistics.csv`
  - `output/throughput.csv`
- Console output was observed during execution but was not persisted as a separate file.
- Produced post-run comparison outputs:
  - `output/validation_summary.json`
  - `output/validation_summary.csv`
  - `output/validation_report.md`

## Startup Readiness

- Read-only startup check date: `2026-07-21`.
- Confirmed present:
  - `./ns3`
  - `scratch/ns-3-ub-tools/`
  - `scratch/ns-3-ub-tools/requirements.txt`
  - `scratch/ns-3-ub-tools/net_sim_builder.py`
  - `scratch/ns-3-ub-tools/traffic_maker/build_traffic.py`
  - `scratch/ns-3-ub-tools/trace_analysis/parse_trace.py`
  - `build/`
  - `scratch/2nodes_single-tp/`
- The tools submodule is initialized at the commit recorded by the parent repository.
- Existing `ub-quick-example` ELF artifacts were found under `build/`, dated
  `2026-07-16`.
- Blocking startup fact: `cmake-cache/` is missing, so the existing build cannot be
  claimed to match the current source tree or configure options.
- Confirmed in the WSL environment during the read-only check:
  - Python `3.12.3`
  - Ninja `1.11.1`
- WSL CMake and compiler checks were not completed because the WSL service returned
  `E_UNEXPECTED` during the read-only probe.
- Python package imports and the default smoke case were not executed.
- Readiness state:
  - ready for planning: `yes`
  - case-input preparation: `complete` using the validated cached runtime catalog
  - ready for pre-run theory validation: `yes`
  - ready for simulation execution: `no`
- Before simulation execution, a separately approved startup step must restore a
  current configure cache and build, refresh the runtime parameter catalog, and
  resolve any remaining WSL toolchain uncertainty.

## Execution Record

- Case path: `scratch/20260721-clos128-ring-allreduce-32mb/`
- Preparation mode: `prepare-only`
- Preparation status: `ready`
- Preparation date: `2026-07-21`
- Simulation status: `completed`
- Execution environment: WSL Ubuntu, working directory `/mnt/d/Project/ns-3-ub`
- Exact repository command:

  ```bash
  python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=scratch/20260721-clos128-ring-allreduce-32mb --mtp-threads=8'
  ```

- Exact host invocation:

  ```powershell
  wsl -d Ubuntu -- bash -lc "cd /mnt/d/Project/ns-3-ub && python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=scratch/20260721-clos128-ring-allreduce-32mb --mtp-threads=8'"
  ```

- Runtime switch: `--mtp-threads=8`; local MTP mode was enabled.
- Attempt 1 return code: `1`
  - Failure occurred while loading `network_attribute.txt`, before simulation started.
  - Cause: CRLF left a trailing `\r` in the raw-text attribute value `"false"`.
  - Resolution: normalized only `network_attribute.txt` line endings from CRLF to LF;
    parameter keys and values were unchanged.
- Attempt 2 return code: `0`
- Program-reported wall-clock timing:
  - `config`: `450us`
  - `run`: `108.844790s`
  - `trace`: `154.899799s`
  - `total`: `267.904933s`
- Produced input artifacts:
  - `generate_topology.py`
  - `node.csv`
  - `topology.csv`
  - `routing_table.csv`
  - `traffic.csv`
  - `network_attribute.txt`
- Input gate: `ok`; no required files missing for `on-demand` mode
- Structural validation:
  - node ranges and port counts matched the 128/8/16 topology
  - 256 links: 128 host-to-Leaf and 128 Leaf-to-Spine
  - all links used `400Gbps` and `20ns`
  - compressed route generation reported complete routes for `152/152` nodes
  - 404 compressed routing rows
  - 32,512 sequential tasks across 254 phases, 128 tasks per phase
  - task endpoints, size, opcode, priority, delay, and dependencies passed checks
  - `transport_channel.csv` correctly absent for `on-demand` mode
  - `output/` and `runlog/` absent after preparation
- Pre-run theory status: `success`
- Pre-run theory artifacts:
  - `output/theory_summary.json`
  - `output/theory_report.md`
- Theory command runtime: approximately `36.6s`
- Simulation and parser output inventory:
  - `runlog/`: 842 files, 5,465,957,772 bytes total
  - 138 `PacketTrace` files, 168,046,870 bytes
  - 288 `PortTrace` files, 974,445,350 bytes
  - 288 `QueueTrace` files, 4,289,698,940 bytes
  - 128 `TaskTrace` files, 33,766,612 bytes
  - `output/task_statistics.csv`: 32,512 task rows
  - `output/throughput.csv`: 576 port-direction rows
- Parser status: processed all 32,512 tasks; all tasks had complete packet timestamps.
- Explicit run errors: the first CRLF-related startup failure was resolved; no unresolved
  execution error remains.
- Post-run theory comparison status: `success`
- Post-run comparison command:

  ```bash
  python .codex/skills/openusim-theory-validate/scripts/theory_validate.py --case-dir scratch/20260721-clos128-ring-allreduce-32mb --mode post
  ```

- Post-run comparison return code: `0`
- Post-run comparison artifacts:
  - `output/validation_summary.json`
  - `output/validation_summary.csv`
  - `output/validation_report.md`

## Validation Notes

- The topology sizing constraint is satisfied: `128 % 8 == 0`.
- The requested 16 Spines match `128 / 8` for the supported two-layer Clos pattern.
- `ADAPTIVE` was verified against the current C++ `MakeEnumChecker` source.
- Exact runtime default values are intentionally deferred until the project parameter
  catalog can be refreshed from a current build.
- The user authorized case-input generation and pre-run theory analysis only.
- No configure, build, smoke execution, or simulation execution was authorized by the
  `prepare-only` approval.

## Analysis Notes

- Simulation, parser, and post-run theory comparison results exist; deeper causal analysis
  has not been performed.
- The theoretical completion-time lower bound is `1.33169152ms` and the per-rank
  effective-bandwidth upper bound is `201.5748031496071Gbps`.
- The result is link-bound in phase 0 at host uplink `0:0->128:0` and uses an
  optimistic splittable-flow relaxation in every phase.
- `output/task_statistics.csv` covers all 32,512 tasks and `output/throughput.csv`
  provides 576 run-average port-direction records.
- Simulated completion time is `1.49116416ms`, versus the `1.33169152ms` theoretical
  lower bound; completion-time attainment is `0.8930549403762457`.
- Simulated per-rank effective bandwidth is `180.01737380812585Gbps`, versus the
  `201.5748031496071Gbps` theoretical upper bound; bandwidth attainment is
  `0.8930549403762458`.
- Automatic diagnosis status is `supported` with gap class `small-gap`; there are no
  anomaly flags.
- The largest phase gap is phase 186: `5,852.58ns` simulated versus `5,242.88ns`
  theoretical, a `1.116291046142576x` slowdown.
- The theoretical bottleneck source port reached `92.5725%` run-average Tx utilization.
  This supports link-capacity pressure as a contributor but does not prove a complete
  root cause.
- Congestion-control and flow-control traces were disabled, so those two evidence sources
  remain unavailable for deeper diagnosis.
- Future analysis should compare theory and simulation with identical payload and time
  definitions, keep missing evidence visible, and treat `throughput.csv` as
  run-average port evidence rather than proof of phase-local saturation.
