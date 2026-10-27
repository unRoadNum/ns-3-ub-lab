# Trace 查询优化独立验收

> Historical source-branch evidence for `60bc173d4` and `eec15a832`.
> The timings, PASS results and local paths below describe the original branch only.
> Fresh migration validation and before/after measurements on
> `feat/packet-header-encapsulation` are recorded in [trace-query-next-port.md](trace-query-next-port.md).

| 次序 | 版本 | Wall 秒 | User 秒 | System 秒 | CPU 秒 | 峰值 RSS KiB | 判定 |
|---|---|---:|---:|---:|---:|---:|---|
| 01-A | A | 762.96 | 755.06 | 0.33 | 755.39 | 174524 | matched |
| 02-G | G | 777.95 | 769.91 | 0.34 | 770.25 | 174916 | matched |
| 03-T | T | 694.77 | 687.54 | 0.34 | 687.88 | 174920 | matched |
| 04-T | — | — | — | — | — | — | failed by user; inconclusive |
| 05-G | — | — | — | — | — | — | skipped by user; inconclusive |
| 06-A | — | — | — | — | — | — | skipped by user; inconclusive |

| 比较（各一轮） | Wall 差值 | Wall 变化 | CPU 变化 | RSS 差值 | 预测判定 |
|---|---:|---:|---:|---:|---|
| T_vs_G | -83.18 s | -10.692% | -10.694% | +4 KiB | matched |
| T_vs_A | -68.19 s | -8.938% | -8.937% | +396 KiB | matched |

全部纳入比较的完整运行的4032个任务身份、源节点、整数起止时间与原始基线完全一致。
任务时间 SHA256: `c422174ecb290d9b82cf5db754488ab128a5bfd165a9dd752489e087fc626367`。最晚完成49220668200 ps。
此证据为任务级一致性；trace专项测试另验证开关及CSV字节，不代表全链路逐包字节证明。

用户将计划改为每版先一轮；无profiler/预热/重试。单样本仅描述本轮，不能证明稳定百分比；宿主负载、频率、缓存未完全控制。
A参考来源: this block。A累计对比不能归因于单独一项修改。
已核验 316 项清单/输出哈希及原始GNU time数值，未发现进程换页。
执行和输入条件见 experiment-plan.md、command-manifest.yaml、build-logs；所有矩阵行均保留。

## Implementation and validation

Implementation `60bc173d4`: read the existing UbUtils-owned GlobalValue objects directly in
IsTraceEnabled, IsFlowControlTraceEnabled, IsCongestionControlTraceEnabled, IsQueueTraceEnabled
and IsTpDebugEnabledFor (including four debug filters). Values remain live on every call;
no bool cache, defaults, producers, protocol algorithms, timing or trace schema changes.
Runner initialization creates the singleton before loading configuration. A naked first gate
call now initializes it; configured producers already satisfy that initialization precondition.

Characterization passed against the original lookup implementation before the change. It covers
repeated on/off updates, master/category combinations, debug node/TP/time filters, inclusive
window boundaries, two simulator runs in one process and exact enabled-debug CSV bytes.
A review correction only relabeled the assertion about simulation time reset; Destroy does not
clear trace_path. The assertion itself and production behavior were not changed for that correction.

Executed serially with build parallelism at most two:

- `ninja -C cmake-cache -j2 unified-bus-test test-runner`: characterization build PASS.
- `python3.12 ./ns3 build -j2`: full configured build PASS.
- `./build/utils/ns3.44-test-runner --suite=unified-bus-runtime-tools --verbose`: 25 PASS.
- `./build/utils/ns3.44-test-runner --suite=unified-bus-trace-writer --verbose`: 3 PASS.
- `./build/utils/ns3.44-test-runner --suite=unified-bus --verbose`: 291 QUICK PASS.
- `git diff --check`: PASS.

Disassembly confirms all five old gates contain named lookups and all five T gates use direct
GetValue with no named lookup. 386 shared production translation units have equal compilation
arguments after normalizing checkout paths and diagnostics color. A/G/T load the same nine
frozen non-UB DSOs and recorded system libraries; each uses its own frozen executable and UB DSO.
No profiler was used for these timings. No additional sampling was needed to prove lookup removal.

## Standards

Read-only review against `031950a32`: no actionable findings.

## Spec

No production requirement or scope findings. Corrected the test diagnostic described above and
an analysis-only equality classification to inconclusive. Total: Standards 0, Spec 2 corrected;
no unresolved defect. Main agent separately checked current-value semantics and branch order.

## Evidence and sources

Complete local package: `scratch/20261023-trace-query-performance/` (original frozen six-row plan,
user-amendment.json, raw traces, resources, manifest, cancellation and skipped states, comparison).
Local build/test/review evidence: `.scratch/ub-global-perf/`.
Sources: `AGENTS.md`, `doc/agents/implementation-workflow.md`,
`.agents/skills/openusim-references/trace-observability.md`,
`/tmp/ub-global-perf-optimization-handoff-_edxigc9.md`, and active GlobalValue/UbUtils source.

The user reduced all experiments to one run per version and confirmed sequential acceptance:
G -> T, then T -> U. Trace ticket accepted; slot work may now begin.
