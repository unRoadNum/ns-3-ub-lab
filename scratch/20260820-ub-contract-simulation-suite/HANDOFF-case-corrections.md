# Handoff: load-balancing case corrections

## Objective

Correct and rerun exactly these three contract cases, then update their evidence and report entries:

- `transport-packet-rr`
- `transport-packet-ar`
- `transport-packet-ecmp`

Repository root:

```text
/Users/ytxing/workspace/ns-3-ub-contract-simulation-suite-clean
```

Package root:

```text
scratch/20260820-ub-contract-simulation-suite
```

The worktree is dirty and contains user-owned generated artifacts. Preserve unrelated changes. Do
not modify simulator core code for this handoff.

## Owned files

The session may modify:

- `scratch/20260820-ub-contract-simulation-suite/generate_cases.py`
- the three case directories named above
- the three matching result directories
- the three matching rows in `run-ledger.md`
- the three matching sections and summary rows in `analysis-report.md`
- the three matching expected-result/spec entries if their declared evidence must be corrected

Keep all other cases and results unchanged.

## Step 1: make RR a single-flow packet-spray case

Current problem: the spec says one NPU 0 -> NPU 4 flow, but `POINT_CASES` generates four flows.
That only shows workload-level path use.

Change `transport-packet-rr` to exactly one traffic row:

```python
"transport-packet-rr": [(0, 4, 16 << 20, "URMA_WRITE", 7)],
```

Keep:

```text
UbApp::RoutingType=PER_PACKET_SHORTEST_PATHS
UbLdstApi::RoutingType=PER_PACKET_SHORTEST_PATHS
UbTransportChannel::RoutingType=PER_PACKET_SHORTEST_PATHS
UbRoutingProcess::MultipathSelector=ROUND_ROBIN
```

Acceptance:

- `traffic.csv` has one NPU 0 -> NPU 4 row.
- The one flow completes.
- Consecutive packets from that flow use spine nodes 20, 21, 22, and 23 in RR cycles.
- The report states that one flow is distributed over all four equal-cost paths.

## Step 2: give Adaptive a persistent load signal

Current problem: all four leaf-to-spine links are 400Gbps, so the case shows multipath completion
but does not make adaptive response to unequal load obvious.

Keep the four concurrent flows from NPU 0..3 to NPU 4. After copying the shared Clos topology into
this case, change only this case's Leaf 16 -> Spine 20 link to 100Gbps:

```csv
16,4,20,0,100Gbps,1ns
16,5,21,0,400Gbps,1ns
16,6,22,0,400Gbps,1ns
16,7,23,0,400Gbps,1ns
```

Implement the rewrite in `generate_case()` after the topology files are copied, guarded by
`case_id == "transport-packet-ar"`. Do not edit the shared topology cache.

Keep:

```text
RoutingType=PER_PACKET_SHORTEST_PATHS
MultipathSelector=ADAPTIVE
```

Acceptance:

- Only `transport-packet-ar/topology.csv` contains the 100Gbps link.
- Queue/port traces show the slow path developing a distinct load signal.
- After load forms, the slow path carries fewer data packets or bytes than the 400Gbps paths.
- All four flows complete.
- Evidence identifies Leaf 16 ports 4..7 and spine nodes 20..23 explicitly.

## Step 3: regenerate stale per-packet ECMP artifacts

Root cause already established: the 12:32 generation manifest omitted the LDST and RTP overrides,
so the executed case kept `UbTransportChannel::RoutingType=PER_FLOW_SHORTEST_PATHS`. The current
generator already contains the required overrides; its generated artifacts are stale.

Verify the current generator still applies all of these:

```text
UbApp::RoutingType=PER_PACKET_SHORTEST_PATHS
UbLdstApi::RoutingType=PER_PACKET_SHORTEST_PATHS
UbTransportChannel::RoutingType=PER_PACKET_SHORTEST_PATHS
UbRoutingProcess::MultipathSelector=HASH64
```

Do not add a second packet ordinal to HASH64. RTP already uses the packet PSN as `m_lbHashSalt` in
per-packet mode.

Acceptance:

- The regenerated manifest contains all four overrides above.
- The regenerated `network_attribute.txt` contains per-packet routing for App, LDST, and RTP.
- The single NPU 0 -> NPU 4 flow completes and uses at least two equal-cost spine paths.
- Replace the stale `MISMATCH` report entry with the result supported by the rerun.

## Execution

Generate and run only the owned cases:

```bash
cd /Users/ytxing/workspace/ns-3-ub-contract-simulation-suite-clean
.venv/bin/python scratch/20260820-ub-contract-simulation-suite/generate_cases.py \
  --case-id transport-packet-rr \
  --case-id transport-packet-ar \
  --case-id transport-packet-ecmp \
  --run
```

Then refresh only their declared evidence if necessary:

```bash
.venv/bin/python scratch/20260820-ub-contract-simulation-suite/generate_cases.py \
  --case-id transport-packet-rr \
  --case-id transport-packet-ar \
  --case-id transport-packet-ecmp \
  --refresh-evidence
```

Important: the current `write_declared_evidence()` skips a target `.txt` when that file already
exists. `--refresh-evidence` alone therefore does not replace stale bundles. After the rerun,
explicitly rebuild or overwrite only the three owned cases' declared evidence files from their new
`parsed/` traces. A narrowly scoped overwrite option is acceptable; a broad results cleanup is not.

Run package verification after the focused checks:

```bash
.venv/bin/python scratch/20260820-ub-contract-simulation-suite/verify_package.py
```

## Completion report

Report the three observed path distributions, task completion counts, exact commands, and modified
files. Distinguish generated evidence from code-derived explanation. Do not change or rerun the
other 22 cases.
