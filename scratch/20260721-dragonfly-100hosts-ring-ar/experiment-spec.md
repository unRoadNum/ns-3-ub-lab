# Experiment Spec

## Planning Mode

- `single-case`
- Package root: `scratch/20260721-dragonfly-100hosts-ring-ar/`
- Case input preparation and pre-run theory validation completed under `execution_mode: prepare-only`.
- Simulation execution was subsequently authorized and completed with `--mtp-threads=8`.

## Goal

- Evaluate the topology-aware theoretical performance bound and simulated performance of Ring AllReduce on a 100-host canonical classic Dragonfly.
- Compare theoretical and simulated completion time and effective bandwidth using identical payload definitions.
- Use bottleneck-link throughput only as supporting proxy evidence, not as a complete causal diagnosis.

## Topology

- Family: `dragonfly`
- Template: `canonical-pairwise`
- `hosts_per_router` (`p`): `5`
- `routers_per_group` (`a`): `4`
- `global_links_per_router` (`h`): `1`
- `group_num` (`g`): `5`
- Derived `host_num`: `100`
- Derived router count: `20`
- Constraint check: `g == a * h + 1`, so `5 == 4 * 1 + 1`.
- Host-count check: `host_num == p * a * g`, so `100 == 5 * 4 * 5`.

## Topology Realization

- Realization mode: `supported-family`
- Attach each consecutive block of 5 hosts to one router.
- Fully connect the 4 routers inside each group.
- Create exactly one global link between every pair of groups and distribute the 4 peer-group links evenly across the 4 routers in each group.
- Derived undirected links: 100 host-router links, 30 intra-group links, and 10 global links.
- Preparation created a new case-local `generate_topology.py` from the repo-local Dragonfly pattern without copying or modifying an example topology script.
- Generated case inputs are stored directly under the package root.

## Workload

- Workload family: `ar_ring`
- Generator: `scratch/ns-3-ub-tools/traffic_maker/build_traffic.py`
- `host_num`: `100`
- `comm_domain_size`: `100`
- Rank count: `100`
- Communication domains: one domain covering all hosts.
- `data_size`: `32MB` per rank.
- `rank_mapping`: `linear`
- `phase_delay`: `0ns`
- Constraint check: `host_num % comm_domain_size == 0`, so `100 % 100 == 0`.
- The generated `traffic.csv` is authoritative for exact byte counts, task priority, operation type, phase IDs, and phase dependencies.

## Routing Intent

- `routing_algorithm`: `HASH`
- The value `HASH` is verified against the current `UbRoutingProcess::RoutingAlgorithm` enum source.
- `use_shortest_paths`: `true`
- `path_source`: `auto-path-finder`
- Route realization: deterministic Dragonfly MIN routing from the `canonical-pairwise` topology pattern.
- Each non-local transfer must resolve to one complete, loop-free eligible path.
- Intra-group traffic uses no global link; inter-group traffic uses exactly one global link.
- Generate a compressed `routing_table.csv` and use fixed-path direct resource accounting for theory validation.
- Valiant, UGAL, Dragonfly+, adaptive routing, and non-minimal paths are out of scope.

## Network Overrides

- Host-router link bandwidth: `400Gbps`
- Host-router link delay: `10ns`
- Intra-group router link bandwidth: `400Gbps`
- Intra-group router link delay: `10ns`
- Global router link bandwidth: `400Gbps`
- Global router link delay: `10ns`
- Node `forwardDelay`: `1ns` for hosts and routers.
- All other Unified Bus attributes remain at the current runtime defaults.
- Preparation resolved those defaults from the runtime parameter catalog and wrote a full `network_attribute.txt` snapshot rather than inheriting a partial sample configuration.

## Transport Channel Mode

- `transport_channel_mode`: `on-demand`
- `transport_channel.csv` is not expected.

## Observability

- Preset: `balanced`
- Required post-processing evidence: task start/completion statistics, first-packet and last-ACK timing, and per-port-direction run-average throughput.
- Expected summary outputs include `task_statistics.csv` and `throughput.csv`.
- Detailed per-packet/per-hop traces are not planned.
- Observability affects logging and post-processing cost; it is not a modeled throughput change.

## Theory Validation Plan

- Formal model: case-driven topology-aware phase lower bound using `traffic.csv`, `topology.csv`, `routing_table.csv`, `network_attribute.txt`, and `node.csv` when available.
- Route mode: fixed unique paths with direct resource accounting; SciPy is not expected to be required.
- Primary completion metric: theoretical completion-time lower bound versus simulated AllReduce completion time.
- Completion-time attainment: `T_theory / T_sim`.
- Primary bandwidth metric: per-rank effective bandwidth using the same 32MB payload definition for theory and simulation.
- Bandwidth attainment: `BW_sim / BW_theory`.
- Auxiliary metrics: aggregate payload bandwidth, wire bandwidth, bottleneck phase/resource, and matching bottleneck-port run-average utilization.
- Report the registered Ring formula only as an algorithm-level sanity reference; the case-driven phase result is the formal bound.
- Theory assumptions include full-duplex directed link resources and omit protocol headers, control frames, queueing, flow-control stalls, congestion-control convergence, retransmissions, and reduce-compute cost.
- AllReduce schedule consistency is not independently validated; the generated phase DAG is consumed as the schedule source.

## Expected Artifacts

- Planning artifact: `experiment-spec.md`.
- Prepared case inputs: `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, and `network_attribute.txt`.
- Pre-run theory artifacts: `output/theory_summary.json` and `output/theory_report.md`.
- Simulation evidence: `output/simulation-console.log`, `runlog/`, `output/task_statistics.csv`, and `output/throughput.csv`.
- Preserved failed-attempt evidence: `output/simulation-attempt-1.log`.
- Post-run comparison artifacts: `output/validation_summary.json`, `output/validation_summary.csv`, and `output/validation_report.md`.
- Experiment-group artifacts such as `experiment-plan.md`, `matrix.yaml`, `command-manifest.yaml`, `execution-selection.yaml`, and `run-ledger.md` are not applicable.

## Startup Readiness

- `README.md` and `QUICK_START.md` were checked read-only on 2026-07-21.
- The ns-3 launcher, tools submodule, requirements file, critical topology/traffic/trace scripts, `build/`, and the default smoke case exist.
- The tools submodule is initialized at commit `2afc7202f88c132b63c38e8c7dcfc08505b13bb2`.
- The Windows PowerShell environment does not expose `python3.12`; execution used WSL, where `python3.12`, Ninja, CMake, pandas, NumPy, and NetworkX are available.
- MTP configure command: `python3.12 ./ns3 configure --enable-modules=unified-bus --enable-mtp --disable-examples --disable-tests --disable-mpi --disable-werror -d release -G Ninja`.
- Configure result: success; the summary reported `Multithreaded Simulation: ON`, Release profile, Ninja, MPI disabled, and the repository wrapper selected `build-wsl/` as its CMake directory.
- Target build command: `python3.12 ./ns3 build -j 8 ub-quick-example`.
- Target build result: success; `build/scratch/ns3.44-ub-quick-example` was linked with MTP support.
- `cmake-cache/` remains absent; the successful repository configure invocation generated `build-wsl/` instead.
- The cached runtime parameter catalog contains 116 entries, is newer than `build/`, and was reused without an ns-3 metadata query.
- Case execution readiness was established from the successful WSL configure and target-build results.

## Execution Record

- Case path: `scratch/20260721-dragonfly-100hosts-ring-ar/`
- Planning artifact generation: authorized and completed.
- Preparation mode: `prepare-only`, completed before theory validation.
- Execution mode: `execute`, authorized after pre-run theory review.
- Case input preparation: authorized and completed successfully.
- Topology preparation: 100 hosts, 20 routers, 140 physical links, and 586 compressed route rows.
- Workload preparation: 19,800 `URMA_WRITE` tasks across 198 sequential phases, priority 7, and `0ns` task delay.
- Parameter preparation: full 116-entry runtime-catalog snapshot with `HASH`, shortest-path-only routing, and balanced observability overrides.
- Light case-file gate: `ok` for `transport_channel_mode: on-demand`.
- Pre-run theory calculation: completed successfully.
- Theory command: `python .codex/skills/openusim-theory-validate/scripts/theory_validate.py --case-dir scratch/20260721-dragonfly-100hosts-ring-ar --mode pre --algo ar_ring --metric per-rank --route-mode fixed --bytes-per-rank 32MB`.
- Theory completion-time lower bound: `2657935.36ns` (`2.65793536ms`).
- Theory per-rank effective bandwidth upper bound: `100.993975Gbps`.
- Theory aggregate payload bandwidth upper bound: `10099.397451Gbps`.
- Theory wire bandwidth upper bound: `19996.806953Gbps`.
- Theory bottleneck: phase `0`, directed intra-group link `103:5 -> 100:7` (`400Gbps`, `10ns`).
- Theory route solver: fixed-path direct resource accounting; 0 multipath phases; SciPy not used.
- Algorithm-only Ring sanity reference: `1328755.5072ns`; role is `sanity-reference-only`.
- Theory warnings: none.
- Exact simulation command: `python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=scratch/20260721-dragonfly-100hosts-ring-ar --rng-run=10 --mtp-threads=8'`.
- Host capture wrapper: `wsl --cd /mnt/d/Project/ns-3-ub -e bash -o pipefail -c "python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=scratch/20260721-dragonfly-100hosts-ring-ar --rng-run=10 --mtp-threads=8' 2>&1 | tee scratch/20260721-dragonfly-100hosts-ring-ar/output/simulation-console.log"`.
- Attempt 1 return code: `1`; MTP initialized, then `network_attribute.txt` parsing aborted because its CRLF line ending left a trailing carriage return in the first attribute value.
- Attempt 1 evidence: `output/simulation-attempt-1.log`.
- Corrective action: converted only `network_attribute.txt` from CRLF to LF without changing parameter values; verified the remaining runtime input files already used LF.
- Attempt 2 return code: `0`.
- Attempt 2 MTP mode: local MTP with 8 threads; RNG seed explicitly pinned to `10`; no simulation stop time or timing-offset workaround was enabled.
- Attempt 2 wall-clock `config`: `3.742ms`.
- Attempt 2 wall-clock `run`: `92.265611s`.
- Attempt 2 wall-clock `trace`: `671.618372s`.
- Attempt 2 wall-clock `total`: `767.052476s`.
- Attempt 2 console evidence: `output/simulation-console.log`.
- Task output: `output/task_statistics.csv`, 19,800 data rows, 1,851,157 bytes; all tasks reported complete packet timestamp information.
- Port output: `output/throughput.csv`, 496 port-direction data rows, 21,717 bytes.
- Trace inventory: 716 files totaling 4,776,097,537 bytes under `runlog/`.
- Trace categories: 100 `TaskTrace` files, 120 `PacketTrace` files, 248 `PortTrace` files, and 248 `QueueTrace` files.
- Post-run theory command: `python .codex/skills/openusim-theory-validate/scripts/theory_validate.py --case-dir scratch/20260721-dragonfly-100hosts-ring-ar --mode post --algo ar_ring --metric per-rank --route-mode fixed --bytes-per-rank 32MB`.
- Post-run theory return code: `0`.
- Post-run theory artifacts: `output/validation_summary.json`, `output/validation_summary.csv`, and `output/validation_report.md`.
- Simulated completion time: `2765901.44ns` (`2.76590144ms`).
- Completion-time attainment: `0.9609653191` (`96.10%`).
- Simulated per-rank effective bandwidth: `97.05170695Gbps`.
- Per-rank bandwidth attainment: `0.9609653191` (`96.10%`).
- Post-run anomaly flags: none.
- Automatic diagnosis: executed with status `no-material-gap` and gap class `near-bound`.
- Automatic diagnosis task coverage: 19,800 expected and 19,800 completed tasks.
- Largest comparable phase gap: phase `90`, `13424.64ns` theory versus `13960.94ns` simulation, slowdown `1.03994893`.
- Matching theoretical bottleneck source-port evidence: node `103`, port `5`, `Tx`, `392.1Gbps` run-average throughput, or `98.025%` of the configured `400Gbps` capacity.
- Automatic diagnosis missing evidence: congestion-control and flow-control traces were disabled by the balanced observability configuration.
- Produced preparation artifacts: `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, and `network_attribute.txt`.

## Validation Notes

- The selected Dragonfly dimensions satisfy the canonical maximal pairwise constraint.
- Linear rank mapping follows consecutive host IDs, creating a locality-friendly Ring whose global-link use is concentrated at group boundaries; this is not a worst-case cross-group mapping.
- The repo-native workload generator resolved `32MB` to `33554432` bytes per rank.
- Every generated non-local route must be complete; missing route rows, loops, missing ports, or incomplete candidates are fatal theory-input errors.
- Runtime parameter keys and defaults were resolved from the cached 116-entry runtime catalog without invoking ns-3.
- The runtime parser requires LF line endings for `network_attribute.txt`; the prepared CRLF file was normalized after the first explicit run failure.

## Analysis Notes

- Preserve identical payload definitions between theory and simulation.
- Formal case-driven lower bound: `2.65793536ms`; per-rank effective bandwidth upper bound: `100.993975Gbps`.
- Algorithm-only ideal Ring reference: `1.3287555072ms`; it excludes topology and route contention and is not the formal case bound.
- Formal bottleneck resource: phase `0`, intra-group directed link `103:5 -> 100:7`.
- Post-run comparison: `2.76590144ms` simulated versus `2.65793536ms` theoretical, with `96.10%` completion-time attainment.
- Post-run per-rank bandwidth: `97.05170695Gbps` simulated versus `100.99397451Gbps` theoretical, with `96.10%` attainment.
- Script-derived diagnosis is `no-material-gap`; the simulation is within 10% of the theoretical lower bound.
- The matching bottleneck source-port `Tx` utilization is `98.025%` as run-average proxy evidence; it does not prove phase-local saturation or a complete root cause.
- Flow-control and congestion-control trace evidence is unavailable because those balanced-preset switches were disabled.
- Treat simulation faster than the theoretical lower bound as anomalous and first check units, payload inference, route parsing, phase dependencies, and makespan extraction.
- Treat matching bottleneck-port throughput as proxy evidence only; do not infer queueing, flow-control, or congestion-control root causes without deeper trace evidence.
