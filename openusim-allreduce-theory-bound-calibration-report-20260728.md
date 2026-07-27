# OpenUSim AllReduce 理论界标定工作汇报

汇报日期：2026-07-28

本文介绍 OpenUSim 当前的 AllReduce 理论界标定能力、三种受支持算法的理论耗时公式，以及数据量大小和拓扑大小两组标定实验。当前模型定位为公式级算法理论下界：它使用统一的 `N/S/B/L` 输入计算理想完成时间，再与仿真完成时间比较，用于评估理论界的绝对标定精度。

## 第一部分：理论界标定 Skill 与工作流程

### 1.1 目录结构

理论界标定的核心实现、跨阶段协作文件和测试文件如下：

```text
.codex/skills/
├── openusim-theory-validate/
│   ├── SKILL.md
│   └── scripts/
│       └── theory_validate.py
├── openusim-plan-experiment/
│   └── SKILL.md
├── openusim-run-experiment/
│   └── SKILL.md
├── openusim-analyze-results/
│   └── SKILL.md
└── openusim-references/
    ├── allreduce-theory-bounds.md
    ├── theory-validation-report.md
    ├── controlled-experiment-method.md
    ├── workload-options.md
    ├── spec-to-toolchain.md
    └── spec-rules.md

tests/openusim_skills/
├── test_theory_validate.py
└── test_skill_docs.py
```

当前核心目录只保留一个理论计算脚本，不再使用旧版的多文件拓扑感知计算结构。各文件在理论界标定中的职责如下。

| 文件 | 理论界标定相关作用 |
|---|---|
| `.codex/skills/openusim-theory-validate/SKILL.md` | 定义公式解释、直接输入计算、prepared case 运行前理论计算、运行后理论与仿真比较，以及相应的输入和授权边界。 |
| `.codex/skills/openusim-theory-validate/scripts/theory_validate.py` | 统一实现 `N/S/B/L` 解析、三种算法的公式分支、理论时间计算、仿真 makespan 提取、标定精度分类及 JSON/CSV/Markdown 输出。 |
| `.codex/skills/openusim-references/allreduce-theory-bounds.md` | 记录 Ring、NHR、HD/RHD 的公式、参数单位、case 字段映射、多通信域语义和模型假设。 |
| `.codex/skills/openusim-references/theory-validation-report.md` | 规定运行前理论报告、运行后标定报告、异常检查以及实验组展示字段。 |
| `.codex/skills/openusim-references/controlled-experiment-method.md` | 规定实验组的变量控制、实验矩阵、prepare-only 输入准备、执行选择、run ledger（运行台账）和 prediction-vs-actual 分析方法。 |
| `.codex/skills/openusim-references/workload-options.md` | 定义受支持的 AllReduce workload 及 `traffic.csv` 生成输入，明确 `data_size` 是每个参与 rank 的数据量。 |
| `.codex/skills/openusim-references/spec-to-toolchain.md` | 将 `experiment-spec.md` 中的拓扑、workload 和运行配置映射到 case 生成工具与仿真命令。 |
| `.codex/skills/openusim-references/spec-rules.md` | 约束实验规格、实验矩阵和阶段状态，使理论计算能够从稳定的 case 描述中读取输入。 |
| `tests/openusim_skills/test_theory_validate.py` | 验证单位换算、公式系数、二次幂和非二次幂分支、case 输入解析、非均匀链路拒绝规则及运行后标定精度输出。 |
| `tests/openusim_skills/test_skill_docs.py` | 验证各阶段 Skill 和参考文档之间的字段、文件及流程约定保持一致。 |

`theory_validate.py` 的实现可以概括为五个步骤：

1. 从命令行或 prepared case 解析 `algorithm/N/S/B/L`。
2. 根据算法和 `N` 选择有效公式分支并计算 `K_L`、`K_S`。
3. 计算延迟项、序列化项、理论完成时间下界和每卡有效带宽上界。
4. 生成运行前的 `theory_summary.json` 和 `theory_report.md`。
5. 仿真完成后读取 `task_statistics.csv`，生成 `validation_summary.json`、`validation_summary.csv` 和 `validation_report.md`。

### 1.2 支持的使用方式

理论界标定能力提供三种主要入口：

- 公式解释：只给出公式、适用条件、参数含义、单位和模型边界，不要求创建 case。
- 直接计算：用户直接提供 `algorithm/N/S/B/L`，脚本计算数值理论界。
- case 标定：从 prepared case 读取输入，运行前计算理论界，运行后与仿真结果比较。

对于 prepared case，五个公式输入的来源固定为：算法来自 `experiment-spec.md`，`N` 来自 `comm_domain_size`，`S` 来自每卡 `data_size`，`B` 和 `L` 分别来自 `topology.csv` 中统一的 `bandwidth` 和 `delay`。如果链路带宽或延迟不统一，系统不会自动取最小值、最大值或平均值，而是要求显式提供标量覆盖值。

### 1.3 完整工作流程

公式解释和直接输入计算可以停留在 Theory 阶段，不需要创建实验 case。需要生成并运行 OpenUSim case 时，Plan 首先根据实验目标选择 `single-case` 或 `experiment-group`，两种模式分别采用以下流程。

#### 1.3.1 Single-case 流程

Single-case 用于一个明确的拓扑、workload 和参数组合，例如 smoke run、旧 case 复现、失败 case 调试或一次具体仿真。

```mermaid
flowchart TD
    A[Plan single-case<br/>生成 experiment-spec.md] --> B{是否先计算理论界}
    B -->|启用运行前理论| C[Run prepare-only<br/>生成并验证输入]
    C --> D[Theory pre<br/>运行前理论界]
    D --> E[用户单独批准仿真]
    B -->|明确要求直接仿真| E
    E --> F[Run execute<br/>执行单个 case]
    F --> G{是否进行理论比较}
    G -->|是| H[Theory post<br/>必要时先补齐理论摘要]
    G -->|否| I[Analyze<br/>解释仿真结果]
    H --> I
```

Single-case 的核心规划文件是 `experiment-spec.md`。只有启用运行前理论界时，才先使用 `prepare-only` 生成并验证输入；理论计算完成后还需要用户单独批准仿真。如果用户已经明确要求直接仿真，则不额外插入运行前理论询问。Single-case 不使用 `execution-selection.yaml`，准备、理论和运行状态统一记录在 `experiment-spec.md` 中。

#### 1.3.2 Experiment-group 流程

Experiment-group 用于算法对比、拓扑对比、参数扫描和敏感性研究，一个实验包中包含多个受同一实验目标约束的 case。

```mermaid
flowchart TD
    A[Plan experiment-group<br/>生成计划和矩阵] --> B{是否启用运行前理论}
    B -->|是| C[Run prepare-only<br/>准备全部矩阵输入]
    C --> D[Theory pre<br/>按矩阵逐 case 计算]
    D --> E[用户选择运行或跳过的 case]
    B -->|否| F[用户批准完整矩阵执行]
    E --> G[写入 execution-selection.yaml]
    F --> G
    G --> H[Run execute<br/>执行获批 case]
    H --> I{是否进行运行后理论比较}
    I -->|是| J[Theory post<br/>必要时先补齐理论摘要]
    I -->|否| K[Analyze<br/>prediction-vs-actual 分析]
    J --> K
```

Experiment-group 的 Plan 阶段生成 `experiment-plan.md`、`matrix.yaml`、`command-manifest.yaml`、`run-ledger.md` 和各 case 的 `experiment-spec.md`。启用运行前理论界后，`prepare-only` 和 Theory pre 覆盖完整矩阵；用户看完理论结果后，再通过 `execution-selection.yaml` 完整划分要运行和跳过的 case。Run 严格执行这份选择，Analyze 保留成功、失败、超时、跳过和未完成结果。

#### 1.3.3 两种模式的主要区别

| 对比项 | Single-case | Experiment-group |
|---|---|---|
| 适用场景 | 一个具体 case、复现或调试 | 对比、参数扫描或敏感性研究 |
| 核心规划产物 | 一个 `experiment-spec.md` | 实验计划、矩阵、命令清单、运行台账和逐 case spec |
| `prepare-only` | 启用运行前理论界时使用 | 启用运行前理论界时覆盖全部矩阵 |
| Theory pre | 对一个 prepared case 计算 | 按 `matrix.yaml` 顺序逐 case 计算 |
| 执行选择文件 | 不需要 `execution-selection.yaml` | 执行前必须用 `execution-selection.yaml` 覆盖全部矩阵 ID |
| 状态记录 | 写入 `experiment-spec.md` 的准备、理论和 Execution Record | 写入 `run-ledger.md`，即整个实验组的持久化运行台账 |
| 结果分析 | 解释一个 case 的结果 | 按预注册预测执行 prediction-vs-actual 矩阵分析 |

两种模式中，`prepare-only` 的作用相同：只生成并验证 case 输入，不执行 `./ns3 run`。理论计算授权不能替代仿真授权，完成 Theory pre 后仍需用户明确批准正式执行。

## 第二部分：三种 AllReduce 理论耗时公式

### 2.1 统一模型

三种算法都写成延迟项与数据序列化项之和：

```text
T = K_L * L + K_S * (8 * S / B)
```

| 参数 | 含义 | 单位 |
|---|---|---|
| `T` | 一个通信域完成一次 AllReduce 的理论时间下界 | seconds，或统一换算后的时间单位 |
| `N` | 一个 AllReduce 通信域内参与通信的 rank/卡数，不是通信域数量 | count |
| `S` | 每个 rank 在 AllReduce 开始前持有的输入数据量 | Byte/rank |
| `B` | 一次模型化数据交换可使用的标量带宽 | bit/s |
| `L` | 一个算法通信步骤支付的标量静态延迟 | seconds，或统一换算后的时间单位 |
| `K_L` | 串行算法通信步骤数，即延迟系数 | 无量纲 |
| `K_S` | 每卡累计通信数据量相对于 `S` 的归一化系数 | 无量纲 |

由于 `S` 使用 Byte、`B` 使用 bit/s，数据序列化项必须写成 `8 * S / B`。AllReduce 的规约操作改变的是张量中的数值，不会把各卡张量拼接起来；因此操作完成后每卡仍持有大小为 `S` 的规约结果，而不是 `N * S`。

若存在多个参数相同、相互独立且并发运行的通信域，理想情况下整个 case 的完成时间取各通信域完成时间的最大值。相同通信域的结果相等，因此不应再乘以 `domain_count`。

### 2.2 Ring AllReduce

Ring AllReduce 由 Ring Reduce-Scatter 和 Ring AllGather 两个阶段组成：

```text
T_ring = 2 * (N - 1) * L + 2 * ((N - 1) / N) * (8 * S / B)

K_L = 2 * (N - 1)
K_S = 2 * (N - 1) / N
```

推导过程：

- Reduce-Scatter 和 AllGather 各执行 `N - 1` 个串行通信步骤，因此延迟项为 `2 * (N - 1) * L`。
- 每个步骤中，每卡发送一个大小约为 `S / N` 的数据块。
- 单阶段每卡累计发送 `(N - 1) * S / N`，两个阶段累计发送 `2 * (N - 1) * S / N`。
- 将累计字节数换算成 bit 并除以 `B`，得到公式中的序列化项。

### 2.3 NHR AllReduce

令：

```text
k = ceil(log2(N))
```

NHR 的理论耗时为：

```text
T_NHR = 2 * k * L + 2 * ((N - 1) / N) * (8 * S / B)

K_L = 2 * k
K_S = 2 * (N - 1) / N
```

推导过程：

- NHR 的 Reduce-Scatter 和 AllGather 各执行 `ceil(log2(N))` 个通信轮次，因此延迟项为 `2 * k * L`。
- 每轮只交换当前 rank 所负责的部分切片；在理想 `S / N` 切分下，Reduce-Scatter 每卡累计发送 `(N - 1) * S / N`。
- AllGather 的累计发送量相同，因此总数据量系数仍为 `2 * (N - 1) / N`。
- NHR 与 Ring 的带宽项相同，主要差别是串行通信步骤由 `2 * (N - 1)` 变为 `2 * ceil(log2(N))`。

该公式同时适用于二次幂和非二次幂的 `N > 1`。当 `N = 1` 时没有通信，理论时间为 `0`。

### 2.4 RHD AllReduce

`ar_rhd` 根据 `N` 是否为 2 的幂选择公式分支。

当 `N > 1` 且为 2 的幂时，使用 Halving-Doubling 分支：

```text
k = log2(N)

T_HD = 2 * k * L + 2 * ((N - 1) / N) * (8 * S / B)

K_L = 2 * k
K_S = 2 * (N - 1) / N
```

Halving 阶段每轮将参与的数据范围减半，单卡发送量依次为 `S/2, S/4, ..., S/N`，累计为 `(N - 1) * S / N`；Doubling 阶段执行逆向收集，通信步数和累计数据量相同。因此总步数为 `2 * log2(N)`，总数据量系数为 `2 * (N - 1) / N`。

当 `N > 1` 且不是 2 的幂时，使用 Recursive Halving-Doubling 分支：

```text
p = floor(log2(N))

T_RHD = (3 + 2 * p) * L + 2 * (2 - 1 / 2^p) * (8 * S / B)

K_L = 3 + 2 * p
K_S = 2 * (2 - 1 / 2^p)
```

该分支先把非规则规模折叠到不大于 `N` 的最大二次幂核心，再执行 `p` 轮 Halving 和 `p` 轮 Doubling，最后恢复被折叠的参与者。折叠、核心通信和恢复共同形成 `3 + 2 * p` 个串行步骤，其累计数据交换量对应 `2 * (2 - 1 / 2^p) * S`。当 `N = 1` 时没有通信，理论时间为 `0`。

### 2.5 模型边界

公式结果是给定标量通信假设下的乐观算法完成时间下界。当前模型不解析或计算：

- 拓扑路径长度、具体路由、多路径和物理链路共享；
- 数据规约的计算成本；
- 报文头、控制报文和协议处理开销；
- 排队、调度、流控和拥塞控制等待；
- 重传、重叠不完整及实现开销。

因此，理论与仿真的时间差只能说明存在未被公式覆盖的开销，不能仅凭公式结果定位具体拓扑、路径、链路、端口或协议根因。

## 第三部分：标定实验

### 3.1 指标与判定方法

仿真完成时间从完整任务时间中提取：

```text
T_simulation = max(taskCompletesTime) - min(taskStartTime)
```

绝对标定精度（下界贴合度）定义为：

```text
attainment = T_theory / T_simulation
```

| 分类 | 判定条件 |
|---|---|
| 通过 | 任务完整，且 `0.90 <= attainment <= 1.00` |
| 未达标 | 任务完整，且 `attainment < 0.90` |
| 理论下界异常 | 任务完整，且 `attainment > 1.00` |
| 未完成 | 任务集合或时间信息不完整，包括执行失败和超时 |

这里的 `attainment` 是本文采用的绝对标定精度指标，但它不是对称误差。当 `T_theory <= T_simulation` 时，数值越接近 `1`，表示理论界与仿真结果越接近；当 `attainment > 1` 时，不能理解为精度超过 100%，而应判定为理论下界异常并检查输入、单位和 makespan 提取过程。

### 3.2 实验一：数据量大小对标定结果的影响

#### 实验目的

在通信规模、网络参数和运行参数固定时，研究每卡 AllReduce 数据量变化是否会改变三种算法在五类拓扑上的绝对标定精度，并判断已有的大数据量结论能否推广到较小数据量。

#### 实验设置

| 项目 | 设置 |
|---|---|
| 实验类型 | `absolute-sweep`，不指定基线 |
| 通信规模 | `N = 24`，单通信域 |
| 每卡数据量 | `64 KiB`、`4 MiB`、`32 MiB` |
| AllReduce 算法 | `ar_ring`、`ar_nhr`、`ar_rhd` |
| 拓扑 | FullMesh、Physical Ring、nDFM 4×6、Clos 4L×6S×6H/L、Dragonfly p2/a3/h1/g4 |
| 链路参数 | `B = 400 Gbit/s`，`L = 10 ns` |
| 其他固定项 | `domain_count=1`、线性 rank 映射、`phase_delay=0ns`、HASH 最短路径、on-demand transport、minimal observability、`mtp_threads=8` |
| 实验规模 | `5 × 3 × 3 = 45` 个 case |
| 单 case 超时 | 300 秒 |

#### 实验结果

下表每个数值为绝对标定精度 `attainment`。粗体表示达到 90% 标定标准。

| 拓扑 | 算法 | 64 KiB | 4 MiB | 32 MiB |
|---|---|---:|---:|---:|
| FullMesh | `ar_ring` | 54.19% | **96.14%** | **97.27%** |
| FullMesh | `ar_nhr` | 80.26% | **97.08%** | **97.36%** |
| FullMesh | `ar_rhd` | **90.72%** | **93.99%** | **94.20%** |
| Physical Ring | `ar_ring` | 54.19% | **96.14%** | **97.27%** |
| Physical Ring | `ar_nhr` | 31.83% | 42.98% | 超时 |
| Physical Ring | `ar_rhd` | 25.79% | 26.52% | 26.48% |
| nDFM 4×6 | `ar_ring` | 29.26% | 51.72% | 52.13% |
| nDFM 4×6 | `ar_nhr` | 42.81% | 48.69% | 48.80% |
| nDFM 4×6 | `ar_rhd` | 58.63% | 66.58% | 66.54% |
| Clos 4L×6S×6H/L | `ar_ring` | 15.46% | 79.34% | 89.21% |
| Clos 4L×6S×6H/L | `ar_nhr` | 33.19% | 67.23% | 68.21% |
| Clos 4L×6S×6H/L | `ar_rhd` | 41.38% | 54.96% | 55.22% |
| Dragonfly p2/a3/h1/g4 | `ar_ring` | 12.33% | 46.65% | 48.60% |
| Dragonfly p2/a3/h1/g4 | `ar_nhr` | 22.19% | 32.57% | 27.65% |
| Dragonfly p2/a3/h1/g4 | `ar_rhd` | 40.19% | 52.68% | 52.35% |

| 数据量 | 完成 case | 通过 case | 完整 case 通过率 | 严格矩阵通过率 |
|---|---:|---:|---:|---:|
| 64 KiB | 15/15 | 1 | 6.67% | 6.67% |
| 4 MiB | 15/15 | 4 | 26.67% | 26.67% |
| 32 MiB | 14/15 | 4 | 28.57% | 26.67% |
| 总体 | 44/45 | 9 | 20.45% | 20.00% |

唯一未完成的 case 是 Physical Ring `ar_nhr`、32 MiB，达到 300 秒 wall-clock 超时；其仿真时间和标定精度不参与完整 case 通过率计算，但在严格矩阵通过率中按未通过保留。

#### 实验结论

- 整个矩阵没有达到 90% 的标定目标：严格口径下只有 `9/45` 个 case 通过，总体通过率为 `20.00%`。
- 从 64 KiB 增加到 4 MiB 时，15 个拓扑算法块的绝对标定精度全部上升；通过数由 1 个增加到 4 个，说明小数据量下公式未覆盖开销的相对影响更明显。
- 从 4 MiB 增加到 32 MiB 后，多数组合的绝对标定精度趋于稳定，完整 case 中通过数保持为 4 个。该趋势与固定开销占比下降的解释一致，但仅凭当前理论差值不能确定具体根因。
- FullMesh 三种算法和 Physical Ring `ar_ring` 在 4 MiB、32 MiB 下达到 90%；其他多跳或共享网络组合仍存在明显公式差距。

实验依据：[实验计划](scratch/20260726-allreduce-n24-payload-sweep/experiment-plan.md)、[结果分析](scratch/20260726-allreduce-n24-payload-sweep/prediction-vs-actual-analysis.md)、[结果矩阵](scratch/20260726-allreduce-n24-payload-sweep/prediction-vs-actual-matrix.csv)。

### 3.3 实验二：拓扑大小对标定结果的影响

#### 实验目的

在每卡数据量、链路参数、路由和运行配置固定时，将通信规模从 `N=12` 扩展到 `N=40` 和 `N=84`，研究三种 AllReduce 公式在五类拓扑上的绝对标定精度及规模增长趋势。

#### 实验设置

| 项目 | 设置 |
|---|---|
| 实验类型 | `baseline`，每个拓扑算法块以 `N=12` 为 control，`N=40/84` 为 treatment |
| 通信规模 | `N = {12, 40, 84}`，`host_num=N`，`comm_domain_size=N` |
| 每卡数据量 | 固定为 `4 MiB/rank` |
| AllReduce 算法 | `ar_ring`、`ar_nhr`、`ar_rhd` |
| 链路参数 | `B = 400 Gbit/s`，`L = 10 ns` |
| 其他固定项 | 单通信域、线性 rank 映射、`phase_delay=0ns`、HASH 最短路径、on-demand transport、minimal observability、`mtp_threads=8` |
| 实验规模 | `5 × 3 × 3 = 45` 个 case |

各拓扑族随通信规模采用如下确定性结构：

| 拓扑族 | N=12 | N=40 | N=84 |
|---|---|---|---|
| FullMesh | 12 hosts，66 links | 40 hosts，780 links | 84 hosts，3486 links |
| Physical Ring | 12 hosts，12 links | 40 hosts，40 links | 84 hosts，84 links |
| nDFM | 3×4，30 links | 5×8，220 links | 7×12，714 links |
| Clos | 3L×4S×4H/L，24 links | 10L×4S×4H/L，80 links | 21L×4S×4H/L，168 links |
| Dragonfly | p2/a2/h1/g3，18 links | p2/a4/h1/g5，80 links | p2/a6/h1/g7，210 links |

除绝对标定精度外，本实验还比较相对于同一拓扑算法块中 `N=12` control 的增长趋势：

```text
F_sim(N) = T_simulation(N) / T_simulation(12)
F_theory(N) = T_theory(N) / T_theory(12)
scaling_relative_error(N) = abs(F_theory(N) - F_sim(N)) / F_sim(N)
```

当 `scaling_relative_error <= 10%` 时，判定该 treatment 通过规模趋势标定。

#### 实验结果

`N=12` 列只显示绝对标定精度；`N=40` 和 `N=84` 单元格按照“绝对标定精度 / 规模趋势误差”展示。粗体绝对标定精度表示达到 90%，粗体趋势误差表示不超过 10%。

| 拓扑 | 算法 | N=12 标定精度 | N=40 标定精度 / 趋势误差 | N=84 标定精度 / 趋势误差 |
|---|---|---:|---:|---:|
| FullMesh | `ar_ring` | **96.87%** | **95.29%** / **1.63%** | **93.93%** / **3.03%** |
| FullMesh | `ar_nhr` | **97.16%** | **97.00%** / **0.17%** | **96.86%** / **0.30%** |
| FullMesh | `ar_rhd` | **94.16%** | **93.91%** / **0.26%** | **93.89%** / **0.29%** |
| Physical Ring | `ar_ring` | **96.87%** | **95.29%** / **1.63%** | **93.93%** / **3.03%** |
| Physical Ring | `ar_nhr` | 53.51% | 37.64% / 29.66% | 29.93% / 44.05% |
| Physical Ring | `ar_rhd` | 46.18% | 14.70% / 68.16% | 7.78% / 83.15% |
| nDFM | `ar_ring` | 56.01% | 49.40% / 11.80% | 47.96% / 14.37% |
| nDFM | `ar_nhr` | 61.68% | 50.93% / 17.42% | 48.68% / 21.07% |
| nDFM | `ar_rhd` | 82.37% | 75.04% / **8.90%** | 63.74% / 22.62% |
| Clos | `ar_ring` | 85.26% | 74.31% / 12.83% | 63.85% / 25.11% |
| Clos | `ar_nhr` | 55.86% | 53.43% / **4.34%** | 51.81% / **7.25%** |
| Clos | `ar_rhd` | 72.24% | 47.73% / 33.93% | 45.96% / 36.37% |
| Dragonfly | `ar_ring` | 45.19% | 45.32% / **0.28%** | 41.78% / **7.55%** |
| Dragonfly | `ar_nhr` | 32.11% | 28.68% / 10.68% | 27.94% / 13.01% |
| Dragonfly | `ar_rhd` | 64.88% | 22.76% / 64.92% | 21.01% / 67.62% |

| 统计维度 | 绝对标定通过 | 规模趋势通过 |
|---|---:|---:|
| FullMesh | 9/9 | 6/6 treatment |
| Physical Ring | 3/9 | 2/6 treatment |
| nDFM | 0/9 | 1/6 treatment |
| Clos | 0/9 | 2/6 treatment |
| Dragonfly | 0/9 | 2/6 treatment |
| 总体 | 12/45（26.67%） | 13/30 treatment（43.33%） |

45 个 case 均完成，没有当前失败、超时、未完成或理论下界异常。15 个拓扑算法块中，只有 6 个块在 `N=40` 和 `N=84` 两个 treatment 上都通过 10% 规模趋势误差标准。

#### 实验结论

- 整个规模实验没有达到 90% 的绝对标定目标：只有 `12/45` 个 case 通过，整体通过率为 `26.67%`。
- FullMesh 的三种算法在三个规模上全部通过；Physical Ring 只有 `ar_ring` 在三个规模上全部通过。这四个拓扑算法块也是唯一在所有规模上都达到绝对标定标准的组合。
- 规模趋势标定通过 `13/30` 个 treatment，说明公式能够描述部分组合的增长方向和比例，但不能覆盖整个实验矩阵。
- Clos `ar_nhr` 和 Dragonfly `ar_ring` 虽然绝对标定精度均低于 90%，但 `N=40`、`N=84` 的规模趋势误差均不超过 10%。这说明“绝对时间标定”与“规模增长趋势标定”是两个不同的评价维度。
- 各拓扑族在扩大 `N` 时改变的内部结构不同，因此跨拓扑差异反映的是通信规模与拓扑实现的联合变化，不能解释成单一的纯 `N` 因果效应。

实验依据：[实验计划](scratch/20260727-allreduce-topology-scale-n12-n40-n84/experiment-plan.md)、[结果分析](scratch/20260727-allreduce-topology-scale-n12-n40-n84/prediction-vs-actual-analysis.md)、[结果矩阵](scratch/20260727-allreduce-topology-scale-n12-n40-n84/prediction-vs-actual-matrix.csv)。

### 3.4 总体结论

当前理论界能力已经形成从实验设计、输入准备、运行前理论计算、用户执行选择、仿真运行、运行后标定到结果分析的完整闭环。公式实现以统一的 `N/S/B/L` 为输入，能够稳定计算 Ring、NHR 和 HD/RHD 的算法级理论下界，并通过结构化产物支持批量实验比较。

两组实验均未在完整矩阵上达到 90% 标定目标。数据量实验表明，增大每卡数据量通常能提高绝对标定精度；拓扑大小实验表明，公式只在部分拓扑算法组合上能够同时保持较高绝对标定精度和准确的规模增长趋势。后续理论模型改进需要以这些矩阵差距为依据，但任何具体开销或根因判断仍需要结合仿真 trace、日志和配置证据。
