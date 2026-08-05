# Run Ledger

## Environment

- package_root: scratch/20260804-ten-n24-2m-vd10ns-5x5-accuracy/
- repo_root: D:/Project/ns-3-ub
- branch_at_planning: codex/theory-bound-validation
- dirty_status_at_planning: dirty; pre-existing user changes preserved
- preparation_date: 2026-08-04
- runtime: single thread, single system, non-MPI, no MTP
- rng_run: 10
- dependency_visibility_delay: 10ns
- startup_docs_checked: README.md, QUICK_START.md
- startup_gate: launcher, tool subtree, requirements, critical scripts, build/, and smoke case
  exist; the missing wrapper configuration was restored in WSL with the documented release
  configuration, followed by one successful `-j4 ub-quick-example` build
- simulation_binary: build/scratch/ns3.44-ub-quick-example; release profile; MPI and MTP disabled
- parameter_catalog: .openusim/project/parameter-catalog.json; 116 resolved entries
- old_reference_isolation: scratch/20260803-ten-n24-5x5-accuracy/ remained a read-only structural
  reference; no file or output from it was copied, overwritten, or consumed

## Approval State

- planning package generation: authorized and complete
- prepare-only and CSV generation: authorized on 2026-08-04 and complete, 25/25 ready
- TEN pre calculation after successful preparation: authorized on 2026-08-04 and complete,
  25/25 success
- execution-selection.yaml: user-selected full matrix partition; 25 run IDs, 0 skip IDs
- simulation authorization on 2026-08-04: five declared ar_ring canaries, then the user-approved
  remaining 20 selected rows, all serially
- remaining 20 selected rows: executed in matrix order after the canary checkpoint; 20/20 final
  simulation runs succeeded and no row remains unattempted

## Checkpoint Decisions

- checkpoint_policy: pause_for_user
- simulation canary algorithm: ar_ring
- simulation canary order: fullmesh24, ring24, ndfm4x6, clos24-l4-s6,
  df24-p2-a3-h1-g4
- mandatory simulation action: pause unconditionally after all five canary attempts before any
  remaining simulation row
- execution parallelism: 1; configure, build, TEN refresh, and all simulations were sequential
- current checkpoint state: `completed_after_remaining_twenty`; all five canaries and the
  remaining 20 selected rows have final successful simulation records
- safety stop history: maximum consecutive same-configuration failures during the actual WSL
  runs was 0; the earlier fullmesh canary CRLF input issue was corrected before its retry

## Command Records

Per-case preparation commands and timings are recorded verbatim in
`preparation-generation-summary.json`. Each row ran its case-local `generate_topology.py`, then:

```text
python scratch/ns-3-ub-tools/traffic_maker/build_traffic.py -n 24 -c 24 -b 2MB \
  -a <algorithm> -d 0 --rank-mapping linear -o <case-dir>/_traffic-generator-output
```

The traffic generator's `2MB` input resolved to 2097152 bytes per rank. Individual task payloads
were checked against the complete generated algorithm schedule and were not required to equal
2097152 bytes.

Every preparation-ready row then independently ran this command with its exact case directory:

```text
python .codex/skills/openusim-theory-validate/scripts/ten_validate.py \
  --case-dir <case-dir> --mode pre --segment-size 4KiB \
  --dependency-visibility-delay 10ns --runtime-mode single
```

The script defaulted to `ub-sp-rr`; no arbitration override was supplied. Exact commands, return
codes, durations, and validation errors are recorded in `ten-execution-summary.json` and the
case-local `ten-pre.log` files.

The simulation startup and command contract was:

```text
python3.12 ./ns3 configure --enable-modules=unified-bus --disable-examples --disable-tests \
  --disable-mpi --disable-mtp --disable-werror -d release -G Ninja
python3.12 ./ns3 build -j 4 ub-quick-example
python3.12 ./ns3 run --no-build \
  'scratch/ub-quick-example --case-path=<case-dir> --RngRun=10 \
  --dependency-visibility-delay=10ns'
```

All five concrete commands passed `--no-build --dry-run` before execution. Exact per-attempt
commands, return codes, timing files, full logs, and SHA-256 artifact inventories are stored in
`canary-execution-summary.json`.

## Preparation Status

Artifact inventory for every ready row: `generate_topology.py`, `node.csv`, `topology.csv`,
`routing_table.csv`, `traffic.csv`, `network_attribute.txt`, `transport_channel.csv`, preparation
logs, and `preparation-validation.json`. All rows have 276 deterministic transport-channel entries,
exactly one matching entry per used directed `(source,destination,priority=7)` tuple, and strict
route resolution passed. Failure category is `none`; retryable is `not-needed`.

| order | case_id | status | topo_rc/s | traffic_rc/s | tasks | TP rows | strict route | failure |
|---:|---|---|---|---:|---:|---|---|
| 1 | fullmesh24-ar-fullmesh | ready | 0/3.296 | 0/0.089 | 1104 | 276 | passed | none |
| 2 | fullmesh24-ar-ring | ready | 0/0.410 | 0/0.086 | 1104 | 276 | passed | none |
| 3 | fullmesh24-ar-nhr | ready | 0/0.412 | 0/0.080 | 240 | 276 | passed | none |
| 4 | fullmesh24-ar-nhr-oneshot | ready | 0/0.412 | 0/0.081 | 46 | 276 | passed | none |
| 5 | fullmesh24-ar-rhd | ready | 0/0.411 | 0/0.084 | 144 | 276 | passed | none |
| 6 | ring24-ar-fullmesh | ready | 0/0.429 | 0/0.086 | 1104 | 276 | passed | none |
| 7 | ring24-ar-ring | ready | 0/0.416 | 0/0.097 | 1104 | 276 | passed | none |
| 8 | ring24-ar-nhr | ready | 0/0.400 | 0/0.084 | 240 | 276 | passed | none |
| 9 | ring24-ar-nhr-oneshot | ready | 0/0.438 | 0/0.089 | 46 | 276 | passed | none |
| 10 | ring24-ar-rhd | ready | 0/0.414 | 0/0.084 | 144 | 276 | passed | none |
| 11 | ndfm4x6-ar-fullmesh | ready | 0/0.446 | 0/0.082 | 1104 | 276 | passed | none |
| 12 | ndfm4x6-ar-ring | ready | 0/0.447 | 0/0.090 | 1104 | 276 | passed | none |
| 13 | ndfm4x6-ar-nhr | ready | 0/0.462 | 0/0.084 | 240 | 276 | passed | none |
| 14 | ndfm4x6-ar-nhr-oneshot | ready | 0/0.449 | 0/0.088 | 46 | 276 | passed | none |
| 15 | ndfm4x6-ar-rhd | ready | 0/0.451 | 0/0.091 | 144 | 276 | passed | none |
| 16 | clos24-l4-s6-ar-fullmesh | ready | 0/0.483 | 0/0.088 | 1104 | 276 | passed | none |
| 17 | clos24-l4-s6-ar-ring | ready | 0/0.444 | 0/0.084 | 1104 | 276 | passed | none |
| 18 | clos24-l4-s6-ar-nhr | ready | 0/0.441 | 0/0.085 | 240 | 276 | passed | none |
| 19 | clos24-l4-s6-ar-nhr-oneshot | ready | 0/0.452 | 0/0.083 | 46 | 276 | passed | none |
| 20 | clos24-l4-s6-ar-rhd | ready | 0/0.442 | 0/0.084 | 144 | 276 | passed | none |
| 21 | df24-p2-a3-h1-g4-ar-fullmesh | ready | 0/0.425 | 0/0.089 | 1104 | 276 | passed | none |
| 22 | df24-p2-a3-h1-g4-ar-ring | ready | 0/0.435 | 0/0.089 | 1104 | 276 | passed | none |
| 23 | df24-p2-a3-h1-g4-ar-nhr | ready | 0/0.422 | 0/0.093 | 240 | 276 | passed | none |
| 24 | df24-p2-a3-h1-g4-ar-nhr-oneshot | ready | 0/0.435 | 0/0.090 | 46 | 276 | passed | none |
| 25 | df24-p2-a3-h1-g4-ar-rhd | ready | 0/0.427 | 0/0.079 | 144 | 276 | passed | none |

The five NDFM rows all record `ambiguous_endpoint_route=false`.

Before simulation, all 25 `network_attribute.txt` files were normalized from CRLF to LF because
the Linux RawTextConfig parser rejected the CRLF terminator. This changed no parameter text.
Preparation hash records were refreshed from
`40017558a2607d0f09d3e1a5de88c83f3c86293936ffd4c89e22bd749a4e9f19` to
`0951f1258b4c0829a02d4617d2af3a7dc8f20e5dd4437562f94b7d99e09e8109`.

## TEN Status

Artifact inventory for every successful row: `output/ten_theory_summary.json`,
`output/ten_task_stats.csv`, `output/ten_link_stats.csv`, and `ten-pre.log`. Every summary passed
`segment_size_bytes=4096`, `visibility_delay_ns=10`, and `arbitration_policy=ub-sp-rr`. Failure
category is `none`; retryable is `not-needed`.

After LF normalization, TEN was refreshed sequentially for every matrix row so input hashes
continued to match the prepared cases. Refresh result: 25/25 success, 0 failure; modeled completion
times and required TEN fields were unchanged. Exact refresh durations are in
`ten-execution-summary.json`.

| order | case_id | status | rc | elapsed_s | tasks | TEN modeled ns | artifacts | failure |
|---:|---|---:|---:|---:|---:|---:|---|---|
| 1 | fullmesh24-ar-fullmesh | success | 0 | 0.679 | 1104 | 3554 | 3/3 | none |
| 2 | fullmesh24-ar-ring | success | 0 | 0.569 | 1104 | 82008 | 3/3 | none |
| 3 | fullmesh24-ar-nhr | success | 0 | 0.537 | 240 | 80826 | 3/3 | none |
| 4 | fullmesh24-ar-nhr-oneshot | success | 0 | 0.509 | 46 | 420150 | 3/3 | none |
| 5 | fullmesh24-ar-rhd | success | 0 | 0.526 | 144 | 162998 | 3/3 | none |
| 6 | ring24-ar-fullmesh | success | 0 | 2.480 | 1104 | 273582 | 3/3 | none |
| 7 | ring24-ar-ring | success | 0 | 0.559 | 1104 | 82008 | 3/3 | none |
| 8 | ring24-ar-nhr | success | 0 | 0.909 | 240 | 182796 | 3/3 | none |
| 9 | ring24-ar-nhr-oneshot | success | 0 | 0.894 | 46 | 423894 | 3/3 | none |
| 10 | ring24-ar-rhd | success | 0 | 1.849 | 144 | 531438 | 3/3 | none |
| 11 | ndfm4x6-ar-fullmesh | success | 0 | 0.835 | 1104 | 24652 | 3/3 | none |
| 12 | ndfm4x6-ar-ring | success | 0 | 0.612 | 1104 | 163043 | 3/3 | none |
| 13 | ndfm4x6-ar-nhr | success | 0 | 0.621 | 240 | 161378 | 3/3 | none |
| 14 | ndfm4x6-ar-nhr-oneshot | success | 0 | 0.575 | 46 | 420982 | 3/3 | none |
| 15 | ndfm4x6-ar-rhd | success | 0 | 0.651 | 144 | 205630 | 3/3 | none |
| 16 | clos24-l4-s6-ar-fullmesh | success | 0 | 1.485 | 1104 | 82280 | 3/3 | none |
| 17 | clos24-l4-s6-ar-ring | success | 0 | 1.040 | 1104 | 96452 | 3/3 | none |
| 18 | clos24-l4-s6-ar-nhr | success | 0 | 1.099 | 240 | 111762 | 3/3 | none |
| 19 | clos24-l4-s6-ar-nhr-oneshot | success | 0 | 0.975 | 46 | 422854 | 3/3 | none |
| 20 | clos24-l4-s6-ar-rhd | success | 0 | 1.185 | 144 | 270662 | 3/3 | none |
| 21 | df24-p2-a3-h1-g4-ar-fullmesh | success | 0 | 1.648 | 1104 | 128594 | 3/3 | none |
| 22 | df24-p2-a3-h1-g4-ar-ring | success | 0 | 1.184 | 1104 | 173187 | 3/3 | none |
| 23 | df24-p2-a3-h1-g4-ar-nhr | success | 0 | 1.254 | 240 | 241192 | 3/3 | none |
| 24 | df24-p2-a3-h1-g4-ar-nhr-oneshot | success | 0 | 1.032 | 46 | 423062 | 3/3 | none |
| 25 | df24-p2-a3-h1-g4-ar-rhd | success | 0 | 1.202 | 144 | 281320 | 3/3 | none |

## Simulation Status

Every successful canary has a complete 1104-row `output/task_statistics.csv`,
`output/throughput.csv`, and case-local `runlog/`. Full console logs and GNU time records are
case-local `simulation-attempt-*-full.log` and `simulation-attempt-*-timing.txt`. The
`canary-execution-summary.json` inventory covers 885 files and 238439591 bytes with SHA-256
digests.

| order | case_id | canary | status | attempts | return_code | elapsed_s | task stats | simulation artifacts | failure / retryability |
|---:|---|---:|---|---:|---|---|---|---|---|
| 1 | fullmesh24-ar-fullmesh | - | success | 2 | 0 | 34.813 | 1104/1104 | task_statistics, throughput, runlog, simulation-attempt-2 logs/timing; 1172 files | none / not-needed |
| 2 | fullmesh24-ar-ring | 1 | success | 2 | 250 -> 0 | 0.44 -> 4.77 | 1104/1104 | task_statistics, throughput, runlog 144 files, attempts 1-2 logs/timing | CRLF config resolved / not-needed |
| 3 | fullmesh24-ar-nhr | - | success | 1 | 0 | 17.375 | 240/240 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 451 files | none / not-needed |
| 4 | fullmesh24-ar-nhr-oneshot | - | success | 1 | 0 | 8.094 | 46/46 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 159 files | none / not-needed |
| 5 | fullmesh24-ar-rhd | - | success | 1 | 0 | 5.078 | 144/144 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 227 files | none / not-needed |
| 6 | ring24-ar-fullmesh | - | success | 1 | 0 | 17.297 | 1104/1104 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 163 files | none / not-needed |
| 7 | ring24-ar-ring | 2 | success | 1 | 0 | 5.08 | 1104/1104 | task_statistics, throughput, runlog 144 files, full log/timing | none / not-needed |
| 8 | ring24-ar-nhr | - | success | 1 | 0 | 10.031 | 240/240 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 163 files | none / not-needed |
| 9 | ring24-ar-nhr-oneshot | - | success | 1 | 0 | 7.187 | 46/46 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 159 files | none / not-needed |
| 10 | ring24-ar-rhd | - | success | 1 | 0 | 11.078 | 144/144 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 163 files | none / not-needed |
| 11 | ndfm4x6-ar-fullmesh | - | success | 1 | 0 | 11.438 | 1104/1104 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 451 files | none / not-needed |
| 12 | ndfm4x6-ar-ring | 3 | success | 1 | 0 | 5.82 | 1104/1104 | task_statistics, throughput, runlog 156 files, full log/timing | none / not-needed |
| 13 | ndfm4x6-ar-nhr | - | success | 1 | 0 | 8.531 | 240/240 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 383 files | none / not-needed |
| 14 | ndfm4x6-ar-nhr-oneshot | - | success | 1 | 0 | 6.438 | 46/46 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 171 files | none / not-needed |
| 15 | ndfm4x6-ar-rhd | - | success | 1 | 0 | 5.641 | 144/144 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 255 files | none / not-needed |
| 16 | clos24-l4-s6-ar-fullmesh | - | success | 1 | 0 | 15.609 | 1104/1104 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 269 files | none / not-needed |
| 17 | clos24-l4-s6-ar-ring | 4 | success | 1 | 0 | 10.40 | 1104/1104 | task_statistics, throughput, runlog 192 files, full log/timing | none / not-needed |
| 18 | clos24-l4-s6-ar-nhr | - | success | 1 | 0 | 9.547 | 240/240 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 269 files | none / not-needed |
| 19 | clos24-l4-s6-ar-nhr-oneshot | - | success | 1 | 0 | 10.250 | 46/46 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 241 files | none / not-needed |
| 20 | clos24-l4-s6-ar-rhd | - | success | 1 | 0 | 9.844 | 144/144 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 269 files | none / not-needed |
| 21 | df24-p2-a3-h1-g4-ar-fullmesh | - | success | 1 | 0 | 12.422 | 1104/1104 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 247 files | none / not-needed |
| 22 | df24-p2-a3-h1-g4-ar-ring | 5 | success | 1 | 0 | 12.32 | 1104/1104 | task_statistics, throughput, runlog 212 files, full log/timing | none / not-needed |
| 23 | df24-p2-a3-h1-g4-ar-nhr | - | success | 1 | 0 | 13.734 | 240/240 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 247 files | none / not-needed |
| 24 | df24-p2-a3-h1-g4-ar-nhr-oneshot | - | success | 1 | 0 | 8.469 | 46/46 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 223 files | none / not-needed |
| 25 | df24-p2-a3-h1-g4-ar-rhd | - | success | 1 | 0 | 13.000 | 144/144 | task_statistics, throughput, runlog, simulation-attempt-1 logs/timing; 247 files | none / not-needed |

The canary manual gate was satisfied by the user's later approval. The 20 remaining rows then ran
sequentially from the manifest in canonical order. No accuracy or final attribution analysis is
recorded here; those remain for the analysis stage.

## Remainder Execution Detail

- authorization: user approved execution of the 20 selected rows not already completed as canaries
- command source: `command-manifest.yaml` `simulate` template, rendered only with each matrix case directory
- execution wrapper: `wsl.exe -e bash -lc`, with repository-root `cd`; the manifest command itself was unchanged
- preflight launcher probe: the Windows-side `python3.12` lookup returned 254 before invoking the
  simulator; this was not counted as a simulation attempt, and the unchanged command was then run
  through WSL
- explicit runtime switches in every rendered command: `--no-build`, `--RngRun=10`, `--dependency-visibility-delay=10ns`
- case generation: not run; TEN recalculation: not run; canary artifacts: SHA-256 verified unchanged (885/885)
- result: 20/20 final return code 0; every `output/task_statistics.csv` had expected and complete timing counts
- durable per-case records: `remainder-execution-summary.json`; case-local full logs and timing files listed per row above
