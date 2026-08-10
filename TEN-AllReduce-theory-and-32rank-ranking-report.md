# TEN 计算 AllReduce 算法理论界与 32-Rank 排序验证汇报

本文根据以下材料整理：

- [TEN-phase-dag-algorithm-selection-design.md](TEN-phase-dag-algorithm-selection-design.md)
- [ten_phase_model.py](.codex/skills/openusim-theory-validate/scripts/ten_phase_model.py)
- [20260807-ten-32rank-ranking-validation](scratch/20260807-ten-32rank-ranking-validation/)

## 一、汇报结论

TEN 是一个把“集合通信算法计划”放到真实物理拓扑和离散时间轴上执行的确定性模型。它考虑：

- 算法的 phase、chunk、action 以及 phase 依赖；
- rank 到物理 host 的映射；
- routing_table.csv 中的固定路径，或者没有路由规则时的最少跳数路径；
- 每条物理链路的带宽、传播时延和容量槽；
- action 多跳转发中的链路争用、等待和中间节点 forwardDelay。

因此，TEN 输出的不是只由 N、消息大小和带宽决定的一个标量公式，而是一个拓扑感知的理论时间模型。当前实现适合回答“在固定路由、固定调度策略和固定模型假设下，哪个 AllReduce 算法更快”。它不是 UB 仿真绝对完成时间的精确替代，也不是对所有可能路由和调度方案的全局最优下界。

本次 32-rank 实验的主要结果是：

- 实验矩阵共 100 个 case：5 个拓扑、5 个算法、4 个 payload。
- 20 个“拓扑 × payload”比较 block 中，5 个完全匹配，14 个不完全匹配，1 个因为 case 被停止而无法完成严格比较。
- 在严格实测数据上，TEN 与仿真之间的算法两两排序一致率为 177/196 = 90.31%。
- 1ns 与 0.5ns 的 TEN 排序在 20 个 block 中全部稳定，说明本次排序结论不是由过粗时间量子导致的随机变化。
- ndfm4x8 在 4 个 payload 上都达到 10/10 的 block 内排序一致；Clos 在 64KB 上达到 10/10，但更大 payload 的一致性下降。
- ring32__ar_fullmesh__4MB 因仿真长时间没有任何 task 完成而被安全停止，严格结果保持 inconclusive；右删失分析只能作为补充敏感性结果。

## 二、TEN 中“理论界”的含义

### 2.1 从公式模型到拓扑模型

设计文档把一个 phase 的时间抽象为：

    T_phase = F(A, G, p, M, R, N, S)

其中：

| 符号 | 含义 |
|---|---|
| A | 当前算法生成的通信 actions |
| G | 物理拓扑，包括节点、链路、带宽和时延 |
| p | 当前 phase |
| M | rank 到物理节点的映射 |
| R | 路由策略和解析后的路径 |
| N | rank 数量 |
| S | 每个 rank 的 payload 大小 |

phase 之间按照依赖形成 DAG：

    start(p)  = max(finish(q) for q in dependencies(p)), 或 0
    finish(p) = start(p) + T_phase(p)
    T_total   = max(finish(p) for all phases p)

这里的关键是，T_phase 不是简单地把所有 action 的时间相加。没有共享链路的 actions 可以并行；共享同一条有向链路且 capacity_slots 已满的 actions 必须等待。因此一个 phase 的时间主要由依赖、链路争用、路径长度和最后完成的 action 共同决定。

### 2.2 TEN 的时间扩展结构

本节使用 TEN 的时间扩展图解释模型语义。当前 ten_phase_model.py 没有显式创建全部时间扩展图节点，而是使用事件队列、链路空闲时间和 action 状态进行等价的事件驱动计算。

设物理图为 G=(V,E)，TEN 为离散时间层上的图。时间层 t 是整数层，实际时间为 t * quantum。每个物理节点在每个时间层都有一个状态副本：

    (v, 0), (v, 1), (v, 2), ...

状态副本不仅表示数据所在的物理节点，还表示该时刻节点上各个 chunk 的 contributor 状态。一个 action 只有在 source 节点已经拥有所需 chunk 时，才能进入可调度状态。

TEN 中主要有三类时间关系：

1. 持久化边： (v,t) -> (v,t+1)
   
   表示 action 暂时留在当前节点，等待链路资源、下一跳或者中间节点处理。

2. 链路传输关系：
   
   表示 action 沿有向链路 u->v 传输，并在传输期间占用该链路资源。

3. 中间节点处理等待： 

       (v,t) -> (v,t+forward_steps(v))

   表示 action 到达中间节点后等待 forwardDelay。该等待不占用链路 capacity slot；最终目的节点不收取 forwardDelay。

对于路径上的第 i 跳，在 TEN 抽象中，action 被表示为一条跨越 d_i 个时间层的传输关系：

    (u,t) -> (v,t+d_i)

其中 d_i 由第 4.1 节中的链路带宽、latency、transfer bytes 和时间量子计算得到。这表示链路在该时间区间内持续被占用，并不表示数据跳过了中间节点或瞬间到达目的地。

一个 action 的物理路径可以表示为：

    source --link 0--> node 1 --link 1--> ... --link H-1--> destination

TEN 不把它拆成互不相关的 packet，而是保留同一个 action 的身份，在路径上按 hop 依次占用链路。上一跳完成后，action 必须先经过当前中间节点的 forwardDelay，再开始下一跳。这就是 action-level store-and-forward 模型。

例如，若 action A1 的路径为 H0-L0-S0-L1-H2，则时间推进可以表示为：

    (H0, t0)
       -- H0-L0，占用 d0 层 -->
    (L0, t0+d0)
       -- 等待 forwardDelay(L0)，占用 f0 层 -->
    (L0, t0+d0+f0)
       -- L0-S0，占用 d1 层 -->
    (S0, ...)

其中 d0、d1 是对应链路的 ten_steps，f0 是 L0 的 forward_steps。后续 hop 以相同方式继续。

可以把一次冲突直观看成下面的时间扩展过程：

    物理路径：
    A1: H0 - L0 - S0 - L1 - H2
    A2: H1 - L0 - S0 - L1 - H3

    A1: H0-L0，占用 [t0, t0+d0]
        到达 L0 后等待 forwardDelay(L0)
        L0-S0，占用 [t0+d0+f0, t0+d0+f0+d1]

    A2: H1-L0，占用 [t0, t0+d0]
        到达 L0 后也要求 L0-S0
        如果该链路已被 A1 占用，则在 L0 保持等待

在 t0，H0-L0 和 H1-L0 是不同的有向链路，可以同时占用；到达 L0 后，两条 action 都要求 L0-S0。默认 capacity_slots=1 时，同一条有向链路的传输区间不能重叠，所以只有一个 action 能先获得该链路，另一个 action 通过持久化状态等待。

所以，路由选择和时间调度是两个阶段：RoutePolicy 先决定 action 要走哪条固定路径，TenEvaluator 再决定这条路径上的每一跳何时占用链路。TEN 最终得到的是固定路由、固定 action 计划和固定调度策略下的模型完成时间，而不是允许任意换路和任意调度时的全局最优理论下界。

## 三、TEN 模型结构与计算流程

### 3.1 输入和中间对象

TEN 的主要数据流如下：

    topology.csv + node.csv
                 |
                 v
           TopologyModel
                 |
    routing_table.csv
                 |
                 v
            RoutePolicy
                 ^
                 |
    rank mapping -+---- algorithm source
                              |
                              v
                       CollectivePlan
                     /       |       \
                  chunks   phases   actions
                              |
                              v
                         TenEvaluator
                              |
                              v
                 total time / phase results / ranking

#### 算法运行流程

在上述数据流中，一个算法 case 的计算过程可以概括为：

1. 读取 case 输入，建立 TopologyModel，得到节点、双向有向链路、带宽、latency、forwardDelay 和 capacity_slots。
2. 建立 RankMapping，把逻辑 rank 映射到物理 host；同时建立 RoutePolicy，优先读取显式路由，没有适用规则时再解析最少跳数路径。
3. 调用对应算法源码生成按 phase 分组的逻辑通信三元组，表示每个 phase 中的发送 rank、接收 rank 和发送字节数。
4. 根据算法的 block size 创建 chunks，并把每个逻辑通信三元组转换为一个 TransferAction；再把 actions 按 phase 组成 PhasePlan，添加 phase 依赖并验证最终 AllReduce 状态。
5. TenEvaluator 为每个 action 映射物理源节点和目的节点，解析固定路径，计算每一跳的链路传输层数和中间节点等待层数。
6. 初始化每个 rank 的 chunk contributor 状态，然后按照 phase 依赖激活可执行 phase。当前时间层中，不同空闲链路上的 actions 可以并行启动；请求已占满链路的 actions 保持等待。
7. 传输事件完成后，action 沿固定路径继续下一跳，或者在最终目的地更新 contributor 状态。phase 的所有 actions 完成且后置条件满足后，记录 phase finish time。
8. 所有 phase 完成后，取最大 finish time 作为算法的 totalTime，并输出 phase 结果、理论汇总和算法排名。

因此，TEN 的运行不是“先算出一个公式结果再排序”，而是先把算法转换成可验证的逻辑计划，再把逻辑计划放入拓扑和时间资源模型中执行，最后从 phase-DAG 的完成时间得到算法排名。

对应对象的职责如下：

| 对象 | 主要字段和职责 |
|---|---|
| TopologyModel | 节点、双向展开后的有向链路、带宽、链路 latency、节点 forwardDelay、capacity_slots |
| RankMapping | 逻辑 rank 到物理节点的映射；本实验为 rank i -> host i |
| RoutePolicy | 先查显式路由；没有适用规则时使用最少跳数；相同跳数按物理 link ID 序列字典序选择 |
| Chunk | 稳定的 chunk ID、逻辑大小以及当前已知的 contributor 集合 |
| CollectivePlan | 算法 ID、N、每 rank payload、chunks、phases、依赖和初始/最终状态 |
| PhasePlan | phase ID、phase 类型、依赖的 phase、该 phase 中的 actions |
| TransferAction | source rank、destination rank、chunk IDs、transfer bytes 和操作类型 |
| PhaseRuntime / ActionRuntime | 运行时的路径、每跳时间、ready 层、start/finish 层、争用状态和完成状态 |

traffic.csv 中的一行 task 可以看作算法通信计划的一个逻辑动作投影，但它不等于一个 packet。TEN 中的 TransferAction 也不是 packet：一个 action 可能经过多条物理链路，且在每一跳都保留同一个 action ID。

### 3.2 路由结构

当前 RoutePolicy 的优先级是：

1. routing_table.csv 中存在适用的显式路径时，优先使用该路径；
2. 没有适用规则时，搜索最少跳数路径；
3. 如果最少跳数路径不止一条，比较路径上的物理 link ID 序列，按字典序选择；
4. 不使用 multipath、ECMP 或 packet spray，也不会因为后续链路发生争用而临时换路。

所以，路由选择和时间调度是两个阶段：RoutePolicy 先决定 action 要走哪条路，TenEvaluator 再决定这条路上的每一跳何时占用链路。

### 3.3 算法计划

ten_phase_model.py 不根据算法名称重新发明一套通信模式，而是调用现有算法源代码生成逻辑通信三元组，再转换为 CollectivePlan。当前支持：

| 算法 | 计划特征 |
|---|---|
| ar_fullmesh | FullMesh 风格的 ReduceScatter 和 AllGather |
| ar_ring | N-1 个 ReduceScatter phase 加 N-1 个 AllGather phase |
| ar_rhd | 对非 2 的幂次规模使用 fold-in/fold-out，再执行递归结构 |
| ar_nhr | 约 log2(N) 级别的 ReduceScatter 和 AllGather |
| ar_nhr_oneshot | full-buffer reduce/broadcast 风格的 one-shot 计划 |

对每个有效的逻辑通信三元组，代码生成一个 TransferAction，不合并、不拆分、不去重。操作类型主要分为：

- REDUCE：把 source 的 contributor 集合合并到 destination；
- COPY：把已有 chunk 状态复制到目标；
- FORWARD：在多跳路径上继续转发 action。

phase 完成不只看所有链路动作是否结束，还要检查该 phase 的状态后置条件是否满足。对于 ReduceScatter 和 AllGather，最终状态中的 contributor 集合必须达到预期。

## 四、TEN 如何计算理论时间

### 4.1 单条链路的时间

对 action a 在链路 e 上的一跳，代码使用：

    raw_link_duration(e,a)
      = latency(e) + transfer_bytes(a) / bandwidth(e)

单位统一为 ns。然后按时间量子向上取整：

    ten_steps(e,a) = max(1, ceil(raw_link_duration(e,a) / quantum))
    modeled_duration(e,a) = ten_steps(e,a) * quantum

因此量化误差满足：

    0 <= modeled_duration - raw_link_duration < quantum

中间节点的 forwardDelay 同样按时间量子向上取整：

    forward_steps(v) = ceil(forwardDelay(v) / quantum)

源节点和最终目的节点不收取 forwardDelay，只有路径中的中间转发节点收取。forwardDelay 不占用链路 capacity slot，但会推迟 action 的下一跳。

一个便于理解的数值例子是 400Gbps、10ns 链路和 64KB action：

    400Gbps = 50,000,000,000 Byte/s
    64KB / bandwidth = 1310.72ns
    raw_link_duration = 10ns + 1310.72ns = 1320.72ns
    quantum = 1ns
    ten_steps = ceil(1320.72) = 1321

如果 Clos 路径为 H0-L0-S0-L1-H2，共 4 条链路，L0、S0、L1 三个中间交换节点各有 200ns forwardDelay，那么一条没有链路争用的 action 的模型路径时间约为：

    4 * 1321ns + 3 * 200ns = 5884ns

如果另一个 action 同时争用 L0-S0，则其中一个 action 必须在 TEN 的持久化状态中等待；等待时间会进入 action、phase 和最终 T_total。

### 4.2 Phase 内的调度

TenEvaluator 每次推进到一个离散时间层，主要执行以下步骤：

1. 激活依赖已经完成的 phase，并复制 phase 开始时的 contributor 状态；
2. 为 phase 中的 action 计算 payload、目标状态和 unlock_score；
3. 找出当前可以发送下一跳的 actions；
4. 按确定性的候选键排序：

       (-unlock_score, expected_remaining_layers, path_length, action_id)

   因此 unlock_score 越大越优先；如果相同，则优先预计剩余时间更短、路径跳数更少、action ID 更小的 action。
5. 按排序顺序逐个检查 action 下一跳的链路：
   
   - 如果 action 使用不同的空闲链路，或者同一条链路仍有空闲 capacity slot，则在当前时间层预留资源；因此多个没有资源冲突的 action 可以在同一时间层同时启动。
   - 如果多个 action 请求同一条已经没有空闲槽位的链路，则排在前面的 action 先预留资源，后面的 action 保持 ready 状态，等待该链路释放。
   - 检查和预留会持续进行，直到当前时间层没有更多 action 可以启动。候选键只决定资源冲突时的优先顺序，不会把使用不同链路的 action 强制串行化。
6. 链路传输完成后，若还没有到达目的地，加入中间节点 forwardDelay 后再安排下一跳；到达最终目的地时更新 contributor 状态；
7. 所有 action 完成且 phase 后置条件满足时，记录 phase finish time；
8. 所有 phase 完成后，取最大 finish time 作为算法的 T_total。

unlock_score 的含义是“这个 action 能为目标节点新增多少尚未拥有的 contributor”。它是一个调度优先级，不是带宽、链路容量或额外的时间项。两个 action 如果使用不同链路，可以在同一时间层并发；如果在同一条容量已满的链路上竞争，只有被选中的 action 先运行。

### 4.3 Phase 和算法总时间

代码记录每个 phase 的：

- readyTime；
- phaseTime；
- finishTime；
- actionCount；
- chunkCount；
- logicalBytes；
- criticalResourceCount。

算法总时间为所有 phase finish time 的最大值，并同时记录由 phase 依赖关系构成的 critical phase path。也就是说，TEN 计算的是“带有并行和等待的 DAG 完成时间”，不是所有 action 路径时间的简单累加。

### 4.4 当前四类理论输出

当前 ten_phase_model.py 保留四类主要输出：

| 输出文件 | 内容 |
|---|---|
| ten_phase_model_manifest.json | case 参数、路由策略、TEN 参数、调度策略以及每个算法对应的源码文件路径；当前不保存源码 hash |
| ten_theory_summary.json | 每个算法的总模型时间、状态、critical phase path 和失败信息 |
| ten_algorithm_ranking.csv | 算法总时间、rank、状态和失败信息 |
| ten_phase_results.csv | 每个 phase 的时间、action/chunk 数量、逻辑字节数和关键资源数量 |

## 五、32-Rank 排序验证实验

### 5.1 实验目的

实验目标不是拟合 UB 仿真的绝对完成时间，而是验证以下相对排序问题：

1. 在同一个拓扑和 payload 下，TEN 能否预测五种 AllReduce 算法的快慢顺序；
2. 不同拓扑是否会改变算法排序；
3. payload 从 64KB 增长到 4MB 时，排序是否保持稳定；
4. TEN 的 1ns 时间量子是否足以支持稳定的排序结论；
5. 在完整矩阵执行前，检查输入、路由、输出隔离和运行安全性。

比较单位是一个 topology × payload block。每个 block 有 5 个算法，因此共有 10 个无序算法对。一个 block 只有在 10/10 对都一致时才判定为 matched。

### 5.2 实验设置

| 项目 | 设置 |
|---|---|
| rank/host | 32/32 |
| communication domain | 1 个，大小为 32 |
| rank mapping | rank i -> host i |
| 算法 | ar_fullmesh、ar_ring、ar_nhr、ar_nhr_oneshot、ar_rhd |
| payload | 64KB、256KB、1MB、4MB，每 rank 计 |
| case 数量 | 5 topology × 5 algorithm × 4 payload = 100 |
| block 数量 | 5 topology × 4 payload = 20 |
| 主指标 | 同一 block 内的 pairwise ordering agreement |
| TEN 量子 | 主结果 1ns；收敛检查 0.5ns |
| TEN 链路容量 | capacity_slots=1 |
| TEN 转发 | action-level store-and-forward |
| TEN 缓冲 | 中间节点无限缓冲 |
| TEN 路由 | 固定 rank mapping 和固定单路径 |
| 仿真排序指标 | task_statistics.csv 中 max(taskCompletesTime(us)) |

固定的网络和 UB 运行参数包括：400Gbps 链路、10ns 链路传播时延、host forward/allocation 为 0ns、交换节点 forwardDelay 为 200ns、edge_count=1、phase_delay=0ns、priority=7、URMA_WRITE、on-demand transport、CBFC、SP、HASH、UseShortestPaths=true、UsePacketSpray=false、EnableRetrans=false。

拓扑输入检查结果如下：

| topology | 节点数 | 链路数 | host degree | 交换节点 forwardDelay |
|---|---:|---:|---:|---:|
| fullmesh32 | 32 | 496 | 31 | 0ns |
| ring32 | 32 | 32 | 2 | 0ns |
| ndfm4x8 | 32 | 160 | 10 | 0ns |
| clos8l4s | 44 | 64 | 1 | 200ns |
| dragonfly32 | 64 | 112 | 1 | 200ns |

dragonfly32 是本实验自定义的 Dragonfly-like realization，canonical_dragonfly=false，不应解释为标准 Dragonfly 拓扑。

### 5.3 执行和安全检查

- 100/100 个 case 通过 prepare-only 输入验证；
- 第一阶段 64KB canary 共 25 个 case，25/25 完成；
- 64KB checkpoint 中没有 Potential Deadlock、deadlock、重复 buffer full 或输出碰撞；
- TEN 1ns 与 0.5ns 在全部 20 个 block 中排序稳定；
- 最终仿真完成 99 个 case，1 个 case 被安全停止；
- 停止 case 为 ring32__ar_fullmesh__4MB，89.8597s 的日志期间没有任何 task 完成，且没有完整结果 CSV。

### 5.4 实验结果矩阵

下表中的 a < b 表示 a 的模型或实测完成时间小于 b，= 表示 TEN 的 totalTime 精确相等。对于未完成的 case，仿真实测排序仍列出其余已完成算法之间的相对顺序，并在括号中标明缺失算法；该 block 仍不能作为完整排序结论。matched pairs 是该 block 中排序一致的算法对数量。

| block | TEN 1ns 排序 | 仿真实测排序 | matched pairs | 状态 |
|---|---|---|---:|---|
| fullmesh32 / 64KB | ar_fullmesh &lt; ar_nhr=ar_rhd &lt; ar_ring &lt; ar_nhr_oneshot | ar_fullmesh &lt; ar_nhr &lt; ar_rhd &lt; ar_ring &lt; ar_nhr_oneshot | 9/10 | mismatched |
| ring32 / 64KB | ar_ring &lt; ar_nhr &lt; ar_fullmesh &lt; ar_rhd &lt; ar_nhr_oneshot | ar_ring &lt; ar_nhr &lt; ar_fullmesh &lt; ar_nhr_oneshot &lt; ar_rhd | 9/10 | mismatched |
| ndfm4x8 / 64KB | ar_fullmesh &lt; ar_rhd &lt; ar_nhr &lt; ar_ring &lt; ar_nhr_oneshot | ar_fullmesh &lt; ar_rhd &lt; ar_nhr &lt; ar_ring &lt; ar_nhr_oneshot | 10/10 | matched |
| clos8l4s / 64KB | ar_fullmesh &lt; ar_nhr &lt; ar_rhd &lt; ar_nhr_oneshot &lt; ar_ring | ar_fullmesh &lt; ar_nhr &lt; ar_rhd &lt; ar_nhr_oneshot &lt; ar_ring | 10/10 | matched |
| dragonfly32 / 64KB | ar_fullmesh &lt; ar_nhr &lt; ar_rhd &lt; ar_nhr_oneshot &lt; ar_ring | ar_fullmesh &lt; ar_rhd &lt; ar_nhr &lt; ar_nhr_oneshot &lt; ar_ring | 9/10 | mismatched |
| fullmesh32 / 256KB | ar_fullmesh &lt; ar_nhr=ar_rhd &lt; ar_ring &lt; ar_nhr_oneshot | ar_fullmesh &lt; ar_nhr &lt; ar_rhd &lt; ar_ring &lt; ar_nhr_oneshot | 9/10 | mismatched |
| ring32 / 256KB | ar_ring &lt; ar_nhr &lt; ar_fullmesh &lt; ar_rhd &lt; ar_nhr_oneshot | ar_ring &lt; ar_nhr &lt; ar_fullmesh &lt; ar_nhr_oneshot &lt; ar_rhd | 9/10 | mismatched |
| ndfm4x8 / 256KB | ar_fullmesh &lt; ar_rhd &lt; ar_nhr &lt; ar_ring &lt; ar_nhr_oneshot | ar_fullmesh &lt; ar_rhd &lt; ar_nhr &lt; ar_ring &lt; ar_nhr_oneshot | 10/10 | matched |
| clos8l4s / 256KB | ar_fullmesh &lt; ar_nhr &lt; ar_rhd &lt; ar_ring &lt; ar_nhr_oneshot | ar_nhr &lt; ar_fullmesh &lt; ar_rhd &lt; ar_nhr_oneshot &lt; ar_ring | 8/10 | mismatched |
| dragonfly32 / 256KB | ar_fullmesh &lt; ar_nhr &lt; ar_rhd &lt; ar_ring &lt; ar_nhr_oneshot | ar_fullmesh &lt; ar_nhr &lt; ar_rhd &lt; ar_nhr_oneshot &lt; ar_ring | 9/10 | mismatched |
| fullmesh32 / 1MB | ar_fullmesh &lt; ar_nhr=ar_rhd &lt; ar_ring &lt; ar_nhr_oneshot | ar_fullmesh &lt; ar_nhr &lt; ar_rhd &lt; ar_ring &lt; ar_nhr_oneshot | 9/10 | mismatched |
| ring32 / 1MB | ar_ring &lt; ar_nhr &lt; ar_fullmesh &lt; ar_rhd &lt; ar_nhr_oneshot | ar_ring &lt; ar_nhr &lt; ar_fullmesh &lt; ar_nhr_oneshot &lt; ar_rhd | 9/10 | mismatched |
| ndfm4x8 / 1MB | ar_fullmesh &lt; ar_rhd &lt; ar_nhr &lt; ar_ring &lt; ar_nhr_oneshot | ar_fullmesh &lt; ar_rhd &lt; ar_nhr &lt; ar_ring &lt; ar_nhr_oneshot | 10/10 | matched |
| clos8l4s / 1MB | ar_fullmesh &lt; ar_ring &lt; ar_nhr &lt; ar_rhd &lt; ar_nhr_oneshot | ar_nhr &lt; ar_ring &lt; ar_fullmesh &lt; ar_rhd &lt; ar_nhr_oneshot | 7/10 | mismatched |
| dragonfly32 / 1MB | ar_fullmesh &lt; ar_nhr &lt; ar_ring &lt; ar_rhd &lt; ar_nhr_oneshot | ar_fullmesh &lt; ar_nhr &lt; ar_rhd &lt; ar_ring &lt; ar_nhr_oneshot | 9/10 | mismatched |
| fullmesh32 / 4MB | ar_fullmesh &lt; ar_nhr=ar_rhd &lt; ar_ring &lt; ar_nhr_oneshot | ar_fullmesh &lt; ar_nhr &lt; ar_ring &lt; ar_rhd &lt; ar_nhr_oneshot | 8/10 | mismatched |
| ring32 / 4MB | ar_ring &lt; ar_nhr &lt; ar_fullmesh &lt; ar_rhd &lt; ar_nhr_oneshot | ar_ring &lt; ar_nhr &lt; ar_nhr_oneshot &lt; ar_rhd（ar_fullmesh 未完成） | 5/6 | inconclusive |
| ndfm4x8 / 4MB | ar_fullmesh &lt; ar_rhd &lt; ar_nhr &lt; ar_ring &lt; ar_nhr_oneshot | ar_fullmesh &lt; ar_rhd &lt; ar_nhr &lt; ar_ring &lt; ar_nhr_oneshot | 10/10 | matched |
| clos8l4s / 4MB | ar_ring &lt; ar_fullmesh &lt; ar_nhr &lt; ar_rhd &lt; ar_nhr_oneshot | ar_ring &lt; ar_nhr &lt; ar_fullmesh &lt; ar_rhd &lt; ar_nhr_oneshot | 9/10 | mismatched |
| dragonfly32 / 4MB | ar_fullmesh &lt; ar_ring &lt; ar_nhr &lt; ar_rhd &lt; ar_nhr_oneshot | ar_fullmesh &lt; ar_nhr &lt; ar_ring &lt; ar_rhd &lt; ar_nhr_oneshot | 9/10 | mismatched |

严格实测汇总：

| 项目 | 结果 |
|---|---:|
| matched block | 5/20 |
| mismatched block | 14/20 |
| inconclusive block | 1/20 |
| 可比较算法对 | 196 |
| 排序一致算法对 | 177 |
| 严格 pairwise agreement | 177/196 = 90.31% |

右删失敏感性分析把 ring32__ar_fullmesh__4MB 记为 T > 89.8597s，由此得到 179/200 = 89.50%。这个数字包含 4 个由下界推断的关系，不能替代严格实测的 177/196，也不能把停止 case 当成完整仿真结果。

## 六、实验分析

### 6.1 TEN 的排序能力

总体 90.31% 的严格 pairwise agreement 说明，在本次固定配置和五种拓扑上，TEN 已经能够较好地捕捉算法相对顺序。它尤其能够捕捉以下明显结构：

- fullmesh32 上 ar_fullmesh 始终最快；
- ring32 上 ar_ring 始终是 TEN 预测中最快；
- ar_nhr_oneshot 在多数受限互连拓扑上明显偏慢；
- ndfm4x8 上四种 payload 的完整排序都与仿真一致。

这说明拓扑、路径长度、链路共享和 phase 依赖已经对排名产生了正确的主导作用，而不是所有算法都被一个统一带宽公式简单估算。

### 6.2 主要不一致类型

第一类是 TEN 中出现精确 tie，而仿真把 tie 分开。最明显的是 fullmesh32 上 ar_nhr 和 ar_rhd：

    TEN: ar_nhr = ar_rhd
    仿真: ar_nhr < ar_rhd

在 64KB、256KB、1MB 和 4MB 中，这个关系都影响了 block 的严格匹配。TEN 使用 action、链路占用和 1ns 量化后的确定性模型；仿真还包含 packet、transport completion、队列以及协议处理等实现细节，所以相同模型时间不代表真实实现一定相同。

第二类是受限拓扑上的局部顺序变化。ring32 主要出现 ar_rhd 与 ar_nhr_oneshot 的相对顺序变化；dragonfly32 主要出现 ar_nhr、ar_rhd 和 ar_ring 的局部交换。对于 dragonfly32，还必须记住它是自定义 Dragonfly-like 拓扑，不能直接推广为标准 Dragonfly 的结论。

第三类是 Clos 在 payload 增大后的偏差扩大：

- 64KB：10/10；
- 256KB：8/10；
- 1MB：7/10；
- 4MB：9/10。

这说明在 200ns 交换节点处理时延之外，更大的数据量使协议、队列和具体仿真调度的影响更明显。这里应把它作为待用 trace 验证的假设，而不是仅凭排名矩阵就断言某一个 UB 模块是唯一原因。

### 6.3 时间量子收敛

20 个 topology × payload block 的 1ns 与 0.5ns 排序全部 stable。个别算法的数值时间在两个量子之间有 1ns 到百 ns 量级的变化，但没有改变任何 block 的算法关系。

因此，本次实验中可以认为：

- 1ns 量子足以支持当前排名结论；
- 排名差异不是由 1ns 向上取整造成的偶然换序；
- 后续如果扩展到更接近的算法对，仍应保留 0.5ns 或更细量子的收敛检查。

### 6.4 模型边界和结果解读

TEN 与 UB 仿真不是同一个模型。TEN 明确不包含：

- UB ACK 和 transport completion；
- packetization、MTU 和 packet 级流水；
- cut-through 和 byte-level pipeline；
- allocationDelay；
- ACK/CNP/PFC/CBFC 等控制反馈和拥塞动态。

仿真侧虽然关闭了 retransmission，并固定了 CBFC、SP、HASH 等参数，但仍然会表现出实际协议栈和队列行为。因此：

- TEN 的 totalTime 适合作为算法排序的理论预测；
- 仿真的 task completion time 适合作为排序验证指标；
- 两者绝对纳秒值不同并不自动说明 TEN 错误；
- 真正需要定位的是排序差异是否稳定、是否集中在某类拓扑或 payload，以及 trace 是否支持相应机制解释。

### 6.5 被停止的 case

ring32__ar_fullmesh__4MB 在观察到 89.8597s 仿真时间时仍没有任何 task 完成，因此被安全停止。严格矩阵将 ring32 / 4MB 标为 inconclusive，而不是强行判定 matched 或 mismatched。

这项处理保留了实验的科学边界：未知的完成时间就是未知值。右删失分析可以用下界和其他四个已完成算法比较，但它只能作为 sensitivity view，不能替代完整 case。

## 七、汇报结论与后续工作

本阶段可以对外汇报为：

1. TEN 已形成从算法 phase/action、固定路由、链路争用到 phase-DAG 总时间的完整理论计算链路。
2. 在 32-rank、5 拓扑、4 payload 的验证中，TEN 对算法相对排序达到 90.31% 的严格两两一致率，且 1ns/0.5ns 排序全部收敛。
3. ndfm4x8 是当前最稳定的验证对象；fullmesh、ring、dragonfly 的偏差主要是少数算法对的局部交换或 tie 解析；Clos 的偏差随 payload 变化，需要结合 trace 继续定位。
4. 当前证据支持把 TEN 用作仿真前的算法筛选和拓扑感知排序工具，但还不足以把 TEN 的 totalTime 直接当作 UB 的绝对性能预测。
5. 后续优先工作应是针对 fullmesh 的 ar_nhr/ar_rhd tie、ring 的 ar_rhd/ar_nhr_oneshot 交换，以及 Clos 大 payload 的排序变化提取 trace 证据；不要先用仿真结果反向拟合 TEN 参数。
