# MegaMoE workload model

## Problem Statement

当前 traffic generator 仍把 MegaMoE 简化成固定节点模板和固定阶段流量，无法在任意 rank 数量下根据
token-to-expert routing 生成真实的 variable-size Dispatch/Combine，也无法表达 token block、expert
wave 与 UBPU 计算资源之间的依赖。运行时的 `COMPUTE` 任务目前只是延迟后完成，同一 UBPU 上的多个计算
会错误地并行，导致通信/计算重叠和计算排队结果失真。

## Solution

提供一个 simulator-local 的 DeepSeek V4 MegaMoE workload model。生成器接受任意 ranks、expert 数量、
tokens、top-k、token block size、routing distribution 和硬件 profile，输出可由现有 case loader 读取的
traffic CSV。任务图使用 routing-derived All-to-All-V Dispatch 和 Combine，并以 token block 为 L1/L2
计算粒度、以 expert wave 为计算调度边界。通信可以在计算进行时继续；每个 UBPU 的计算资源按显式容量
串行执行并记录排队与实际运行时间。

## User Stories

1. As a simulator user, I want to choose any rank count, so that the workload is not tied to a copied topology template.
2. As a simulator user, I want to choose the number of experts, so that model scale and expert placement are explicit inputs.
3. As a simulator user, I want configurable top-k and token counts, so that dispatch volume follows the workload rather than a fixed constant.
4. As a simulator user, I want reproducible `uniform-random`, `power-law`, or `lognormal` routing, so that I can compare routing skew without an unsupported balanced mode.
5. As a simulator user, I want each token to select distinct experts, so that generated routing respects top-k semantics.
6. As a simulator user, I want experts assigned evenly across ranks, so that arbitrary rank counts have a deterministic placement.
7. As a simulator user, I want dispatch bytes to be derived from routing counts, so that every source/destination transfer is variable-size and byte-conserving.
8. As a simulator user, I want token blocks to become runnable when their own dispatch data arrives, so that L1 does not wait for the global dispatch barrier.
9. As a simulator user, I want L1 activation and L2 to preserve their data dependencies, so that the model cannot execute an expert output before its input exists.
10. As a simulator user, I want expert waves to overlap later dispatch with current computation and completed-result combine, so that the model captures fine-grained EP overlap.
11. As a simulator user, I want one UBPU's compute capacity to be bounded, so that ready compute tasks queue instead of consuming unlimited peak throughput simultaneously.
12. As a simulator user, I want communication to remain independent of compute queueing, so that network transfers can overlap a busy compute resource.
13. As a simulator user, I want compute durations based on hardware peak TFLOPS and HBM bandwidth, so that 950DT/950PR profiles provide the estimate inputs.
14. As a simulator user, I want trace state to distinguish queued, running, and completed compute, so that utilization and waiting time are measurable.
15. As a simulator user, I want a generated case to run through `ub-quick-example`, so that the workload is verifiable end to end.

## Implementation Decisions

- The generator is a standalone MegaMoE workload builder under the existing scratch workload directory; it does not copy a fixed five-stage or 16-node case.
- Rank IDs are the active node set. Experts are assigned contiguously and as evenly as possible across ranks.
- Routing is generated per source rank and token with deterministic seed control. Supported distributions are `uniform-random`, `power-law`, and `lognormal`; `balanced` and external traces are out of scope for v1.
- Top-k expert IDs for one token are unique. The generator emits one Dispatch task per non-local source/destination token block, with bytes proportional to token count and hidden size; local transfers are represented consistently without fabricating network traffic.
- L1 uses `4 * hidden_size * intermediate_size` FLOPs per token-expert pair for the SwiGLU gate/up projections; L2 uses `2 * hidden_size * intermediate_size` for the down projection. Together they are the `6 * hidden_size * intermediate_size` pair-level accounting used by this simulator-local proxy. ACT is fused into the L1 epilogue in this fast path.
- L2 returns results to the source rank through `URMA_WRITE`; source-side top-k reduction is a local COMPUTE task. HBM accounting is activation-only in v1: expert weights, weight residency, and cache reuse are deliberately excluded.
- The DAG has explicit block readiness and wave sequencing: Dispatch(block, wave) -> L1(block, wave) -> L2(block, wave) -> Combine(block, wave). For one owner-local block, the next wave's L1 waits for the previous wave's L2; independent blocks may become ready independently, and the one-slot UBPU FIFO determines their actual execution order. Later-wave dispatch is allowed to run before the current wave finishes.
- A wave is a group of local experts selected to provide enough routed work to occupy the configured compute resource. It is a scheduling boundary, not a network collective and not a model layer.
- Each UBPU has one FIFO compute slot in v1. A COMPUTE task enters READY when dependencies are satisfied, QUEUED while the slot is busy, RUNNING after acquisition, and COMPLETE on release. Tasks on different UBPUs may overlap; communication may overlap all compute states.
- A local-only `LOCAL_READY` phase marker has zero execution cost and does not consume the compute slot; its dependent phases still observe the runtime's normal phase visibility delay.
- Compute time uses a roofline estimate in nanoseconds: `ceil(max(FLOPs / (BF16_TFLOPS * utilization * 1000), HBM_bytes / (HBM_TB_per_s * hbm_utilization * 1000)))`, with the profile fields loaded from `950DT.json` or `950PR.json`; optional utilization coefficients scale the peak terms. The generator records the resolved profile and provenance in `generator.json`.
- CSV output remains compatible with the existing task schema. Any new phase/opType or compute metadata must update the corresponding OpenUSim reference documentation in the same change.

## Testing Decisions

- Test the highest stable seam: generator output plus case-loader/runner behavior, not private helper functions.
- Validate routing conservation: every token has `top-k` distinct experts, expert counts equal emitted block counts, and Dispatch/Combine byte totals match.
- Validate arbitrary ranks and expert counts, including non-divisible expert placement and experts with zero routed tokens.
- Validate phase behavior: a block can unlock L1 independently; L1/ACT/L2/Combine dependencies are preserved; later-wave communication can overlap current-wave compute.
- Validate compute resources: same-UBPU compute tasks never overlap, different UBPU tasks can overlap, communication is unaffected by compute queueing, and queued/running timestamps are distinct.
- Validate roofline calculation against both hardware profiles and both compute-bound and HBM-bound cases.
- Run one small generated case through the existing `ub-quick-example` loader and simulation path.
- Follow existing workload-generator and Unified Bus test patterns; add focused regression coverage before broad build/test.

## Out of Scope

- Exact reproduction of Ascend MegaMoE, DeepGEMM CUDA scheduling, SM-level occupancy, warp scheduling, or vendor-specific kernel barriers.
- A ring-based dispatch model, fixed 16-node templates, or topology-specific route maps embedded in the generator.
- Balanced routing, external routing trace ingestion, token dropping/capacity factor, expert replication, and multi-slot compute resources in v1.
- Modeling ACT as an independent network task or claiming it consumes a separate hardware engine.
- Full Transformer layer sequencing beyond the generated MegaMoE workload.

## Further Notes

DeepSeek V4 paper section 3.1 states that wave splitting enables current-wave computation, next-wave token transfer,
and completed-result sending to proceed concurrently, with reported theoretical speedup of 1.92x for the illustrated
configuration and measured 1.50-1.73x general speedup and up to 1.96x for latency-sensitive rollouts. These figures
are source evidence for the scheduling motivation, not acceptance targets for the simulator.

The official DeepGEMM implementation additionally chooses the smallest wave whose estimated L1 block count can keep
all SMs busy and uses wave-level L1-to-L2 progression. The simulator adopts the dependency meaning and resource
constraint, but intentionally does not claim kernel-level equivalence.
