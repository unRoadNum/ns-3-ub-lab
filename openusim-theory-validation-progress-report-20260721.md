# OpenUSim 理论界标定进展报告

- 报告日期：2026-07-21
- 仓库：`D:\Project\ns-3-ub`
- 分支：`main`，跟踪 `origin/main`
- 数据口径：当前未提交工作树、现有理论输出、仿真输出和实验记录

## 1. 进展摘要

本阶段已经把理论界从独立计算能力接入 OpenUSim 实验工作流，形成了以下完整链路：

```text
Plan -> case 输入准备 -> pre-run Theory -> 用户选择 -> Run -> post-run Theory -> Analyze
```

当前完成度如下：

| 层面 | 当前状态 | 主要证据 |
|---|---|---|
| 理论计算实现 | 已完成 | case 驱动的阶段模型、路由解析、固定路径计算、多路径线性规划 |
| 工作流集成 | 已完成 | Plan、Run、Theory、Analyze 之间的授权边界和产物契约已打通 |
| 自动化测试 | 已通过 | 57 个相关测试全部通过，耗时 5.13 秒 |
| Clos single-case | 已闭环 | pre-run 理论、ns-3 仿真、post-run 对比均完成，达成率 89.31% |
| Dragonfly single-case | 已闭环 | pre-run 理论、ns-3 仿真、post-run 对比均完成，达成率 96.10% |
| 30 行 experiment-group | pre-run 阶段完成 | 30/30 case 输入准备和理论计算成功，尚未选择和运行仿真 |

这项工作的核心价值不是用一个 Python 脚本替代 ns-3，而是在仿真前给出可复现的乐观性能边界，在仿真后用统一指标衡量仿真距离该边界还有多远，并把差距分析接入后续结果分析阶段。

## 2. 理论界的定义与使用口径

### 2.1 输出的不是“精确预测”

当前模型输出：

- `completion_time_lower_bound`：工作负载在当前拓扑、路由和链路资源下的乐观完成时间下界，越小越好。
- `per_rank_effective_bandwidth_upper_bound`：每 rank 有效带宽上界。
- `aggregate_payload_bandwidth_upper_bound`：全部 rank 有效载荷带宽上界。
- `wire_bandwidth_upper_bound`：按 `traffic.csv` 线上总字节数定义的带宽上界。
- 瓶颈阶段、瓶颈有向链路、每阶段求解器、路径和输入覆盖信息。

理论模型忽略协议头、控制帧、排队、流控等待、拥塞控制收敛、重传和 Reduce 计算开销，因此正常情况下仿真不会快于该完成时间下界。若出现 `T_sim < T_theory`，应先标记为异常并检查单位、载荷定义、路由解析、阶段依赖和仿真 makespan 提取，而不是直接宣称仿真优于理论极限。

### 2.2 理论达成率

完成时间是越低越好，当前定义为：

```text
completion_time_attainment = T_theory_lower_bound / T_sim
```

带宽是越高越好，当前定义为：

```text
bandwidth_attainment = BW_sim / BW_theory_upper_bound
```

当理论和仿真使用相同载荷定义时，两个达成率应基本一致。对没有“仿真快于理论下界”异常的 case，若把标定精度定义为：

```text
calibration_accuracy = 1 - abs(T_sim - T_theory) / T_sim
```

则它与完成时间达成率数值相同。这个定义可以用于解释“标定精度达到 90%”，但正式验收前仍需明确是要求每个 case 达标、代表性 case 达标，还是统计汇总达标。

### 2.3 计算速度与网络性能是两个不同维度

- 理论完成时间和仿真完成时间描述的是被模拟网络中的业务完成时间，单位通常为 ns 或 ms。
- 理论脚本 wall-clock 和 ns-3 wall-clock 描述的是工具在本机实际运行所需时间，单位通常为 s。

“速度提升 5x”只能比较同一 case 上理论计算与 ns-3 的 wall-clock，不能用理论网络完成时间与仿真网络完成时间相除。当前还需要冻结“只比较 ns-3 core run”还是“比较仿真加 trace 解析的端到端总时间”。

## 3. 已打通的完整工作流

```mermaid
flowchart TD
    A[Plan: 选择规划模式并固化实验定义]
    A --> S1[single-case: experiment-spec.md]
    A --> G1[experiment-group: plan + matrix + manifest + ledger]
    S1 --> S2[Run prepare-only: 准备一个 case]
    G1 --> G2[Run prepare-only: 按矩阵准备全部 case]
    S2 --> S3[Theory pre: 计算当前 case]
    G2 --> G3[Theory pre: 按矩阵顺序逐 case 计算]
    S3 --> S4[展示单个理论结果]
    G3 --> G4[展示完整矩阵理论结果表]
    S4 --> S5[用户决定是否运行当前 case]
    G4 --> G5[用户决定全部运行或指定 skip case_id]
    G5 --> G6[写入 execution-selection.yaml]
    S5 --> S6[用户单独批准仿真]
    G6 --> G7[用户单独批准仿真]
    S6 --> S7[Run execute: 运行当前 case]
    G7 --> G8[Run execute: 仅运行已选 manifest 命令]
    S7 --> P[Theory post: 理论与仿真对比]
    G8 --> P
    P --> Z[Analyze: prediction-vs-actual 与进一步原因分析]
```

### 3.1 两种模式的共同主线

single-case 和 experiment-group 共用同一个阶段边界：

- Plan 先固化目标、拓扑、workload、路由、网络参数和观测配置；
- Run 使用 `execution_mode: prepare-only` 生成和校验 case 输入，禁止执行 `./ns3 run`；
- pre-run Theory 只基于已经准备好的 case 输入计算理论界；
- 理论结果展示后，用户必须另行批准仿真；
- Run 完成仿真后，post-run Theory 使用相同 payload 和时间定义计算 attainment；
- Analyze 结合实验目标、trace、配置和日志做 prediction-vs-actual 与原因分析。

两种模式共用同一个 case 级理论入口和 case 级产物格式：

```bash
python .codex/skills/openusim-theory-validate/scripts/theory_validate.py \
  --case-dir <case_dir> --mode pre
```

pre-run Theory 都写入当前 case 的 `output/theory_summary.json` 和 `output/theory_report.md`。post-run Theory 都读取 `task_statistics.csv` 和可选 `throughput.csv`，生成 validation 产物与自动诊断。

最重要的共同授权原则是：“同意理论分析”只授权 case 输入准备和理论计算，不授权仿真执行。

### 3.2 两种模式的关键区别

| 项目 | single-case | experiment-group |
|---|---|---|
| 适用目标 | 一个明确的 smoke、复现、调试或具体仿真 | A/B、参数扫描、控制变量研究或拓扑比较 |
| Plan 产物 | 一个 `experiment-spec.md` | `experiment-plan.md`、`matrix.yaml`、`command-manifest.yaml`、`run-ledger.md` 和每个 case 的 spec |
| 输入准备范围 | 准备和校验当前 case | 按 matrix 顺序准备和校验所有 case，并在 ledger 中逐行记录状态 |
| pre-run Theory | 计算当前 case 的理论界 | 对每个 preparation-ready case 独立调用 case 级理论入口 |
| 理论结果展示 | 展示一个 case 的理论下界、带宽上界和瓶颈 | 按 matrix 顺序展示完整表格，保留每一行成功或失败状态 |
| 用户决策 | 是否运行当前 case | 运行全部 case，或明确给出需要跳过的 `case_id` |
| `execution-selection.yaml` | 不需要 | 执行前必须存在，并完整划分所有 run/skip case ID |
| Run 范围 | 执行当前 case | 只执行 `run_case_ids` 对应的既有 manifest 命令 |
| 分析方式 | 解释当前 case 的 theory attainment 和差距 | 保留所有行，进行矩阵级 prediction-vs-actual、绝对扫描或 control/treatment 分析 |

### 3.3 Plan 与 case 输入准备

single-case 的 Plan 只需要把一个具体实验固化到 `experiment-spec.md`。当用户明确需要 pre-run Theory 时，Run 以 `prepare-only` 准备该 case，Theory 计算完成后直接询问用户是否批准运行当前 case，不涉及矩阵选择或剪枝。

experiment-group 的 Plan 还必须预先记录 claim、comparison mode、changed variable、fixed controls、prediction、falsification signal、evidence plan、artifact contract 和 checkpoint policy。comparison mode 可以是用户指定 control 的 `baseline`，也可以是不设置隐式 baseline 的 `absolute-sweep`。

矩阵生成后，Plan 展示 `case_id`、`display_name`、`topology_summary`、角色和变化变量，并询问是否启用 pre-run Theory。`case_id` 是跨 matrix、manifest、ledger、selection 和 case 路径的稳定键；拓扑变化时，ID 中包含简短拓扑标识，详细拓扑信息放入可读名称和拓扑摘要。

两种模式进入 Theory 前都必须完成以下准备：

- 生成或校验 `node.csv`、`topology.csv`、`routing_table.csv`、`traffic.csv` 和 `network_attribute.txt`；
- 按 `transport_channel_mode` 判断是否需要 `transport_channel.csv`；
- 完成轻量 case-file gate；
- 明确停止在 `prepare-only`，不执行任何仿真。

experiment-group 还需要在 `run-ledger.md` 中记录每个 case 的准备状态、输入清单和失败原因。一个 case 准备失败不能删除对应 matrix 行，也不能阻断后续 case 的准备。

### 3.4 Theory 与用户选择

对于 single-case，Theory 展示当前 case 的完成时间下界、带宽上界、瓶颈、求解器和限制，然后询问用户是否运行该 case。single-case 不需要 `execution-selection.yaml`，也不存在基于矩阵行的剪枝操作。

对于 experiment-group，Theory 按 `matrix.yaml` 顺序逐 case 调用相同的 case 级入口。每个 case 独立写入自己的 `output/`，一个 case 失败不会阻断后续 case。理论阶段不增加、不删除、不排序矩阵行，也不会根据理论值自动排名或剪枝。

可复用实现中没有 `theory_validate_group.py`，也不生成 package 级共享理论汇总。当前 30 行实验包中的 `run_pre_theory.py` 只是按矩阵顺序调用 case 级 CLI 的一次性编排脚本，不包含另一套理论模型，也不改变正式产物契约。

experiment-group 展示完整理论结果表后，只询问一个选择：运行全部 case，或由用户明确列出不需要运行的 `case_id`。有效选择写入唯一结构化来源 `execution-selection.yaml`：

```yaml
schema_version: 1
source: user
run_case_ids: []
skip_case_ids: []
```

两个列表必须互斥，并恰好覆盖 matrix 中的所有 case。跳过只改变执行选择，不删除 matrix 行、manifest 命令、理论结果或 ledger 历史。

### 3.5 Run、post-run Theory 与 Analyze

Run 在用户再次明确批准仿真后开始执行。single-case 运行当前已批准的 case；experiment-group 只执行 `run_case_ids` 对应的既有 manifest 命令，并把未选择的行保留为 `skipped`。

仿真完成后，post-run Theory 对每个已完成 case 生成理论与仿真对比。single-case 分析当前 case 的达成率和差距；experiment-group 分析必须覆盖完整矩阵，保留每个 case 的 `completed`、`failed`、`skipped` 或 `paused` 执行状态。对具备有效证据的 case，再根据预注册 prediction 标记为 `matched`、`partially_matched`、`mismatched` 或 `inconclusive`；未运行或证据不足的行保持可见，但不参与没有依据的数值比较。

自动诊断只是确定性初步证据，不是完整根因证明。尤其是匹配瓶颈端口的 run-average Tx 利用率，只能支持“链路容量压力是贡献因素”，不能证明阶段内持续饱和，也不能直接推断流控或拥塞控制根因。

## 4. 理论计算实现

### 4.1 代码结构

| 文件 | 职责 |
|---|---|
| `scripts/theory_validate.py` | 稳定 case 级 CLI，支持 `pre` 和 `post` |
| `theory_validation/data_models.py` | 链路、流量任务、路由规则、节点规则和配置数据模型 |
| `theory_validation/case_loader.py` | 读取单位、拓扑、节点、属性、压缩路由和 traffic DAG |
| `theory_validation/route_solver.py` | 完整路径解析、固定路径资源统计、多路径线性规划 |
| `theory_validation/bound_calculator.py` | 阶段下界、依赖 DAG 关键路径、带宽上界和瓶颈计算 |
| `theory_validation/result_comparator.py` | 仿真 makespan、达成率、异常标记和自动诊断 |
| `theory_validation/report_writer.py` | JSON、CSV 和 Markdown 报告输出 |
| `requirements-multipath.txt` | 仅多路径求解需要的 `scipy>=1.11` |

### 4.2 case 驱动的阶段模型

模型以生成后的 case 文件为事实来源：

- `traffic.csv`：任务、字节数、phase 和依赖关系；
- `topology.csv`：双向物理链路、带宽和传播时延；
- `routing_table.csv`：到目标 host/port 的候选出口与 metric；
- `network_attribute.txt`：路由策略和硬件/算法配置上下文；
- 可选 `node.csv`：中间 DEVICE/SWITCH 的 forwarding 和 allocation delay。

每个 phase 的理论下界为资源序列化约束、路径时延约束和任务 release delay 约束的最大值，再沿 `dependOnPhases` DAG 计算关键路径：

```text
T_phase = max(link_congestion_bound, path_delay_bound, release_delay_bound)
T_total = critical_path(T_phase over dependOnPhases)
```

当前输出显式记录四类输入覆盖：网络拓扑/路由、网络流量、硬件配置和算法配置。

### 4.3 路由与多路径

路由解析支持：

- `nodeId` 和 `dstNodeId` 的标量或 `a..b` 压缩范围；
- 多端口目标的 `dstPortId`；
- route `metrics`；
- `UseShortestPaths` 选择最小 metric 候选或全部配置候选；
- 路由循环、缺失 route row、缺失 output port 和不完整多路径分支的严格失败。

当每个 transfer 只有一个候选路径时，直接统计每条有向链路负载，不依赖 SciPy。当存在多条候选路径时，使用 `scipy.optimize.linprog` 的 HiGHS 求解器最小化 phase 拥塞，得到乐观的可分流多商品流下界。不会使用简单等分作为降级策略，因为不同路径可能具有不同容量和共享瓶颈。

### 4.4 Ring 公式的定位

注册的 Ring AllReduce 理想公式为：

```text
T_ring ~= 2 * (N - 1) * (alpha + (M / N * 8) / B)
```

大消息、忽略每步固定延迟时：

```text
T_ring ~= 2 * (N - 1) / N * M * 8 / B
```

该公式只作为算法级 sanity reference。只要完整 case 已存在，正式结果始终采用拓扑感知的 case 驱动阶段模型。

### 4.5 理论模型支持与验证成熟度

这里描述的是 Theory 对不同 AllReduce 算法的模型成熟度，不是 Plan 阶段替用户选择算法的默认顺序。用户只说明 AllReduce、但没有明确具体算法时，实验定义仍不完整，必须先选择 `ar_ring`、`ar_nhr`、`ar_rhd` 或一个边界明确的自定义算法，才能生成 case。

| 算法 | 当前等级 | 说明 |
|---|---|---|
| `ar_ring` | verified | 当前主要验证对象 |
| `ar_nhr` | experimental | 使用相同 phase 模型，但算法解释仍需补充验证 |
| `ar_rhd` | experimental | 非 2 次幂时可能存在 FoldIn/FoldOut，解释仍需补充验证 |
| 其他 traffic DAG | generic phase model | 可计算通用阶段下界，但不提供算法专属结论 |

当前版本消费生成后的 phase DAG，但不独立验证 `ar_ring` 等标签与实际调度是否一致。

## 5. 产物契约

pre-run Theory 在每个 case 的 `output/` 下生成：

- `theory_summary.json`：供后续工具消费的结构化结果；
- `theory_report.md`：供人工 review 的理论报告。

post-run Theory 额外生成：

- `validation_summary.json`；
- `validation_summary.csv`；
- `validation_report.md`。

`validation_summary.json` 中包含 `automatic_diagnosis`，状态可能为：

- `no-material-gap`；
- `supported`；
- `inconclusive`；
- `anomalous`；
- `incomplete`。

experiment-group 只在 `run-ledger.md` 记录每个 case 的状态、case 级产物路径和错误，不创建 package 级理论 summary。

## 6. 自动化验证

执行命令：

```bash
python -m pytest \
  tests/openusim_skills/test_theory_validate.py \
  tests/openusim_skills/test_domain_experiment_matrix.py \
  tests/openusim_skills/test_dragonfly_topology_pattern.py \
  tests/openusim_skills/test_skill_docs.py -q
```

结果：

```text
57 passed in 5.13s
```

测试分布：

| 测试文件 | 用例数 | 覆盖重点 |
|---|---:|---|
| `test_theory_validate.py` | 19 | pre/post、压缩路由、完整路径、多路径 LP、SciPy 缺失、节点时延、自动诊断 |
| `test_domain_experiment_matrix.py` | 7 | 通信域完整覆盖、baseline/absolute sweep、矩阵和 case 产物 |
| `test_dragonfly_topology_pattern.py` | 6 | canonical 约束、全局链路均衡、MIN 路径、理论输入兼容性 |
| `test_skill_docs.py` | 25 | 阶段交接、AllReduce 算法生成门槛、selection、产物契约、文档引用和禁止 group validator |

这些测试验证了代码和流程契约，但不能替代对更多真实实验规模、路由模式和 AllReduce 算法的数值验证。

## 7. 实验用例与理论标定作用

### 7.1 128-host Clos Ring AllReduce

实验路径：`scratch/20260721-clos128-ring-allreduce-32mb/`

关键设置：

- 128 hosts，8 leaves，16 spines，16 hosts/leaf；
- 256 条物理链路，全部为 400Gbps、20ns；
- 128-rank `ar_ring`，32MB/rank，线性 rank mapping；
- 254 phases，32,512 tasks；
- `ADAPTIVE`、shortest-path-only、on-demand transport、balanced observability；
- 仿真使用 `--mtp-threads=8`。

理论与仿真结果：

| 指标 | 结果 |
|---|---:|
| 理论完成时间下界 | 1.33169152 ms |
| 仿真完成时间 | 1.49116416 ms |
| 完成时间达成率 | 89.3055% |
| 理论每 rank 带宽上界 | 201.574803 Gbps |
| 仿真每 rank 带宽 | 180.017374 Gbps |
| 带宽达成率 | 89.3055% |
| 理论求解 | 254/254 phases 使用 multipath LP |
| 自动诊断 | `supported`，`small-gap` |
| 瓶颈端口 run-average Tx 利用率 | 92.5725% |

理论标定在该实验中的作用：

- 在仿真前确认 16 条等价 Spine 路径需要多路径乐观下界，而不是随意固定或均分；
- 将 1.491ms 仿真结果解释为达到理论上界能力的 89.31%，而不是孤立地报告一个耗时；
- 将最大阶段差距定位到 phase 186，并用瓶颈端口利用率支持链路容量压力是贡献因素；
- 同时保留“缺少流控和拥塞控制 trace，不能给出完整根因”的限制。

按实验记录，理论计算约 36.6s；ns-3 core run 为 108.844790s，约为理论计算的 2.97 倍；包含 trace 处理的总 wall-clock 为 267.904933s，约为理论计算的 7.32 倍。两种口径会给出不同结论，因此当前不能不加限定地宣称“5x”。

执行记录曾生成约 5.47GB 的 `runlog/`，但当前目录仅保留结构化 summary/output，没有保留 `runlog/` 目录；后续若要做更深根因分析，需要明确 raw trace 的保留策略。

### 7.2 100-host classic Dragonfly Ring AllReduce

实验路径：`scratch/20260721-dragonfly-100hosts-ring-ar/`

关键设置：

- canonical classic Dragonfly：`p=5`、`a=4`、`h=1`、`g=5`；
- 100 hosts、20 routers、140 条物理链路；
- host、local 和 global links 均为 400Gbps、10ns；
- 100-rank `ar_ring`，32MB/rank，线性 rank mapping；
- 198 phases，19,800 tasks；
- deterministic MIN + `HASH`、shortest-path-only、on-demand transport；
- 仿真使用 `rng-run=10` 和 `--mtp-threads=8`。

理论与仿真结果：

| 指标 | 结果 |
|---|---:|
| 算法级 Ring sanity reference | 1.3287555072 ms |
| 拓扑感知理论完成时间下界 | 2.65793536 ms |
| 仿真完成时间 | 2.76590144 ms |
| 完成时间达成率 | 96.0965% |
| 理论每 rank 带宽上界 | 100.993975 Gbps |
| 仿真每 rank 带宽 | 97.051707 Gbps |
| 带宽达成率 | 96.0965% |
| 理论求解 | fixed-path direct accounting，0 multipath phases |
| 自动诊断 | `no-material-gap`，`near-bound` |
| 瓶颈端口 run-average Tx 利用率 | 98.025% |

理论标定在该实验中的作用：

- 算法理想公式给出 1.329ms，而拓扑感知模型给出 2.658ms，清楚体现 Dragonfly 路由和共享链路使理论下界约翻倍；
- 仿真达到拓扑感知理论界的 96.10%，说明当前固定 MIN 路由模型与仿真结果较一致；
- 最大可比 phase 只比理论慢约 3.99%，自动诊断判断没有显著 theory-to-simulation gap；
- 98.025% 的瓶颈端口利用率是支持证据，但仍不等同于完整根因证明。

该 case 的理论 wall-clock 没有被持久化，因此不能用于正式计算速度提升比例。仿真记录为 core run 92.265611s、trace 671.618372s、total 767.052476s。

### 7.3 五种拓扑 x 六种通信域的 30 行 experiment-group

实验路径：`scratch/20260721-ring-allreduce-topology-domain-interaction/`

设计：

- `comparison_mode: absolute-sweep`，没有隐式 baseline；
- 五种 100-host 拓扑：Physical Ring、Full Mesh、10x10 2D Full Mesh、10L/10S Clos、classic Dragonfly；
- 通信域大小：4、5、10、20、50、100；
- 每个 case 覆盖全部 100 hosts，通信域等大、不重叠；
- 固定 `ar_ring`、32MB/rank、linear mapping、400Gbps、10ns、`HASH`、shortest paths、on-demand transport 和 balanced observability；
- topology-major、domain-size ascending，共 30 行。

每种通信域对应的 workload 规模：

| 通信域大小 | 域数量 | phase 数 | task 数 |
|---:|---:|---:|---:|
| 4 | 25 | 150 | 600 |
| 5 | 20 | 160 | 800 |
| 10 | 10 | 180 | 1,800 |
| 20 | 5 | 190 | 3,800 |
| 50 | 2 | 196 | 9,800 |
| 100 | 1 | 198 | 19,800 |

30/30 个 case 的输入准备和 pre-run Theory 已成功。当前理论完成时间下界如下，单位为 ms：

| 拓扑 | cd=4 | cd=5 | cd=10 | cd=20 | cd=50 | cd=100 |
|---|---:|---:|---:|---:|---:|---:|
| Physical Ring | 1.006633 | 1.073746 | 1.207987 | 1.275146 | 1.315364 | 1.329039 |
| Full Mesh | 1.006633 | 1.073746 | 1.207987 | 1.275146 | 1.315364 | 1.329039 |
| 10x10 2D Full Mesh | 1.006633 | 1.073746 | 1.207987 | 1.275146 | 1.315364 | 1.329039 |
| 10L/10S Clos | 1.006633 | 1.073746 | 1.207987 | 1.275146 | 1.315364 | 1.329039 |
| classic Dragonfly | 1.006633 | 1.073746 | 1.207987 | 1.275146 | 2.630682 | 2.657935 |

这组结果已经体现了 pre-run Theory 的价值：

- 在当前理想资源模型下，前四种拓扑的六条曲线完全重合，说明预注册的部分“局部性差异”并没有反映到理论下界中，后续需要依靠仿真检验排队和协议行为是否产生差异；
- Dragonfly 在 cd=4/5/10/20 时与其他拓扑一致，但在 cd=50/100 跨 group 后，下界约变为其他拓扑的 2 倍，提前暴露了 group 间共享链路瓶颈；
- 这使用户可以基于完整事实决定是否运行全部 30 行，或明确跳过某些 case，而不是由系统自动删除“看起来效果不好”的实验；
- 即使用户最终运行全部矩阵，理论结果也为仿真后的 attainment 和 interaction residual 提供了统一基准。

当前该实验组没有 `execution-selection.yaml`，所有 case 都处于 `pending-simulation-selection`；没有运行任何仿真，也没有 group 的 `task_statistics.csv`、`throughput.csv` 或 post-run validation 结果。30 个 theory 运行的逐 case duration 只打印到控制台，没有持久化到 ledger，因此当前也不能据此汇总理论计算速度。

## 8. 对验收指标的当前支撑程度

### 8.1 “标定精度达到 90% 以上”

按非异常 case 的 completion-time attainment 解释：

| case | 标定精度/达成率 | 是否达到 90% |
|---|---:|---|
| 128-host Clos | 89.3055% | 否，低 0.6945 个百分点 |
| 100-host Dragonfly | 96.0965% | 是 |

两个 case 的简单平均为 92.70%，但不建议只用平均值掩盖 Clos 未达标。更稳妥的汇报是：当前已有 2 个完整闭环 case，其中 1 个超过 90%，另 1 个接近但未达到；30 行矩阵尚无仿真结果，当前证据不足以宣称阶段性验收整体达标。

建议正式验收时提前固定：

- 精度公式和 payload/time 定义；
- case 选择和权重；
- 异常 case 的处理方式；
- 要求每个 case 达标、P90 达标，还是整体加权平均达标；
- 重复运行和置信区间要求。

### 8.2 “速度相比仿真提升 5x”

当前只在 Clos case 中保留了理论 wall-clock：

| 比较口径 | ns-3/理论速度比 | 是否达到 5x |
|---|---:|---|
| ns-3 core run / 理论计算 | 2.97x | 否 |
| ns-3 total（含 trace）/ 理论计算 | 7.32x | 是 |

因此目前不能不加限定地报告 5x。需要后续统一采集：

- theory wall-clock；
- ns-3 config wall-clock；
- ns-3 core run wall-clock；
- trace parsing wall-clock；
- end-to-end total wall-clock；
- 相同机器、线程数、输入 case 和缓存状态。

## 9. 已知限制与风险

1. 模型是乐观理论下界，不包含协议、排队、流控、拥塞控制、重传和计算开销。
2. host injection/receive 独立上限尚未建模，除非能从当前属性中确认。
3. AllReduce schedule consistency 尚未独立验证，只消费 `traffic.csv` phase DAG。
4. 多路径是可分流 LP 下界，不是对 `HASH` 或 `ADAPTIVE` 实际逐包路径的预测。
5. 多路径 case 依赖 SciPy；当前 experiment-group 在 Windows Python 上计算，WSL Python 缺少该可选依赖。
6. 30 行实验组还没有仿真结果，无法验证理论排序、interaction residual 和 attainment。
7. 两个 single-case 第一次运行都暴露了 `network_attribute.txt` 的 CRLF 解析问题，当前通过转换为 LF 修复；后续应在输入 gate 中自动检查或统一写出 LF。
8. `scratch/**/output/` 被 Git 忽略，理论和仿真结果需要单独的归档/交付策略。
9. Clos 的 raw `runlog/` 当前未保留，限制了后续深层 trace 根因分析。
10. 部分新增 Markdown 中仍可见字符编码异常示例，提交前应做 UTF-8 文档清理。
11. 当前工作树变更量大且大多未跟踪，尚不等同于可发布或已提交状态。

## 10. 建议的后续工作

1. 让用户 review 30 行 pre-run 理论表，并明确全部运行或给出需要跳过的 case ID。
2. 生成覆盖全部 30 行的 `execution-selection.yaml`，再单独获取仿真批准。
3. 按 manifest 顺序运行选择后的 case，持续更新 ledger，保留失败、跳过和未决行。
4. 对完成的 case 执行 post-run Theory，生成 attainment 和自动诊断。
5. 在 Analyze 阶段计算 prediction-vs-actual 和 interaction residual，判断 Dragonfly 的跨 group 惩罚是否在仿真中保持。
6. 增加统一 wall-clock 采集与汇总代码，冻结 5x 指标口径。
7. 增加正式标定精度汇总，明确 90% 是逐 case 门槛还是统计门槛。
8. 修复 LF 写出和 Markdown 编码问题，并设计 ignored output 的归档方式。
9. 整理工作树后按功能、文档、测试和实验资产拆分提交。

## 11. 汇报建议

明天汇报可以按以下顺序展开：

1. 先说明理论界不是替代仿真，而是给仿真提供可解释的性能上限和标定基准。
2. 展示完整工作流，强调 theory approval 与 simulation approval 已严格分离。
3. 用 Clos 和 Dragonfly 两个闭环 case 展示 89.31% 与 96.10% 的实际达成率。
4. 用 30 行矩阵展示理论预筛查发现：Dragonfly 只有在通信域跨 group 后出现约 2 倍下界惩罚。
5. 最后如实说明 90% 指标已有部分支撑，5x 指标依赖 wall-clock 口径，30 行矩阵仍待用户选择和仿真验证。

## 附录 A：稳定命令入口

pre-run Theory：

```bash
python .codex/skills/openusim-theory-validate/scripts/theory_validate.py \
  --case-dir <case_dir> --mode pre
```

post-run Theory：

```bash
python .codex/skills/openusim-theory-validate/scripts/theory_validate.py \
  --case-dir <case_dir> --mode post
```

仅当 case 存在多条候选路径且当前环境缺少 SciPy 时：

```bash
python -m pip install -r \
  .codex/skills/openusim-theory-validate/requirements-multipath.txt
```

## 附录 B：关键文件

- 理论阶段定义：`.codex/skills/openusim-theory-validate/SKILL.md`
- 理论 CLI：`.codex/skills/openusim-theory-validate/scripts/theory_validate.py`
- AllReduce 模型：`.codex/skills/openusim-references/allreduce-theory-bounds.md`
- 理论报告契约：`.codex/skills/openusim-references/theory-validation-report.md`
- Clos 实验：`scratch/20260721-clos128-ring-allreduce-32mb/`
- Dragonfly 实验：`scratch/20260721-dragonfly-100hosts-ring-ar/`
- 30 行实验组：`scratch/20260721-ring-allreduce-topology-domain-interaction/`
