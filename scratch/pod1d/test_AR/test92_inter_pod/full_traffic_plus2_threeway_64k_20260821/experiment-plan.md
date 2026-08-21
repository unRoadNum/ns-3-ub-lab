# test92 full traffic plus two flows: three-way 64K comparison

## Planning Mode

- `experiment-group`, with one topology-fault block and one CBFC-profile interaction block.

## Claim

- Under the original bidirectional 72-pair test92 workload plus `144 -> 0` and `72 -> 144`, compare every flow's FCT across the standard topology, case8 with current CBFC, and case8 with repository-original CBFC.

## Simulator Boundary

- This experiment measures OpenUSim task FCT and task throughput and retains CBFC trace evidence. It does not claim physical-device timing.

## Control And Treatments

- Control: `case01_standard_full_plus2_64k`, standard `1368:1 <-> 2736:0` link at `224Gbps`, current CBFC `(384,160,4,32)`.
- Topology treatment: `case08_fault_full_plus2_64k`, only that link is reduced to `112Gbps`; CBFC remains `(384,160,4,32)`.
- CBFC interaction treatment: `case08_fault_full_plus2_64k_original_cbfc`, the same case8 topology with repository-original CBFC `(6553,1024,4,32)`.
- Fixed controls: identical 146-row traffic, node and routing tables, case8 topology between the two fault cases, 64K/4096/131072 RTP profile, dedicated Transaction ACK channel, on-demand TP, `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, disabled congestion control and retransmission, MTP16, and Task+CBFC-only observability.

## Workload

- For every `i` in `0..71`, create concurrent `i -> i+72` and `i+72 -> i` transfers: 144 flows.
- Add concurrent `144 -> 0` and `72 -> 144`: total 146 flows.
- Every flow is 134217728 bytes (128 MiB), `URMA_WRITE`, priority 7, delay `10ns`, phase 0, with no dependencies.

## Prediction And Falsification

- Prediction 1: case8 current-CBFC raises tail FCT relative to standard, while adaptive routing may reduce the impact for flows whose pressure becomes visible.
- Prediction 2: repository-original CBFC does not improve tail FCT relative to current CBFC because its larger initial-credit budget delays selective pressure feedback; full offered load may nevertheless exhaust it, which is an explicit falsification path.
- Falsification 1: case8 current-CBFC has no higher p99 or maximum FCT than standard.
- Falsification 2: original CBFC has lower p99 and maximum FCT than current CBFC without incomplete tasks or safety errors.

## Evidence Plan

- Measured: per-task start and completion fields in each `output/task_statistics.csv`; FCT is completion minus start.
- Derived: one 146-row table containing the three FCTs per flow, absolute/percent deltas, distribution summaries, and key-flow rows.
- Log-derived: drop, buffer-full, OOO-window, deadlock, abort, assertion, parser-failure, and incomplete-task signatures.
- Retained observability: Task and CBFC traces only; Queue, lifecycle, packet, port, congestion-control, and TP-debug traces remain disabled.

## Checkpoint Policy

- `checkpoint_policy: continue_full_matrix`.
- Run sequentially at MTP16 because the host has 32 logical CPUs and each full-traffic case produces large CBFC traces.
- Safety stop: stop the remaining matrix if a case is incomplete, drops packets, overflows OOO state, or produces malformed task statistics.

## Artifact Contract

- Inputs: three complete CSV cases plus immutable full network-attribute snapshots and an input hash manifest.
- Outputs: per-case console log, task statistics, Task trace, and CBFC traces.
- Analysis: `analysis/all_flow_fct_comparison.csv`, `analysis/fct_distribution_summary.csv`, `analysis/key_flow_fct.csv`, `analysis/comparison.json`, and `analysis/summary.md`.

## Script Contract

- `prepare_cases.py` copies the three validated 64K source cases into this package, generates the 146-row traffic file, validates fixed inputs and exact topology/CBFC deltas, and records hashes.
- It refuses to overwrite generated inputs, `output/`, or `runlog/`; it does not start ns-3 or write outside this package.

## Analysis Notes

- All three cases completed 146/146 tasks with no drop, buffer-full, OOO-window, deadlock, abort, assertion, parser-failure, or incomplete-task signature.
- Standard all-flow FCT: mean `291.247375 us`, p99 `439.053439 us`, maximum `535.414196 us`.
- Current-CBFC case8: mean `340.064079 us` (`+16.761251%`), p99 `527.496948 us`, maximum `645.375887 us`; 130/146 flows are slower than standard. The topology-fault prediction matched.
- Original-CBFC case8: mean `230.167121 us` (`-32.316544%` versus current case8), but p99 `714.936896 us` and maximum `799.291843 us`. Only three flows are slower than current case8: `0 -> 72`, `72 -> 0`, and `144 -> 0`; the other 143 are faster. The pre-registered tail prediction matched even though the mean direction improved.
- Key FCTs `(standard, current case8, original case8)` in microseconds: `0 -> 72` = `(284.184167, 429.790783, 670.427520)`; `72 -> 0` = `(535.414196, 645.375887, 799.291843)`; `144 -> 0` = `(287.421191, 528.362710, 751.353658)`; `72 -> 144` = `(522.616777, 526.438795, 406.803822)`.
- Supported conclusion: the original CBFC group improves the bulk of this full-load distribution but produces the worst hotspot tail. FCT evidence alone does not isolate which of the two changed CBFC fields causes that concentration.
- Complete evidence is in `analysis/all_flow_fct_comparison.csv`, with distributions and key flows in the adjacent analysis files.
