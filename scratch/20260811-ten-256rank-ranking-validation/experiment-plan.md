# Experiment Plan

## Planning Mode
- `experiment-group`
- `comparison_mode=absolute-sweep`
- baseline: none; every matrix row has `role=sweep`
- package root: `scratch/20260811-ten-256rank-ranking-validation`

## Claim
For every topology x payload block, the TEN ordering of the five AllReduce algorithms should agree with the
Unified Bus ordering under the same topology, payload, rank mapping, network controls, and deterministic route
contract. The experiment targets relative ordering, not absolute TEN completion-time accuracy.

## Scope And Counts
- topology count: `5`
- algorithm count: `5`
- payload count: `4`
- UB simulation case count: `100`
- TEN logical prediction count: `300 = 100 cases x 3 quantums`
- time quantums: `1ns` primary, `10ns` and `100ns` sensitivity
- `0.5ns` is not executed or planned
- topology x payload blocks: `20`
- pairwise comparisons per block: `10`
- theoretical total pairwise comparisons: `200`

## Topologies

| id | display name | nodes | links | realization |
|---|---|---:|---:|---|
| `fullmesh256` | FullMesh-256 | 256 | 32640 | 256 hosts; every host pair has one direct link; no switches. |
| `ring256` | Ring-256 | 256 | 256 | 256 hosts; host i connects to host ((i+1) mod 256); no switches. |
| `ndfm16x16` | ND-FullMesh-16x16 | 256 | 3840 | host_id=16*row+col; each row and each column is fully connected. |
| `clos32l8s` | Clos-32Leaf-8Spine | 296 | 512 | 256 hosts, 32 leaves, and 8 spines; each leaf has 8 hosts and all 8 spines. |
| `dragonfly256-custom` | Dragonfly-256 custom | 320 | 480 | Custom Dragonfly-like realization; 16 groups x 4 routers; not canonical Dragonfly-256. |

`dragonfly256-custom` is a custom Dragonfly-like realization. It has 16 groups x 4 routers, 4 hosts per
router, 256 host-router links, 96 local-router links, and 128 global-router links. It is explicitly
`canonical_dragonfly=false` and `custom_graph=true`; it must not be described as canonical Dragonfly-256.
The global graph uses one base link per group pair plus extra pairs `(0,1), (2,3), ..., (14,15)`.

## Algorithms

1. `ar_fullmesh`
2. `ar_ring`
3. `ar_nhr`
4. `ar_nhr_oneshot`
5. `ar_rhd`

## Payloads

1. `64KB` = `65536` bytes
2. `256KB` = `262144` bytes
3. `4MB` = `4194304` bytes
4. `16MB` = `16777216` bytes

## Fixed Controls
- rank_count: `256`; host_count: `256`
- one communication domain; comm_domain_size=`256`
- rank `i` maps to host `i`
- link bandwidth=`400Gbps`; link propagation=`10ns`
- host forwardDelay/allocationDelay=`0ns`
- switch/router forwardDelay=`200ns`
- allocationDelay=`0ns`; edge_count=`1`; phase_delay=`0ns`; priority=`7`
- MTP dependency visibility delay=`10ns` for the parallel UB runner; this is a
  runtime look-ahead control and is distinct from traffic `phase_delay` and link
  propagation delay
- traffic opType=`URMA_WRITE`; transport channel mode=`on-demand`
- FlowControl=`CBFC`; VlScheduler=`SP`; RoutingAlgorithm=`HASH`
- UseShortestPaths=`true`; UsePacketSpray=`false`; EnableRetrans=`false`
- no baseline/treatment; no hidden matrix rows; no algorithm-specific route optimization

## Routing Contract
- one deterministic shortest-hop path per source-destination
- equal-hop tie is the lexicographically smallest physical link-ID sequence
- no ECMP, multipath, packet spray, or hash choice among multiple exposed routes
- Dragonfly cross-group global-hop count is diagnostic only and is not a route rejection condition
- topology files and TEN use the same explicit single-path route contract

## TEN Model
- `capacity_slots=1`
- forwarding mode=`action-store-and-forward`
- intermediate buffers=`unbounded`
- deterministic matching
- phase-DAG critical-path calculation
- explicit rank mapping and algorithm-level chunk modeling
- TEN excludes ACK, CNP, PFC, CBFC, retransmission, and congestion-control behavior
- predictions are frozen before simulation and never fitted to UB results

## Trace Policy
```yaml
trace_policy:
  retained_traces:
    - TaskTrace
  discarded_traces:
    - PortTrace
    - PacketTrace
    - all_other_optional_traces
  temporary_trace_cleanup: true
```

The selected observability policy is `TaskTrace-only`. `UB_TRACE_ENABLE` and
`UB_TASK_TRACE_ENABLE` remain enabled; PacketTrace, PortTrace, QueueTrace, and
packet recording are disabled. `UB_PARSE_TRACE_ENABLE` remains enabled so task
summaries can be generated after each case. The final evidence set is
`TaskTrace`, `task_statistics.csv`, `run.log`, `case_summary.json`, and
`wallclock.json`; `throughput.csv` is retained as an empty compatibility
summary when no PortTrace exists.

## Prediction And Falsification
- prediction: within every topology x payload block, TEN and UB have the same pairwise relation for each algorithm pair; exact equality is a tie
- reason: topology, payload, rank mapping, route contract, and network controls are fixed inside each block; only the algorithm changes
- falsification: a completed non-tie pairwise relation mismatch; failed or incomplete cases remain `inconclusive`
- absolute completion time is diagnostic only and must not be used to fit TEN parameters

## Metrics And Wallclock
- TEN ranking metric: modeled `totalTime` per algorithm
- UB ranking metric: `max(taskCompletesTime(us))` from `task_statistics.csv`
- pairwise relation: less-than, greater-than, or exact tie
- TEN wallclock: each per-case per-quantum prediction command from process start through output completion
- UB wallclock: each `./ns3 run --no-build` case command from process start through exit
- both wallclock measures exclude package generation and post-run analysis
- all wallclock records are WSL wallclock records and remain separate from simulated time

## Checkpoint Policy
- `C1_prepare`: validate package and case-input generation contract
- `C2_ten`: verify all 300 planned prediction records are present and stable by quantum
- `C3_64KB_canary`: first 25 cases, all algorithms on all topologies at 64KB
- `C4_payload_wave`: later 256KB, 4MB, and 16MB waves after checkpoint approval
- `C5_analysis`: preserve failed, skipped, paused, negative, and inconclusive rows
- manual approval gate: pause after the complete 64KB canary
- safety stops override continuation: repeated no-task completion, incomplete output, output collision, or another declared safety failure

## Runtime Catalog Snapshot
- source: `.openusim/project/parameter-catalog.json`
- resolved catalog: `runtime_catalog_snapshot/parameter-catalog.json`
- resolved attributes: `runtime_catalog_snapshot/network_attribute.txt`
- snapshot hash: `43f74021f585756f7e6dac79b310a84b02e6cddfe1a2f19b9f3143be9ee9f882`
- all 100 cases must use this same snapshot and record the same hash
- the snapshot was queried from WSL using `./ns3 run --no-build` metadata flags only

## Artifact Contract
- shared package files: `experiment-plan.md`, `matrix.yaml`, `command-manifest.yaml`, `run-ledger.md`
- shared snapshot: `runtime_catalog_snapshot/`
- planned topology facts: `topology_statistics/`
- planned TEN roots: `ten_predictions/1ns/`, `ten_predictions/10ns/`, `ten_predictions/100ns/`
- planned simulation root: `simulation/`
- planned analysis root: `analysis/`
- planned wallclock root: `wallclock/`
- per-case planned inputs: `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`
- no `transport_channel.csv` because the transport channel mode is `on-demand`
- no `execution-selection.yaml` exists until the user chooses the stage 4 execution partition

## Pre-Run Theory
- `pre_run_theory=pending-user-decision`
- if enabled later, theory preparation/calculation is separate from and does not authorize UB simulation

## Current Status
- planning package generation: complete
- UB simulation: not executed
- TEN prediction: not executed
- next handoff: stage 4 requires explicit user approval


## Input Generation Status
- case inputs generated and validated: `100/100`
- per-case files: `experiment-spec.md`, `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`, `topology_summary.json`, `input_generation.log`, `input_generation_wallclock.json`
- trace_policy in every case spec: `TaskTrace-only`
- final retained trace: `TaskTrace` only
- final retained summaries: `task_statistics.csv`, `throughput.csv`
- other traces are not final artifacts
- UB simulation executed: `no`
- TEN prediction executed: `no`
- next handoff: stage 4 requires explicit approval
