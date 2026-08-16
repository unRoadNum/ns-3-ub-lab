# TEN 计算 AllReduce 算法理论界与多规模排序验证汇报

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

补充的 256-rank 实验使用默认 UB 运行 profile：96/100 个 case 完成，4 个 case 超时；TEN 1ns、10ns、100ns 的严格 pairwise agreement 分别为 165/185 = 89.19%、166/185 = 89.73% 和 159/185 = 85.95%。

新增的两 Pod A7 实验使用 144 个 rank、一个覆盖全部 rank 的通信域和 28 个平面，共运行 5 种算法 × 4 种 payload = 20 个 case。TEN 与单线程 UB 均完成 20/20 个 case，但严格 pairwise agreement 只有 13/40 = 32.50%。这一结果不是超时、缺失数据或 traffic schedule 不一致造成的；主要原因是 A7 暴露了大量等价平面和 L1-L2 并行链路，而 TEN 当前把每个源宿对固定到一条确定性路径，UB 则通过 TP 候选选择和交换机 HASH 分散流量。该实验明确给出了前两组“固定单路径”高一致率结论的适用边界。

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

比较单位是一个 topology × payload block。每个 block 有 5 个算法，因此共有 10 个无序算法对。一个 block 只有在 10/10 对都一致时才判定为 match。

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

下表中的 a < b 表示 a 的模型或实测完成时间小于 b，= 表示 TEN 的 totalTime 精确相等。TEN 两列中的 1ns 和 0.5ns 表示对应的 time_quantum，三列完成时间统一以 us 展示；TEN 原始 totalTime 以 ns 记录，按 1000ns = 1us 换算。仿真实测值取 `task_statistics.csv` 的 `max(taskCompletesTime(us))`。对于未完成的 case，仿真实测排序仍列出其余已完成算法之间的相对顺序，并标明缺失算法；该 block 仍不能作为完整排序结论。matched pairs 是该 block 中排序一致的算法对数量。

| block | TEN 1ns 排序（完成时间，us） | TEN 0.5ns 排序（完成时间，us） | 仿真实测排序（完成时间，us） | matched pairs | 状态（match/mismatch；不完整 block 为 inconclusive） |
|---|---|---|---|---:|---|
| fullmesh32 / 64KB | ar_fullmesh (0.102 us) &lt; ar_nhr (2.642 us)=ar_rhd (2.642 us) &lt; ar_ring (3.162 us) &lt; ar_nhr_oneshot (13.21 us) | ar_fullmesh (0.102 us) &lt; ar_nhr (2.641 us)=ar_rhd (2.641 us) &lt; ar_ring (3.162 us) &lt; ar_nhr_oneshot (13.21 us) | ar_fullmesh (0.13192 us) &lt; ar_nhr (2.81888 us) &lt; ar_rhd (2.83872 us) &lt; ar_ring (4.12672 us) &lt; ar_nhr_oneshot (13.585 us) | 9/10 | mismatch |
| ring32 / 64KB | ar_ring (3.162 us) &lt; ar_nhr (7.18 us) &lt; ar_fullmesh (13.872 us) &lt; ar_rhd (28.582 us) &lt; ar_nhr_oneshot (81.902 us) | ar_ring (3.162 us) &lt; ar_nhr (7.179 us) &lt; ar_fullmesh (13.872 us) &lt; ar_rhd (28.566 us) &lt; ar_nhr_oneshot (81.902 us) | ar_ring (4.12672 us) &lt; ar_nhr (7.99232 us) &lt; ar_fullmesh (12.63746 us) &lt; ar_nhr_oneshot (19.05308 us) &lt; ar_rhd (29.723 us) | 9/10 | mismatch |
| ndfm4x8 / 64KB | ar_fullmesh (1.428 us) &lt; ar_rhd (2.642 us) &lt; ar_nhr (4.998 us) &lt; ar_ring (6.324 us) &lt; ar_nhr_oneshot (13.21 us) | ar_fullmesh (1.428 us) &lt; ar_rhd (2.641 us) &lt; ar_nhr (4.996 us) &lt; ar_ring (6.324 us) &lt; ar_nhr_oneshot (13.21 us) | ar_fullmesh (1.0351 us) &lt; ar_rhd (2.83872 us) &lt; ar_nhr (5.23358 us) &lt; ar_ring (8.10092 us) &lt; ar_nhr_oneshot (13.585 us) | 10/10 | match |
| clos8l4s / 64KB | ar_fullmesh (15.582 us) &lt; ar_nhr (19.146 us) &lt; ar_rhd (21.464 us) &lt; ar_nhr_oneshot (46.672 us) &lt; ar_ring (49.848 us) | ar_fullmesh (15.582 us) &lt; ar_nhr (19.142 us) &lt; ar_rhd (21.457 us) &lt; ar_nhr_oneshot (46.672 us) &lt; ar_ring (49.848 us) | ar_fullmesh (12.62418 us) &lt; ar_nhr (20.16956 us) &lt; ar_rhd (20.86592 us) &lt; ar_nhr_oneshot (24.70128 us) &lt; ar_ring (90.44932 us) | 10/10 | match |
| dragonfly32 / 64KB | ar_fullmesh (6.7 us) &lt; ar_nhr (22.468 us) &lt; ar_rhd (23.402 us) &lt; ar_nhr_oneshot (61.882 us) &lt; ar_ring (65.41 us) | ar_fullmesh (6.7 us) &lt; ar_nhr (22.463 us) &lt; ar_rhd (23.395 us) &lt; ar_nhr_oneshot (61.882 us) &lt; ar_ring (65.41 us) | ar_fullmesh (7.22512 us) &lt; ar_rhd (24.00444 us) &lt; ar_nhr (24.57518 us) &lt; ar_nhr_oneshot (29.7494 us) &lt; ar_ring (119.22352 us) | 9/10 | mismatch |
| fullmesh32 / 256KB | ar_fullmesh (0.348 us) &lt; ar_nhr (10.262 us)=ar_rhd (10.262 us) &lt; ar_ring (10.788 us) &lt; ar_nhr_oneshot (52.53 us) | ar_fullmesh (0.348 us) &lt; ar_nhr (10.26 us)=ar_rhd (10.26 us) &lt; ar_ring (10.788 us) &lt; ar_nhr_oneshot (52.53 us) | ar_fullmesh (0.3808 us) &lt; ar_nhr (10.58344 us) &lt; ar_rhd (10.71072 us) &lt; ar_ring (11.8428 us) &lt; ar_nhr_oneshot (53.6926 us) | 9/10 | mismatch |
| ring32 / 256KB | ar_ring (10.788 us) &lt; ar_nhr (26.852 us) &lt; ar_fullmesh (47.328 us) &lt; ar_rhd (112.388 us) &lt; ar_nhr_oneshot (325.686 us) | ar_ring (10.788 us) &lt; ar_nhr (26.847 us) &lt; ar_fullmesh (47.328 us) &lt; ar_rhd (112.368 us) &lt; ar_nhr_oneshot (325.686 us) | ar_ring (11.8428 us) &lt; ar_nhr (27.6792 us) &lt; ar_fullmesh (46.82722 us) &lt; ar_nhr_oneshot (59.1582 us) &lt; ar_rhd (116.50552 us) | 9/10 | mismatch |
| ndfm4x8 / 256KB | ar_fullmesh (4.872 us) &lt; ar_rhd (10.262 us) &lt; ar_nhr (19.5 us) &lt; ar_ring (21.576 us) &lt; ar_nhr_oneshot (52.53 us) | ar_fullmesh (4.872 us) &lt; ar_rhd (10.26 us) &lt; ar_nhr (19.496 us) &lt; ar_ring (21.576 us) &lt; ar_nhr_oneshot (52.53 us) | ar_fullmesh (3.12478 us) &lt; ar_rhd (10.71072 us) &lt; ar_nhr (20.02252 us) &lt; ar_ring (22.91228 us) &lt; ar_nhr_oneshot (53.6926 us) | 10/10 | match |
| clos8l4s / 256KB | ar_fullmesh (50.268 us) &lt; ar_nhr (56.758 us) &lt; ar_rhd (71.114 us) &lt; ar_ring (80.352 us) &lt; ar_nhr_oneshot (172.496 us) | ar_fullmesh (50.268 us) &lt; ar_nhr (56.747 us) &lt; ar_rhd (71.1 us) &lt; ar_ring (80.352 us) &lt; ar_nhr_oneshot (172.496 us) | ar_nhr (35.54036 us) &lt; ar_fullmesh (41.56212 us) &lt; ar_rhd (49.81404 us) &lt; ar_nhr_oneshot (64.80144 us) &lt; ar_ring (105.78636 us) | 8/10 | mismatch |
| dragonfly32 / 256KB | ar_fullmesh (19 us) &lt; ar_nhr (64.011 us) &lt; ar_rhd (72.806 us) &lt; ar_ring (103.54 us) &lt; ar_nhr_oneshot (227.026 us) | ar_fullmesh (19 us) &lt; ar_nhr (64 us) &lt; ar_rhd (72.793 us) &lt; ar_ring (103.54 us) &lt; ar_nhr_oneshot (227.026 us) | ar_fullmesh (16.28216 us) &lt; ar_nhr (42.14248 us) &lt; ar_rhd (51.3582 us) &lt; ar_nhr_oneshot (69.84956 us) &lt; ar_ring (137.17536 us) | 9/10 | mismatch |
| fullmesh32 / 1MB | ar_fullmesh (1.332 us) &lt; ar_nhr (40.736 us)=ar_rhd (40.736 us) &lt; ar_ring (41.292 us) &lt; ar_nhr_oneshot (209.82 us) | ar_fullmesh (1.331 us) &lt; ar_nhr (40.734 us)=ar_rhd (40.734 us) &lt; ar_ring (41.261 us) &lt; ar_nhr_oneshot (209.82 us) | ar_fullmesh (1.39744 us) &lt; ar_nhr (41.67768 us) &lt; ar_rhd (42.25144 us) &lt; ar_ring (42.89736 us) &lt; ar_nhr_oneshot (214.123 us) | 9/10 | mismatch |
| ring32 / 1MB | ar_ring (41.292 us) &lt; ar_nhr (105.508 us) &lt; ar_fullmesh (181.152 us) &lt; ar_rhd (447.592 us) &lt; ar_nhr_oneshot (1300.884 us) | ar_ring (41.261 us) &lt; ar_nhr (105.488 us) &lt; ar_fullmesh (181.016 us) &lt; ar_rhd (447.587 us) &lt; ar_nhr_oneshot (1300.884 us) | ar_ring (42.89736 us) &lt; ar_nhr (108.096 us) &lt; ar_fullmesh (185.05896 us) &lt; ar_nhr_oneshot (219.5886 us) &lt; ar_rhd (463.91752 us) | 9/10 | mismatch |
| ndfm4x8 / 1MB | ar_fullmesh (18.648 us) &lt; ar_rhd (40.736 us) &lt; ar_nhr (77.498 us) &lt; ar_ring (82.584 us) &lt; ar_nhr_oneshot (209.82 us) | ar_fullmesh (18.634 us) &lt; ar_rhd (40.734 us) &lt; ar_nhr (77.495 us) &lt; ar_ring (82.522 us) &lt; ar_nhr_oneshot (209.82 us) | ar_fullmesh (11.3458 us) &lt; ar_rhd (42.25144 us) &lt; ar_nhr (79.44448 us) &lt; ar_ring (85.0206 us) &lt; ar_nhr_oneshot (214.123 us) | 10/10 | match |
| clos8l4s / 1MB | ar_fullmesh (189.012 us) &lt; ar_ring (202.368 us) &lt; ar_nhr (207.164 us) &lt; ar_rhd (269.682 us) &lt; ar_nhr_oneshot (675.824 us) | ar_fullmesh (188.871 us) &lt; ar_ring (202.244 us) &lt; ar_nhr (207.15 us) &lt; ar_rhd (269.673 us) &lt; ar_nhr_oneshot (675.824 us) | ar_nhr (96.20302 us) &lt; ar_ring (137.3918 us) &lt; ar_fullmesh (155.164 us) &lt; ar_rhd (165.49036 us) &lt; ar_nhr_oneshot (225.23184 us) | 7/10 | mismatch |
| dragonfly32 / 1MB | ar_fullmesh (68.2 us) &lt; ar_nhr (230.145 us) &lt; ar_ring (256.06 us) &lt; ar_rhd (270.392 us) &lt; ar_nhr_oneshot (887.644 us) | ar_fullmesh (68.15 us) &lt; ar_nhr (230.132 us) &lt; ar_ring (255.905 us) &lt; ar_rhd (270.383 us) &lt; ar_nhr_oneshot (887.644 us) | ar_fullmesh (49.67794 us) &lt; ar_nhr (114.06146 us) &lt; ar_rhd (163.01056 us) &lt; ar_ring (191.36256 us) &lt; ar_nhr_oneshot (230.27996 us) | 9/10 | mismatch |
| fullmesh32 / 4MB | ar_fullmesh (5.264 us) &lt; ar_nhr (162.634 us)=ar_rhd (162.634 us) &lt; ar_ring (163.184 us) &lt; ar_nhr_oneshot (838.97 us) | ar_fullmesh (5.263 us) &lt; ar_nhr (162.632 us)=ar_rhd (162.632 us) &lt; ar_ring (163.153 us) &lt; ar_nhr_oneshot (838.965 us) | ar_fullmesh (5.4648 us) &lt; ar_nhr (166.06784 us) &lt; ar_ring (167.19168 us) &lt; ar_rhd (168.55784 us) &lt; ar_nhr_oneshot (855.8446 us) | 8/10 | mismatch |
| ring32 / 4MB | ar_ring (163.184 us) &lt; ar_nhr (420.076 us) &lt; ar_fullmesh (715.904 us) &lt; ar_rhd (1788.484 us) &lt; ar_nhr_oneshot (5201.614 us) | ar_ring (163.153 us) &lt; ar_nhr (420.059 us) &lt; ar_fullmesh (715.768 us) &lt; ar_rhd (1788.467 us) &lt; ar_nhr_oneshot (5201.583 us) | ar_ring (167.19168 us) &lt; ar_nhr (429.92784 us) &lt; ar_nhr_oneshot (861.3102 us) &lt; ar_rhd (1853.80848 us)（ar_fullmesh 未完成，时间不可用） | 5/6 | inconclusive |
| ndfm4x8 / 4MB | ar_fullmesh (73.696 us) &lt; ar_rhd (162.634 us) &lt; ar_nhr (309.498 us) &lt; ar_ring (326.368 us) &lt; ar_nhr_oneshot (838.97 us) | ar_fullmesh (73.682 us) &lt; ar_rhd (162.632 us) &lt; ar_nhr (309.495 us) &lt; ar_ring (326.306 us) &lt; ar_nhr_oneshot (838.965 us) | ar_fullmesh (43.9886 us) &lt; ar_rhd (168.55784 us) &lt; ar_nhr (316.73722 us) &lt; ar_ring (333.53396 us) &lt; ar_nhr_oneshot (855.8446 us) | 10/10 | match |
| clos8l4s / 4MB | ar_ring (689.936 us) &lt; ar_fullmesh (743.424 us) &lt; ar_nhr (808.786 us) &lt; ar_rhd (1063.988 us) &lt; ar_nhr_oneshot (2689.104 us) | ar_ring (689.812 us) &lt; ar_fullmesh (743.283 us) &lt; ar_nhr (808.775 us) &lt; ar_rhd (1063.979 us) &lt; ar_nhr_oneshot (2689.088 us) | ar_ring (263.47528 us) &lt; ar_nhr (339.06384 us) &lt; ar_fullmesh (621.09988 us) &lt; ar_rhd (631.87788 us) &lt; ar_nhr_oneshot (866.95344 us) | 9/10 | mismatch |
| dragonfly32 / 4MB | ar_fullmesh (264.8 us) &lt; ar_ring (865.52 us) &lt; ar_nhr (894.684 us) &lt; ar_rhd (1060.766 us) &lt; ar_nhr_oneshot (3530.074 us) | ar_fullmesh (264.75 us) &lt; ar_ring (865.365 us) &lt; ar_nhr (894.672 us) &lt; ar_rhd (1060.756 us) &lt; ar_nhr_oneshot (3530.053 us) | ar_fullmesh (180.42196 us) &lt; ar_nhr (403.13854 us) &lt; ar_ring (439.87512 us) &lt; ar_rhd (612.53352 us) &lt; ar_nhr_oneshot (872.00156 us) | 9/10 | mismatch |

严格实测汇总：

| 项目 | 结果 |
|---|---:|
| match block | 5/20 |
| mismatch block | 14/20 |
| inconclusive block | 1/20 |
| 可比较算法对 | 196 |
| 排序一致算法对 | 177 |
| 严格 pairwise agreement | 177/196 = 90.31% |

右删失敏感性分析把 ring32__ar_fullmesh__4MB 记为 T > 89.8597s，由此得到 179/200 = 89.50%。这个数字包含 4 个由下界推断的关系，不能替代严格实测的 177/196，也不能把停止 case 当成完整仿真结果。

### 5.5 工程墙钟时间

本节的 wallclock 只表示进程执行时间，不等同于 TEN 理论完成时间或 UB 的模拟完成时间。TEN 对每个 topology × payload block 分别记录 1ns 和 0.5ns 预测进程时间；一次 block 调用同时计算五种算法。UB 使用 `ub_run_wallclock_seconds`。TEN 的两个量子均有 20 个成功 block 记录；UB 有 99 个已完成 case，`ring32__ar_fullmesh__4MB` 未完成且没有有效 UB wallclock，不纳入数值汇总。构建和输入生成时间不计入，trace 解析时间也不计入 UB 仿真行。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 最小 | 最大 |
|---|---|---:|---:|---:|---:|---:|
| TEN 1ns | 20 个 topology × payload block；每次计算五种算法 | 20 | 8.821 s | 0.441 s | 0.316 s | 0.580 s |
| TEN 0.5ns | 20 个 topology × payload block；每次计算五种算法 | 20 | 8.883 s | 0.444 s | 0.325 s | 0.576 s |
| UB 仿真 | 99 个已完成 case；1 个未完成 | 99 | 475.506 s | 4.803 s | 0.306 s | 48.633 s |

按每个已完成 UB case 与其所属 block 的共享 TEN 调用计算，`UB/TEN` 比值的算术平均为：1ns `10.085x`、0.5ns `9.854x`；中位数分别为 `5.733x`、`5.797x`。由于一次 TEN block 调用同时产生五种算法的预测，这里是“单个 UB case / 整个 TEN block 调用”的工程成本参照，不是独立单算法调用的加速比。TEN 的 40 次调用均未启动 ns-3 仿真，且计时输出与冻结预测逐项一致。

## 六、256-Rank 排序验证实验

### 6.1 实验目的

本实验在 256 个 rank/host、固定拓扑和固定 payload 下，比较 TEN 对五种 AllReduce 算法的相对排序与 Unified Bus 仿真的实测排序。目标是验证算法两两排序是否一致，不把目标表述为 TEN 对绝对完成时间的精确预测。

比较单位仍为一个 topology × payload block。每个 block 有 5 个算法，理论上有 10 个无序算法对；timeout 或缺失完成时间的算法不会被伪造为慢结果，也不会人为打破 TEN 的 tie。

### 6.2 实验设置

| 项目 | 设置 |
|---|---|
| rank/host | 256/256 |
| communication domain | 1 个，大小为 256 |
| rank mapping | rank i -> host i |
| 算法 | ar_fullmesh、ar_ring、ar_nhr、ar_nhr_oneshot、ar_rhd |
| payload | 64KB、256KB、4MB、16MB，每 rank 计 |
| case 数量 | 5 topology × 5 algorithm × 4 payload = 100 |
| block 数量 | 5 topology × 4 payload = 20 |
| TEN 量子 | 主结果 1ns；敏感性结果 10ns、100ns |
| TEN 参数 | capacity_slots=1，action-store-and-forward，中间缓冲无限，确定性单路径，phase-DAG critical path |
| UB 运行 profile | 单线程 `mtp_threads=1`，`dependency_visibility_delay=0ns`，串行执行，`--no-build` |
| 主指标 | 同一 block 内的 pairwise ordering agreement |
| 仿真排序指标 | `task_statistics.csv` 中 `max(taskCompletesTime(us))` |

所有 case 统一使用 400Gbps 链路、10ns propagation delay、host forward/allocation 为 0ns、交换机/路由器 forwardDelay 为 200ns、edge_count=1、phase_delay=0ns、priority=7、URMA_WRITE、on-demand transport、CBFC、SP、HASH、UseShortestPaths=true、UsePacketSpray=false、EnableRetrans=false。TEN 不模拟 ACK、CNP、PFC、CBFC、重传和拥塞控制；本节采用上表中固定的 UB 运行 profile。

拓扑输入校验结果如下：

| topology | 节点数 | 链路数 | host degree | 交换机/路由器 | 结构摘要 |
|---|---:|---:|---:|---:|---|
| fullmesh256 | 256 | 32,640 | 255 | 0 | host 全互连 |
| ring256 | 256 | 256 | 2 | 0 | 256 节点环 |
| ndfm16x16 | 256 | 3,840 | 30 | 0 | 16×16 ND-FullMesh |
| clos32l8s | 296 | 512 | 1 | 32 leaf + 8 spine | 256 host、256 host-leaf、256 leaf-spine |
| dragonfly256-custom | 320 | 480 | 1 | 64 routers | 16 groups × 4 routers；256 host-router、96 local、128 global |

`dragonfly256-custom` 是 custom Dragonfly-like realization，`canonical_dragonfly=false`，不能将其表述为严格 canonical Dragonfly-256。所有路由均为预先生成的确定性单路径；不使用 ECMP、multipath、packet spray 或基于 HASH 的候选路径选择。

### 6.3 执行和安全检查

- 100/100 个 case 通过 prepare-only 输入验证；
- TEN 预测记录为 300 条（100 case × 1ns、10ns、100ns），预测先于 UB 仿真完成并冻结；
- UB 完成 96/100 个 case，4 个 case 为 timeout，无普通 failed case；
- timeout case 为 `ring256__ar_fullmesh__4MB`、`ring256__ar_fullmesh__16MB`、`ring256__ar_nhr__16MB` 和 `dragonfly256-custom__ar_fullmesh__16MB`；
- 受 timeout 影响的 block 为 ring256/4MB、ring256/16MB 和 dragonfly256-custom/16MB，共 3/20 个 block 不完整；
- 最终证据只保留 TaskTrace；`task_statistics.csv` 和 `throughput.csv` 作为解析摘要保留；
- timeout case 没有被写入伪造的 UB 完成时间，涉及缺失算法的 pair 标记为不可比较。

### 6.4 实验结果矩阵

下表中的 `a < b` 表示完成时间更小，`=` 表示精确 tie。三列 TEN 时间均由 `ten_predicted_completion_time_ns` 换算为 us；UB 实测值取 `task_statistics.csv` 的 `max(taskCompletesTime(us))`。matched pairs 列按 `1ns; 10ns; 100ns` 顺序记录。完整 block 的状态按 TEN 1ns 主结果与 UB 的 10 个 pairwise 比较确定：10/10 为 match，否则为 mismatch；timeout 或缺失算法为 inconclusive。对于不完整 block，只列出已完成算法的实测排序并标明缺失算法；该 block 不作为完整排序结论。

| block | TEN 1ns 排序（完成时间，us） | TEN 10ns 排序（完成时间，us） | TEN 100ns 排序（完成时间，us） | UB 实测排序（完成时间，us） | matched pairs（1/10/100ns） | 状态（match/mismatch；不完整 block 为 inconclusive） |
|---|---|---|---|---|---|---|
| fullmesh256 / 64KB | ar_fullmesh (0.032 us) < ar_nhr = ar_rhd (2.778 us) < ar_ring (8.16 us) < ar_nhr_oneshot (21.136 us) | ar_fullmesh (0.04 us) < ar_nhr = ar_rhd (2.88 us) < ar_ring (10.2 us) < ar_nhr_oneshot (21.28 us) | ar_fullmesh (0.2 us) < ar_nhr = ar_rhd (3.6 us) < ar_nhr_oneshot (22.4 us) < ar_ring (51 us) | ar_fullmesh (0.06024 us) < ar_nhr (3.03684 us) < ar_rhd (3.05668 us) < ar_ring (15.6762 us) < ar_nhr_oneshot (21.736 us) | 9/10; 9/10; 8/10 | mismatch |
| ring256 / 64KB | ar_ring (8.16 us) < ar_nhr (15.948 us) < ar_rhd (229.02 us) < ar_fullmesh (264.192 us) < ar_nhr_oneshot (673.71 us) | ar_ring (10.2 us) < ar_nhr (19.18 us) < ar_rhd (231.2 us) < ar_fullmesh (330.24 us) < ar_nhr_oneshot (678.3 us) | ar_ring (51 us) < ar_nhr (54.2 us) < ar_rhd (249.4 us) < ar_nhr_oneshot (714 us) < ar_fullmesh (1651.2 us) | ar_ring (15.6762 us) < ar_nhr (22.3069 us) < ar_nhr_oneshot (73.6443 us) < ar_fullmesh (173.954 us) < ar_rhd (238.304 us) | 7/10; 7/10; 8/10 | mismatch |
| ndfm16x16 / 64KB | ar_fullmesh (1.44 us) < ar_rhd (2.778 us) < ar_nhr (5.318 us) < ar_ring (16.32 us) < ar_nhr_oneshot (21.136 us) | ar_fullmesh (1.8 us) < ar_rhd (2.88 us) < ar_nhr (5.46 us) < ar_ring (20.4 us) < ar_nhr_oneshot (21.28 us) | ar_rhd (3.6 us) < ar_nhr (6.4 us) < ar_fullmesh (9 us) < ar_nhr_oneshot (22.4 us) < ar_ring (102 us) | ar_fullmesh (0.72078 us) < ar_rhd (3.05668 us) < ar_nhr (5.66076 us) < ar_nhr_oneshot (21.736 us) < ar_ring (30.0888 us) | 9/10; 9/10; 8/10 | mismatch |
| clos32l8s / 64KB | ar_nhr (25.386 us) < ar_rhd (36.534 us) < ar_fullmesh (72.176 us) < ar_nhr_oneshot (75.892 us) < ar_ring (338.64 us) | ar_nhr (26.38 us) < ar_rhd (37.26 us) < ar_nhr_oneshot (76.36 us) < ar_fullmesh (89.92 us) < ar_ring (346.8 us) | ar_nhr (33 us) < ar_rhd (41.4 us) < ar_nhr_oneshot (80 us) < ar_fullmesh (444.8 us) < ar_ring (510 us) | ar_nhr (29.7944 us) < ar_rhd (38.6889 us) < ar_nhr_oneshot (39.9268 us) < ar_fullmesh (40.8339 us) < ar_ring (670.914 us) | 9/10; 10/10; 10/10 | mismatch |
| dragonfly256-custom / 64KB | ar_nhr (33.786 us) < ar_fullmesh (36.512 us) < ar_rhd (41.86 us) < ar_nhr_oneshot (86.86 us) < ar_ring (448.8 us) | ar_nhr (35.2 us) < ar_rhd (42.82 us) < ar_fullmesh (45.24 us) < ar_nhr_oneshot (87.4 us) < ar_ring (459 us) | ar_nhr (44.1 us) < ar_rhd (47.4 us) < ar_nhr_oneshot (91.6 us) < ar_fullmesh (219.8 us) < ar_ring (663 us) | ar_fullmesh (23.5484 us) < ar_nhr (38.8466 us) < ar_rhd (43.3743 us) < ar_nhr_oneshot (48.9498 us) < ar_ring (889.327 us) | 9/10; 8/10; 7/10 | mismatch |
| fullmesh256 / 256KB | ar_fullmesh (0.062 us) < ar_nhr = ar_rhd (10.61 us) < ar_ring (15.81 us) < ar_nhr_oneshot (84.048 us) | ar_fullmesh (0.08 us) < ar_nhr = ar_rhd (10.72 us) < ar_ring (20.4 us) < ar_nhr_oneshot (84.16 us) | ar_fullmesh (0.2 us) < ar_nhr = ar_rhd (11.4 us) < ar_ring (51 us) < ar_nhr_oneshot (84.8 us) | ar_fullmesh (0.09096 us) < ar_nhr (11.0164 us) < ar_rhd (11.1437 us) < ar_ring (23.5098 us) < ar_nhr_oneshot (85.9082 us) | 9/10; 9/10; 9/10 | mismatch |
| ring256 / 256KB | ar_ring (15.81 us) < ar_nhr (47.204 us) < ar_fullmesh (511.872 us) < ar_rhd (900.106 us) < ar_nhr_oneshot (2679.03 us) | ar_ring (20.4 us) < ar_nhr (51.48 us) < ar_fullmesh (660.48 us) < ar_rhd (903.84 us) < ar_nhr_oneshot (2682.6 us) | ar_ring (51 us) < ar_nhr (74.2 us) < ar_rhd (932.6 us) < ar_fullmesh (1651.2 us) < ar_nhr_oneshot (2703 us) | ar_ring (23.5098 us) < ar_nhr (53.7215 us) < ar_nhr_oneshot (137.794 us) < ar_fullmesh (427.614 us) < ar_rhd (932.193 us) | 8/10; 8/10; 7/10 | mismatch |
| ndfm16x16 / 256KB | ar_fullmesh (2.79 us) < ar_rhd (10.61 us) < ar_nhr (20.524 us) < ar_ring (31.62 us) < ar_nhr_oneshot (84.048 us) | ar_fullmesh (3.6 us) < ar_rhd (10.72 us) < ar_nhr (20.68 us) < ar_ring (40.8 us) < ar_nhr_oneshot (84.16 us) | ar_fullmesh (9 us) < ar_rhd (11.4 us) < ar_nhr (21.8 us) < ar_nhr_oneshot (84.8 us) < ar_ring (102 us) | ar_fullmesh (1.68924 us) < ar_rhd (11.1437 us) < ar_nhr (21.1366 us) < ar_ring (45.756 us) < ar_nhr_oneshot (85.9082 us) | 10/10; 10/10; 9/10 | match |
| clos32l8s / 256KB | ar_nhr (68.282 us) < ar_rhd (120.778 us) < ar_fullmesh (138.716 us) < ar_nhr_oneshot (280.356 us) < ar_ring (369.24 us) | ar_nhr (69.24 us) < ar_rhd (121.52 us) < ar_fullmesh (178.64 us) < ar_nhr_oneshot (280.72 us) < ar_ring (387.6 us) | ar_nhr (74.8 us) < ar_rhd (127.2 us) < ar_nhr_oneshot (282.8 us) < ar_fullmesh (444.8 us) < ar_ring (510 us) | ar_nhr (50.5776 us) < ar_rhd (101.545 us) < ar_fullmesh (102.029 us) < ar_nhr_oneshot (104.087 us) < ar_ring (702.248 us) | 10/10; 10/10; 9/10 | match |
| dragonfly256-custom / 256KB | ar_fullmesh (69.242 us) < ar_nhr (92.6 us) < ar_rhd (138.646 us) < ar_nhr_oneshot (322.78 us) < ar_ring (487.05 us) | ar_fullmesh (88.88 us) < ar_nhr (93.81 us) < ar_rhd (139.5 us) < ar_nhr_oneshot (323.2 us) < ar_ring (510 us) | ar_nhr (101.2 us) < ar_rhd (146.6 us) < ar_fullmesh (219.8 us) < ar_nhr_oneshot (325.6 us) < ar_ring (663 us) | ar_fullmesh (56.8042 us) < ar_nhr (76.1142 us) < ar_rhd (118.016 us) < ar_nhr_oneshot (137.149 us) < ar_ring (928.495 us) | 10/10; 10/10; 8/10 | match |
| fullmesh256 / 4MB | ar_fullmesh (0.676 us) < ar_nhr = ar_rhd (167.284 us) < ar_ring (172.38 us) < ar_nhr_oneshot (1342.35 us) | ar_fullmesh (0.68 us) < ar_nhr = ar_rhd (167.38 us) < ar_ring (173.4 us) < ar_nhr_oneshot (1342.4 us) | ar_fullmesh (0.8 us) < ar_nhr = ar_rhd (168 us) < ar_ring (204 us) < ar_nhr_oneshot (1342.4 us) | ar_fullmesh (0.71968 us) < ar_nhr (170.812 us) < ar_rhd (173.424 us) < ar_ring (182.586 us) < ar_nhr_oneshot (1369.35 us) | 9/10; 9/10; 9/10 | mismatch |
| ring256 / 4MB | ar_ring (172.38 us) < ar_nhr (676.396 us) < ar_fullmesh (5581.06 us) < ar_rhd (14321.8 us) < ar_nhr_oneshot (42787.5 us) | ar_ring (173.4 us) < ar_nhr (678.44 us) < ar_fullmesh (5614.08 us) < ar_rhd (14325 us) < ar_nhr_oneshot (42789 us) | ar_ring (204 us) < ar_nhr (704.8 us) < ar_fullmesh (6604.8 us) < ar_rhd (14339.6 us) < ar_nhr_oneshot (42789 us) | ar_ring (182.586 us) < ar_nhr (691.999 us) < ar_nhr_oneshot (1421.22 us) < ar_rhd (14844.6 us) **(missing: ar_fullmesh)** | 5/6; 5/6; 5/6 | inconclusive |
| ndfm16x16 / 4MB | ar_fullmesh (30.42 us) < ar_rhd (167.284 us) < ar_nhr (324.654 us) < ar_ring (344.76 us) < ar_nhr_oneshot (1342.35 us) | ar_fullmesh (30.6 us) < ar_rhd (167.38 us) < ar_nhr (324.8 us) < ar_ring (346.8 us) < ar_nhr_oneshot (1342.4 us) | ar_fullmesh (36 us) < ar_rhd (168 us) < ar_nhr (325.6 us) < ar_ring (408 us) < ar_nhr_oneshot (1342.4 us) | ar_fullmesh (23.5587 us) < ar_rhd (173.424 us) < ar_nhr (332.04 us) < ar_ring (358.791 us) < ar_nhr_oneshot (1369.35 us) | 10/10; 10/10; 10/10 | match |
| clos32l8s / 4MB | ar_nhr (926.616 us) < ar_ring (995.52 us) < ar_fullmesh (1500.57 us) < ar_rhd (1805.47 us) < ar_nhr_oneshot (4369.84 us) | ar_nhr (927.46 us) < ar_ring (999.6 us) < ar_fullmesh (1509.44 us) < ar_rhd (1806.26 us) < ar_nhr_oneshot (4370 us) | ar_nhr (933.6 us) < ar_ring (1122 us) < ar_fullmesh (1775.6 us) < ar_rhd (1810.2 us) < ar_nhr_oneshot (4370 us) | ar_nhr (450.814 us) < ar_ring (955.347 us) < ar_rhd (1363.86 us) < ar_nhr_oneshot (1387.53 us) < ar_fullmesh (1403.98 us) | 8/10; 8/10; 8/10 | mismatch |
| dragonfly256-custom / 4MB | ar_fullmesh (739.116 us) < ar_ring (1269.9 us) < ar_nhr (1273.7 us) < ar_rhd (2074 us) < ar_nhr_oneshot (5041.42 us) | ar_fullmesh (743.48 us) < ar_nhr (1274.99 us) < ar_ring (1275 us) < ar_rhd (2074.98 us) < ar_nhr_oneshot (5041.6 us) | ar_fullmesh (874.4 us) < ar_nhr (1284 us) < ar_ring (1428 us) < ar_rhd (2079.6 us) < ar_nhr_oneshot (5041.6 us) | ar_nhr (812.939 us) < ar_fullmesh (835.099 us) < ar_ring (1212.9 us) < ar_rhd (1646.48 us) < ar_nhr_oneshot (1901.65 us) | 8/10; 9/10; 9/10 | mismatch |
| fullmesh256 / 16MB | ar_fullmesh (2.642 us) < ar_nhr = ar_rhd (668.636 us) < ar_ring (673.71 us) < ar_nhr_oneshot (5368.88 us) | ar_fullmesh (2.66 us) < ar_nhr = ar_rhd (668.74 us) < ar_ring (678.3 us) < ar_nhr_oneshot (5368.96 us) | ar_fullmesh (2.8 us) < ar_nhr = ar_rhd (669.2 us) < ar_ring (714 us) < ar_nhr_oneshot (5369.6 us) | ar_fullmesh (2.75296 us) < ar_nhr (682.21 us) < ar_rhd (693.037 us) < ar_ring (693.475 us) < ar_nhr_oneshot (5476.37 us) | 9/10; 9/10; 9/10 | mismatch |
| ring256 / 16MB | ar_ring (673.71 us) < ar_nhr (2689.63 us) < ar_fullmesh (21812.4 us) < ar_rhd (57270.9 us) < ar_nhr_oneshot (171133 us) | ar_ring (678.3 us) < ar_nhr (2693.74 us) < ar_fullmesh (21961 us) < ar_rhd (57273.9 us) < ar_nhr_oneshot (171136 us) | ar_ring (714 us) < ar_nhr (2722.4 us) < ar_fullmesh (23116.8 us) < ar_rhd (57280 us) < ar_nhr_oneshot (171156 us) | ar_ring (693.475 us) < ar_nhr_oneshot (5528.23 us) < ar_rhd (59362.2 us) **(missing: ar_fullmesh, ar_nhr)** | 2/3; 2/3; 2/3 | inconclusive |
| ndfm16x16 / 16MB | ar_fullmesh (118.89 us) < ar_rhd (668.636 us) < ar_nhr (1297.87 us) < ar_ring (1347.42 us) < ar_nhr_oneshot (5368.88 us) | ar_fullmesh (119.7 us) < ar_rhd (668.74 us) < ar_nhr (1298.02 us) < ar_ring (1356.6 us) < ar_nhr_oneshot (5368.96 us) | ar_fullmesh (126 us) < ar_rhd (669.2 us) < ar_nhr (1298.6 us) < ar_ring (1428 us) < ar_nhr_oneshot (5369.6 us) | ar_fullmesh (86.5824 us) < ar_rhd (693.037 us) < ar_nhr (1325.41 us) < ar_ring (1380.57 us) < ar_nhr_oneshot (5476.37 us) | 10/10; 10/10; 10/10 | match |
| clos32l8s / 16MB | ar_ring (3000.84 us) < ar_nhr (3673.24 us) < ar_fullmesh (5861.16 us) < ar_rhd (7196.49 us) < ar_nhr_oneshot (17456.1 us) | ar_ring (3019.2 us) < ar_nhr (3674.2 us) < ar_fullmesh (5901.08 us) < ar_rhd (7197.2 us) < ar_nhr_oneshot (17456.3 us) | ar_ring (3162 us) < ar_nhr (3678.8 us) < ar_fullmesh (6211.6 us) < ar_rhd (7199.2 us) < ar_nhr_oneshot (17458.4 us) | ar_ring (1475.87 us) < ar_nhr (1735.16 us) < ar_rhd (5419.65 us) < ar_nhr_oneshot (5494.55 us) < ar_fullmesh (5884.92 us) | 8/10; 8/10; 8/10 | mismatch |
| dragonfly256-custom / 16MB | ar_fullmesh (2884.02 us) < ar_ring (3776.55 us) < ar_nhr (5052.52 us) < ar_rhd (8267.2 us) < ar_nhr_oneshot (20140.9 us) | ar_fullmesh (2903.66 us) < ar_ring (3799.5 us) < ar_nhr (5053.84 us) < ar_rhd (8268.18 us) < ar_nhr_oneshot (20141.2 us) | ar_fullmesh (3056.4 us) < ar_ring (3978 us) < ar_nhr (5059.7 us) < ar_rhd (8271.4 us) < ar_nhr_oneshot (20143.6 us) | ar_ring (2234.69 us) < ar_nhr (3221.61 us) < ar_rhd (6720.83 us) < ar_nhr_oneshot (7548.79 us) **(missing: ar_fullmesh)** | 6/6; 6/6; 6/6 | inconclusive |

### 6.5 工程墙钟时间

本节的 wallclock 只表示进程执行时间，不等同于 TEN 理论完成时间或 UB 的模拟完成时间。TEN 每个 case 分别记录 1ns、10ns、100ns 预测进程时间；UB 使用 `ub_run_wallclock_seconds`。为直接比较，下面汇总双方都成功的 96 个 case；4 个 timeout case 没有有效的 UB wallclock，不纳入数值汇总。构建和输入生成时间不计入，trace 解析时间单独记录。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 最小 | 最大 |
|---|---|---:|---:|---:|---:|---:|
| TEN 1ns | 96 个配对成功 case | 96 | 956.399 s | 9.962 s | 1.336 s | 115.304 s |
| TEN 10ns | 96 个配对成功 case | 96 | 943.835 s | 9.832 s | 1.332 s | 110.152 s |
| TEN 100ns | 96 个配对成功 case | 96 | 932.551 s | 9.714 s | 1.317 s | 107.349 s |
| UB 仿真 | 96 个已完成 case；4 个 timeout | 96 | 6747.554 s | 70.287 s | 1.082 s | 1810.730 s |

逐 case 比值 `UB/TEN` 的算术平均为：1ns `12.754x`、10ns `14.812x`、100ns `15.275x`。由于少数长时间 case 会放大比值，配对比值的中位数分别为 `2.653x`、`2.773x`、`2.670x`。

### 6.6 256-Rank 结果记录

严格实测视图下，UB 的 20 个 topology × payload block 中，17 个 block 的五种算法全部完成，3 个 block 因 timeout 不完整。TEN 与 UB 的 pairwise agreement 为：

| TEN 结果 | 匹配 pair | 可比较 pair | 严格一致率 |
|---|---:|---:|---:|
| TEN 1ns（主结果） | 165 | 185 | 89.189% |
| TEN 10ns（敏感性） | 166 | 185 | 89.730% |
| TEN 100ns（敏感性） | 159 | 185 | 85.946% |

TEN 的 1ns/10ns 排序稳定于 17/20 个 block，1ns/100ns 稳定于 10/20 个 block，三种量子全部稳定于 10/20 个 block。fullmesh256 的 `ar_nhr = ar_rhd` 是反复出现的精确 tie，表中保留 tie，不按 UB 排序强行打破。排序结果应解释为相对算法选择证据，而不是 TEN 对绝对 UB 完成时间的准确预测。

本节的可复核明细保存在 `scratch/20260811-ten-256rank-ranking-validation/analysis/`：`thread_accuracy_comparison.csv`、`ten_vs_mtp1_pairwise.csv`、`ten_vs_mtp1_wallclock.csv` 和对应的 Markdown 汇总。

## 七、两个实验的统一分析

### 7.1 相对排序能力

两个规模的主要结论都以同一 topology × payload block 内的算法相对排序为中心，而不是以 TEN 与 UB 的绝对完成时间是否相等为中心。主结果统一采用 TEN 1ns 与单线程 UB 的严格实测视图；TEN tie 不被人为打破，timeout、failed 和 incomplete case 不伪造完成时间。

| 实验 | TEN 结果 | 匹配 pair | 可比较 pair | 严格一致率 |
|---|---|---:|---:|---:|
| 32-rank | 1ns 主结果 | 177 | 196 | 90.31% |
| 256-rank | 1ns 主结果 | 165 | 185 | 89.189% |
| 256-rank | 10ns 敏感性 | 166 | 185 | 89.730% |
| 256-rank | 100ns 敏感性 | 159 | 185 | 85.946% |

两个规模必须作为两个独立实验报告，不能把 pair 放入同一个分母后再计算“总体准确率”。32-rank 主结果为 `177/196 = 90.31%`，严格 mismatch 为 19 个；256-rank 主结果为 `165/185 = 89.189%`，严格 mismatch 为 20 个。跨规模分析只用于判断某种 mismatch 机制是否重复出现，不产生合并后的主结果或普适“预测正确概率”。

### 7.2 Mismatch 的集中分布

两个实验的严格 mismatch 都不是均匀分布，但应分别统计：

| 拓扑家族 | 32-rank mismatch / 可比较 pair | 32-rank mismatch 比例 | 256-rank mismatch / 可比较 pair | 256-rank mismatch 比例 |
|---|---:|---:|---:|---:|
| FullMesh | 5/40 | 12.50% | 4/40 | 10.00% |
| Ring | 4/36 | 11.11% | 7/29 | 24.14% |
| ND-FullMesh | 0/40 | 0.00% | 1/40 | 2.50% |
| Clos | 6/40 | 15.00% | 5/40 | 12.50% |
| custom Dragonfly-like | 4/40 | 10.00% | 3/36 | 8.33% |

算法参与度也分别计算。32-rank 的 19 个 mismatch 中，`ar_rhd` 涉及 11 个、`ar_nhr` 10 个、`ar_ring` 7 个、`ar_nhr_oneshot` 6 个、`ar_fullmesh` 4 个；256-rank 的 20 个 mismatch 中，`ar_rhd` 涉及 11 个、`ar_nhr_oneshot` 10 个、`ar_fullmesh` 10 个、`ar_nhr` 7 个、`ar_ring` 2 个。这里的“涉及”按一个 mismatch 的两个端点分别计数，因此每个实验内的算法计数之和大于该实验的 mismatch 数。

其中两个模式在两个实验中独立复现，并且在每个实验中都覆盖 8 个 mismatch：

1. FullMesh 上 `ar_nhr = ar_rhd`：32-rank 和 256-rank 各有 4 个，对应各自的四个 payload。TEN 给出精确 tie，UB 则稳定测得 `ar_nhr < ar_rhd`。它们属于“模型 tie 对 UB 严格次序”，不是 TEN 给出相反赢家。
2. Ring 上 `ar_nhr_oneshot` 与 `ar_rhd`：32-rank 和 256-rank 也各有 4 个。TEN 稳定预测 `ar_rhd < ar_nhr_oneshot`，UB 稳定测得 `ar_nhr_oneshot < ar_rhd`，属于严格顺序翻转。

32-rank 的 19 个 mismatch 中有 4 个是 TEN tie 与 UB 严格次序之间的差异，另有 15 个严格顺序翻转；256-rank 分别为 4 个和 16 个。解释结果时应把这两类分开，而不是合并成一个总数。

### 7.3 已排除的主要因素

首先，mismatch 不是由 TEN 和 UB 使用了不同的 AllReduce 逻辑 schedule 导致。`ten_phase_model.py::build_collective_plan()` 直接调用生成 `traffic.csv` 的同一套 `generate_logic_comm_pairs()` 和算法 schedule builder，并检查两者的 phase/pair projection 完全一致；TEN 和 UB 输入也都要求一个 phase 的全部 task 完成后才释放下一 phase。

其次，当前主矩阵中的 mismatch 不能归因于 HASH 在 ECMP 候选间选择了不同路径。32-rank 的 100 个 case 全部通过 `deterministic_single_shortest_route` 校验；256-rank 的 100 个 case 全部通过 `routing_contract` 校验，同一拓扑的 20 个 case 使用相同 `routing_hash`。两组路由都只为每条规则暴露一个 outPort。TEN 的 `RoutePolicy.resolve()` 同样优先使用该显式路由并缓存唯一物理路径。因此在这些 case 中，`RoutingAlgorithm=HASH` 没有第二条候选路径可选。

再次，两个主要重复模式不是时间量子偶然换序。FullMesh 的 NHR/RHD tie 以及 Ring 的 oneshot/RHD 翻转在 256-rank 的 1ns、10ns、100ns 下关系均不变；32-rank 的 1ns/0.5ns 排序也全部稳定。单线程与 MTP=8 的 UB pairwise relation 完全一致，因此 MTP 事件并行也不是当前严格排序差异的来源。

### 7.4 Ring：整 action 存储转发与 packet pipeline

TEN 当前采用 `action-store-and-forward`。在 `ten_phase_model.py` 中，每个 action 的每一跳先计算

```text
raw_duration = link_delay + action_bytes / bandwidth
modeled_duration = ceil(raw_duration / time_quantum) * time_quantum
```

整个 action 完成当前 hop 后才会进入下一 hop。相反，UB 在 `ub-datatype.h` 中把 WQE 切成 64KB TA segment，并把 TP packet 的 MTU 固定为 4KB；`ub-transport.cc::GetProgressBytesThisPacket()` 每次最多发送一个 4KB packet，交换节点的 allocator 也按 packet 调度。因此同一长流的不同 packet 可以同时位于不同 hop，形成 packet pipeline。

`ar_nhr_oneshot` 的代码在每个树阶段发送完整 payload，阶段距离依次为 `1, 2, 4, ...`，反向 Broadcast 再重复一次。以 `ring256 × 4MB` 为例，4MB 在 400Gbps 链路上的纯序列化时间约为 83.886us，加 10ns 链路时延后约为 83.896us。TEN 对该算法的主要累计项近似为：

```text
2 * (1 + 2 + 4 + ... + 128) * 83.896us = 42.787ms
```

这与 TEN 输出的 42.7875ms 一致。UB 的多跳长流则更接近“完整消息的一次序列化时间 + 后续 hop 的 packet 级流水增量”，而不是每一 hop 都重新串行化完整 4MB。该 block 的实际对比为：

| 算法 | TEN 1ns | 单线程 UB |
|---|---:|---:|
| `ar_nhr_oneshot` | 42.7875ms | 1.42122ms |
| `ar_rhd` | 14.3218ms | 14.8446ms |

RHD 每个 phase 由大量 rank 同时与 XOR peer 交换，ring 链路仍承担密集的聚合字节竞争；packet pipeline 不能消除共享链路的总带宽需求。Oneshot tree 每个阶段的流更少、更长，反而最能从流水中获益。随着 rank 数和 payload 增大，UB 中 oneshot 相对 RHD 的优势持续扩大，这与上述代码机制和观测趋势一致。因此，“整 action 逐跳串行化”是 Ring 上这一稳定排序翻转的直接模型原因。

### 7.5 FullMesh：理想 tie 与反向 ACK 流量

在 2 的幂 rank 数下，NHR 和 RHD 具有相同的 phase 数、每 phase action 数和每 phase 字节量。FullMesh 中所有 host pair 都是一跳直连，TEN 又只建模正向数据 action，因此两种 peer permutation 在模型中退化为完全相同的资源问题。代表性内部统计为：

| 规模与 payload | NHR/RHD phase | action | logical bytes | TEN 1ns |
|---|---:|---:|---:|---:|
| 32-rank / 1MB | 10 | 320 | 65,011,712B | 40.736us |
| 256-rank / 4MB | 16 | 4,096 | 2,139,095,040B | 167.284us |

UB 则仍然存在 TEN 没有建模的反向控制流。`ub-transport.cc::BuildCurrentAckDecision()` 在关闭 retransmission 时仍设置 `shouldAck=true`，每个收到的数据 packet 都会触发 transport response；URMA_WRITE 完成还需要 `ub-transaction.cc::ExecuteRemoteWriteAndBuildAck()` 生成 transaction ACK。

两种算法的方向结构不同。RHD 的 XOR peer 在每个 phase 形成成对双向数据交换，因此 `A -> B` 方向既承载 A 发往 B 的数据，也承载 B 发往 A 的反向 ACK。NHR 多数 phase 是 `r -> r-delta` 的单向循环，数据方向和反向 ACK 通常分布在相反的 full-duplex wire 上。该机制会使 UB 中 RHD 比理想数据模型承担更多同向控制流竞争，而 TEN 中二者仍保持 tie。

八个 FullMesh block 中，UB 测得 NHR 仅比 RHD 快约 0.65%–1.59%，量级与“小额反向协议开销打破理想 tie”一致。代码和跨规模重复结果支持它作为首要解释；但最终实验没有保留 PacketTrace/PortTrace，因此 ACK 字节在具体端口上的贡献比例仍未被直接测量，不能把这一比例写成已完成的端口级根因证明。

### 7.6 Clos、Dragonfly-like 与其他局部翻转

排除上述两个重复模式后，32-rank 还剩 11 个 mismatch，256-rank 还剩 12 个；它们主要出现在共享交换结构或相对接近的算法对上。TEN 的调度器为每条有向物理链路配置一个 action lane，并按 `unlock_score`、剩余路径时间、路径长度和 `action_id` 确定性选择整个 action；中间 buffer 为 unbounded。UB 则按 4KB packet 在 ingress queue 间 round-robin，并由 CBFC credit、有限队列、packet/transaction ACK 和实际到达次序共同决定发送时机。两者的资源竞争粒度不同。

不同算法产生的 task 数也相差几个数量级：

| rank 数 | `ar_fullmesh` / `ar_ring` | `ar_nhr` / `ar_rhd` | `ar_nhr_oneshot` |
|---:|---:|---:|---:|
| 32 | 1,984 | 320 | 62 |
| 256 | 130,560 | 4,096 | 510 |

因此，稀疏长流从 packet pipeline 获益，密集小流更容易受端口仲裁、ACK、队列和 CBFC backpressure 影响。该差异能够解释为什么 Clos 上 `ar_fullmesh` 相对 oneshot、RHD 或 NHR 的局部次序会变化，也能解释 custom Dragonfly-like 中不同 peer permutation 对固定 global-link 热点的敏感性。ND-FullMesh 在 32-rank 中为 0/40 个 mismatch，在 256-rank 中为 1/40 个，两个实验都表明规则化、较多直连的拓扑更接近 TEN 当前的 action/link 抽象。

不过，最终证据只保留 TaskTrace 及其 `task_statistics.csv`、`throughput.csv` 摘要，没有 PortTrace、PacketTrace 或 queue/credit 事件。TaskTrace 可以证明完成次序发生了变化，却不能单独定位某个 Clos uplink、Dragonfly global link、ACK 或 CBFC stall 是唯一根因。因此，本节对 32-rank 剩余 11 个和 256-rank 剩余 12 个 mismatch 的解释属于“代码支持且与分布一致的机制假设”，不能升级为端口级已验证根因。

### 7.7 时间量子稳定性

32-rank 实验的 1ns/0.5ns 排序在 20 个 block 中全部稳定。256-rank 的 1ns/10ns 排序在 17/20 个 block 稳定，1ns/100ns 在 10/20 个 block 稳定，三种 quantum 全部稳定的 block 为 10/20。

因此，1ns 仍作为两个实验的主结果量子，但 256-rank 中不能把 10ns 或 100ns 的排序变化简单当作数值噪声。变化必须作为敏感性结果记录；当算法对非常接近时，应继续使用更细量子或标记为不稳定，而不能为了匹配 UB 选择量子。与此同时，两个跨规模重复 mismatch 在各自敏感性量子下都保持关系不变，说明它们主要来自模型语义，而不是量化舍入。

### 7.8 Wallclock 与模型完成时间的边界

两个实验都必须区分 TEN/UB 的进程 wallclock 与模型完成时间。TEN 的 `total_time_ns` 和 UB 的 `taskCompletesTime(us)` 用于排序比较；wallclock 只表示机器运行程序所需时间，不代表网络完成时间、模拟虚拟时间或算法复杂度证明。

32-rank 的 block 级 TEN wallclock 为 1ns `8.821s`、0.5ns `8.883s`；完成隔离重跑后，99 个 case 都有合法 UB run-only 值，总计 `475.506s`，逐 case 的平均 `UB/TEN` 分别为 1ns `10.085x`、0.5ns `9.854x`。32-rank 的主排序仍是 1ns，0.5ns 仅用于收敛检查。

256-rank 配对结果中，TEN 1ns、10ns、100ns 的平均进程 wallclock 分别为 9.962s、9.832s、9.714s，UB `ub_run_wallclock_seconds` 平均为 70.287s；逐 case 的平均 `UB/TEN` 分别为 12.754x、14.812x、15.275x。这个差异只能说明当前实现的执行成本不同，不能直接推导 TEN 的理论排序错误或绝对时间准确。

### 7.9 模型边界、证据边界与统一结论

TEN 与 UB 不是同一个模型。TEN 不包含 packetization、MTU、packet pipeline、transport completion、transport ACK、transaction ACK、CNP、PFC、CBFC、重传、拥塞控制和有限协议队列；UB 侧固定使用 CBFC、SP、HASH、UseShortestPaths=true、UsePacketSpray=false、EnableRetrans=false。两者的差异必须作为模型边界写入结论，不能隐藏。

最终排序证据只使用 TaskTrace 派生的 `task_statistics.csv` 和 `throughput.csv` 摘要；PortTrace、PacketTrace 和其他 trace 不作为最终证据。32-rank 的 `ring32__ar_fullmesh__4MB` 被停止，256-rank 的 4 个 timeout 影响 3 个 block；这些 case 均保留原状态，相关 pair 只记为不可比较，不使用右删失值替代严格实测结果。`dragonfly32` 和 `dragonfly256-custom` 都是 custom Dragonfly-like realization，`canonical_dragonfly=false`，不能将其结果推广为 canonical Dragonfly 的一般结论。

两个实验分别支持同一方向的结论：32-rank 的严格 pairwise agreement 为 90.31%，256-rank 为 89.189%；它们各自在本实验矩阵内表明，TEN 能在固定 schedule、固定单路径路由和当前 action-level 资源模型下提供有用的拓扑感知 AllReduce 相对排序预测。两个比例不合并为总体准确率。跨规模重复出现的 mismatch 则标出了共同的模型改进方向，即 packet-level pipeline、反向 ACK 流量以及共享交换结构中的 packet/credit 调度。当前证据不支持把 TEN `totalTime` 当作 UB 绝对完成时间的精确替代，也不允许根据 UB 结果反向拟合 TEN 参数。

## 八、A7 两 Pod、144-Rank 排序验证实验

### 8.1 实验目的

本实验把同一组五种 AllReduce 算法放到 `a7_l1_in_rack(2).py` 对应的两 Pod A7 拓扑上，检验第五至第七章在固定单路径 case 中得到的排序能力，能否直接推广到具有大量等价平面和并行物理链路的拓扑。目标仍是比较 TEN 预测完成时间与 UB 模拟完成时间的相对顺序，不要求两者绝对数值相等。

本实验只有一个拓扑和四个 payload，因此比较单位为一个 payload block。每个 block 包含 5 种算法和 `C(5,2)=10` 个无序算法对，四个 block 共 40 个 pair。这里的分母不是 200；第六章之所以有 200 个理论 pair，是因为该实验有 5 个拓扑 × 4 个 payload = 20 个 block。

### 8.2 实验设置

| 项目 | 设置 |
|---|---|
| topology ID | `a7_l1_in_rack_p2` |
| Pod / rank / host | 2 / 144 / 144 |
| communication domain | 1 个，覆盖全部 144 个 rank |
| rank mapping | `round-robin`；本例等价于 rank i -> host i |
| 平面 | 28；每个平面包含两个 L1（每 Pod 一个）和一个 L2 |
| 交换机数量 | 56 个 L1 + 28 个 L2 = 84 |
| 总节点数 | 144 个 NPU + 84 个交换机 = 228 |
| 算法 | ar_fullmesh、ar_ring、ar_nhr、ar_nhr_oneshot、ar_rhd |
| payload | 64KB、256KB、4MB、16MB，每 rank 计 |
| case / block 数量 | 20 个 case；4 个 payload block |
| TEN 参数 | 1ns、capacity_slots=1、action-store-and-forward、中间缓冲无限、确定性单路径、phase-DAG critical path |
| UB 运行 profile | 单线程 `mtp_threads=1`、`dependency_visibility_delay=0ns`、`RngRun=10`、串行执行、单 case timeout 2h |
| 主指标 | 同一 payload block 内的 pairwise ordering agreement |
| UB 排序指标 | `task_statistics.csv` 中 `max(taskCompletesTime(us))` |

拓扑输入严格保持 A7 脚本的两 Pod 推导结果：每个 Pod 有 72 个 NPU，每个 NPU 分别连接 28 个平面的 L1；每个 L1 的 144 个端口中，72 个连接本 Pod 的 NPU，另外 72 个连接本平面的 L2。因为两 Pod 配置自动得到 `L2_PER_PLANE=1`，所以每个 L1 与该平面的唯一 L2 之间存在 72 条并行物理链路。

| 链路类型 | 数量 | 带宽 | propagation delay |
|---|---:|---:|---:|
| NPU-L1 | 144 × 28 = 4,032 | 448Gbps | 10ns |
| L1-L2 | 56 × 72 = 4,032 | 448Gbps | 150ns |
| 合计 | 8,064 | 448Gbps | 按链路类型取值 |

`node.csv` 将 NPU 端口数设为 28、L1/L2 端口数设为 144，节点 `allocationDelay=1ns`、`forwardDelay=0ns`。`routing_table.csv` 有 16,128 行；虽然每一行只写一个 outPort，但相同源宿地址的多行和范围规则会在 UB 与 TEN 的路由编译阶段形成多个等价候选端口。

UB 侧固定使用 CBFC、SP、HASH、`UseShortestPaths=true`、`EnableMultiPath=false`、`UsePacketSpray=false` 和 `EnableRetrans=false`。最终只启用 TaskTrace 作为行为证据；PacketTrace、PortTrace、QueueTrace、flow-control trace 和 congestion-control trace 均关闭，`UB_PARSE_TRACE_ENABLE=true` 仅用于解析 TaskTrace。

### 8.3 执行和输入检查

- 20 个 `traffic.csv` 均通过 `generate_cases.py` 的逐行校验：每一行与项目 `build_traffic.py` 使用的同一算法 schedule 完全相同，taskId 连续、端点合法、传输量为正、phase 连续，并覆盖全部 144 个 rank；
- 20 个 case 共用相同的 `node.csv`、`topology.csv` 和 `routing_table.csv`，拓扑校验确认 228 个节点、8,064 条物理链路以及 16,128 条压缩路由记录；
- TEN 1ns 标定完成 20/20 个 case，状态全部为 success；
- 单线程 UB 仿真完成 20/20 个 case，状态全部为 success，均存在 simulation-finished 标记和 `task_statistics.csv`，没有 timeout、failed 或缺失完成时间；
- 排序只使用 TEN 的 modeled completion time 和 UB 的模拟任务完成时间，不使用两种工具的 wallclock；
- 所有 40 个算法对均可比较，TEN 与 UB 在本矩阵中均没有完成时间 tie。

### 8.4 实验结果矩阵

下表中 `a < b` 表示 a 的完成时间更小。TEN 原始结果由 ns 换算为 us；UB 结果由 20 个 `task_statistics.csv` 重新计算 `max(taskCompletesTime(us))`。matched pairs 表示同一 payload 下 10 个无序算法对中，TEN 与 UB 给出相同严格次序的数量。

| payload block | TEN 1ns 排序（完成时间，us） | UB 实测排序（完成时间，us） | matched pairs | 状态 |
|---|---|---|---:|---|
| 64KB | ar_nhr (56.124 us) &lt; ar_nhr_oneshot (58.928 us) &lt; ar_ring (102.960 us) &lt; ar_rhd (110.924 us) &lt; ar_fullmesh (1,651.604 us) | ar_fullmesh (1.631362 us) &lt; ar_rhd (13.642707 us) &lt; ar_nhr (15.164196 us) &lt; ar_nhr_oneshot (27.079187 us) &lt; ar_ring (199.069957 us) | 3/10 | mismatch |
| 256KB | ar_nhr (103.252 us) &lt; ar_ring (131.560 us) &lt; ar_nhr_oneshot (227.456 us) &lt; ar_rhd (366.618 us) &lt; ar_fullmesh (1,903.988 us) | ar_fullmesh (2.460490 us) &lt; ar_nhr (23.224151 us) &lt; ar_rhd (31.747376 us) &lt; ar_nhr_oneshot (84.375971 us) &lt; ar_ring (227.835763 us) | 3/10 | mismatch |
| 4MB | ar_ring (688.688 us) &lt; ar_nhr (1,007.048 us) &lt; ar_nhr_oneshot (3,597.872 us) &lt; ar_rhd (5,481.548 us) &lt; ar_fullmesh (7,035.796 us) | ar_fullmesh (19.286812 us) &lt; ar_nhr (168.838842 us) &lt; ar_rhd (389.692715 us) &lt; ar_ring (403.378222 us) &lt; ar_nhr_oneshot (1,230.311651 us) | 3/10 | mismatch |
| 16MB | ar_ring (2,474.472 us) &lt; ar_nhr (3,892.946 us) &lt; ar_nhr_oneshot (14,383.232 us) &lt; ar_rhd (21,849.114 us) &lt; ar_fullmesh (23,440.756 us) | ar_fullmesh (73.522146 us) &lt; ar_nhr (638.291609 us) &lt; ar_ring (859.339302 us) &lt; ar_rhd (1,535.562630 us) &lt; ar_nhr_oneshot (4,897.305827 us) | 4/10 | mismatch |

严格 pairwise 汇总为：

| payload | 匹配 pair | 可比较 pair | 一致率 |
|---|---:|---:|---:|
| 64KB | 3 | 10 | 30.00% |
| 256KB | 3 | 10 | 30.00% |
| 4MB | 3 | 10 | 30.00% |
| 16MB | 4 | 10 | 40.00% |
| 合计 | 13 | 40 | 32.50% |

四个 payload block 全部为 mismatch。27 个不一致 pair 的分布高度集中：

| 算法对或算法组 | mismatch 数 | 该类可比较 pair | 说明 |
|---|---:|---:|---|
| ar_fullmesh 与其余四种算法 | 16 | 16 | 四个 payload 中 TEN 均预测 fullmesh 最慢，UB 均测得其最快 |
| ar_nhr_oneshot / ar_rhd | 4 | 4 | 四个 payload 全部严格翻转 |
| ar_ring / ar_rhd | 3 | 4 | 仅 16MB 一致 |
| ar_nhr / ar_ring | 2 | 4 | 4MB、16MB 翻转 |
| ar_nhr / ar_rhd | 1 | 4 | 64KB 翻转 |
| ar_nhr_oneshot / ar_ring | 1 | 4 | 256KB 翻转 |

其中 24/27 个 mismatch 涉及 `ar_fullmesh` 或 `ar_rhd`。去掉 fullmesh 后，一致率为 13/24 = 54.17%；只比较 Ring、NHR 和 NHR-OneShot 时为 9/12 = 75.00%。因此 32.50% 不是所有算法对都随机失效，而是由少数算法在当前路径模型下发生系统性偏移。

### 8.5 工程墙钟时间

本节沿用第六章的计时口径：UB 使用 `ub_run_wallclock_seconds`，不把 case 准备和 trace 解析时间计入仿真行。A7 的 TEN runner 每次只计算一个 case 的一种算法，因此 TEN 与 UB 都是 20 条逐 case 记录，可以直接进行同 case 工程成本比较。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 中位数 | 最小 | 最大 |
|---|---|---:|---:|---:|---:|---:|---:|
| TEN 1ns | 20 个单算法 case | 20 | 217.932 s | 10.897 s | 3.085 s | 0.733 s | 42.559 s |
| UB 单线程仿真 | 20 个已完成 case | 20 | 498.553 s | 24.928 s | 13.139 s | 1.168 s | 151.465 s |

按总时间计算，UB/TEN 为 `2.288x`，即 TEN 耗时约为 UB run-only 耗时的 43.7%。逐 case 的 `UB/TEN` 算术平均为 `6.548x`，中位数为 `1.818x`，范围为 `0.381x` 到 `41.132x`；小于 1 的比值表示部分 case 中 TEN 进程反而比 UB 仿真更慢。四个 fullmesh 标定合计耗时 168.128s，占 TEN 总墙钟时间约 77.1%，说明当前实现的 action 数量和路径编译/调度成本在密集通信上已经不可忽略。

因此，A7 上不能只用“工具比仿真快”评价有效性：当前版本的聚合加速只有约 2.29 倍，同时排序一致率只有 32.50%。在修正路径语义前，它不适合作为该 A7 配置的算法筛选器；优化 runner 启动或调度性能只能改善 wallclock，不能自动修复排序语义。

### 8.6 低一致率的主要原因

#### 8.6.1 TEN 固定单路径与 UB HASH 路径实现不一致

这是本实验最主要、证据最强的原因，也是 A7 与第五至第七章 case 的关键差别。前两组实验的每条路由规则只向 UB 暴露一个有效 outPort，因此 `RoutingAlgorithm=HASH` 没有实际的等价路径可选。A7 的压缩路由表则通过多行规则暴露 28 个平面和每个 L1-L2 关系上的 72 个等价物理端口。

TEN 的 `RoutePolicy.resolve()` 会合并最短候选端口，但随后按最少跳数和 link-id 字典序选择一条路径，并按 `(source, destination, destination_port)` 缓存。A7 FullMesh 64KB 的 manifest 显示 `path_cache_size=20,592`，正好对应全部有向 rank 对；同一个 rank 对的所有 action 都复用这一条确定性路径。TEN manifest 也明确记录 `multipath=false`、`hash_or_packet_spray=false`。

UB 的含义不同。`EnableMultiPath=false` 只表示一次任务重建一个 TP，并不表示整个实验的所有任务共享同一物理路径。`TpConnectionManager::ReconstructTPs()` 会从可用 TP 候选中选择一个；数据进入交换机后，`UbRoutingProcess::SelectOutPort()` 又会按 HASH 在当前最短候选端口中选择输出端口。于是不同 task/flow 可以分布到不同平面和不同 L1-L2 并行链路。

FullMesh 64KB 给出了可复核的拥塞指纹。每个 phase 有 20,592 个 action，其中单个跨 Pod 方向有 `72 × 72 = 5,184` 个 action，每个 action 约 455/456B。TEN 把这些 action 集中到同一条字典序路径时，一条 150ns、448Gbps 链路对 456B action 的占用为：

```text
ceil(150ns + 456B * 8 / 448Gbps) = 159ns
5,184 * 159ns = 824,256ns
```

实际 TEN phase 时间为 825,802ns，两个 phase 合计 1,651,604ns，与该集中占用几乎一致；UB 在候选路径上分散后，总完成时间只有 1.631362us。该路径实现差异直接解释了 16/16 个 fullmesh 相关 pair 全部翻转，也是总体一致率从约 90% 降到 32.50% 的首要原因。

#### 8.6.2 Action 存储转发与 UB packet/ACK 完成语义不同

TEN 把一个 action 在每一跳的 `propagation delay + 整体序列化时间` 作为同一链路 lane 的完整占用，并要求整个 action 完成当前 hop 后才能进入下一 hop。UB 则将 WQE 切成 TA segment 和 packet，链路可以在前一个 packet 传播时继续序列化后续 packet，多跳之间也可形成 packet pipeline。TEN manifest 明确排除了 packetization、MTU、cut-through/byte-level pipeline、UB ACK 和 transport completion。

另一方面，UB 的 `taskCompletesTime(us)` 记录 WQE 在所有 segment 完成并收到相应完成反馈后的时间。144-rank Ring 有 `2 × (144-1)=286` 个串行 phase，64KB case 的 TEN 结果为 102.960us，而 UB 为 199.069957us；逐 phase 累积的 packet、ACK 和 transport completion 开销会放大，TEN 当前不包含这些成本。

路径分散与资源粒度还会改变算法间的受益程度。RHD 的宽 phase 含有大量并发 action，在 A7 上比固定路径 TEN 更能从 UB 的候选路径分散中受益；NHR-OneShot 的 task 更少但消息更长，更受 packet pipeline 和完成语义影响。四个 payload 中 TEN 均预测 `ar_nhr_oneshot < ar_rhd`，UB 均测得 `ar_rhd < ar_nhr_oneshot`，说明这不是单个 payload 的偶然换序。

#### 8.6.3 次要因素与证据边界

144 不是 2 的幂：RHD 会把超出 128-rank 核心的 16 个 rank 通过 FoldIn/FoldOut 处理，NHR 使用 8-step 的非 2 次幂 rank 映射，64KB Ring 也只有部分 chunk 产生非零传输。因此 phase 负载比 32/256-rank 的 2 的幂规模更不规则。但 TEN 和 UB 使用同一套生成器和逐行一致的 `traffic.csv`，所以这会增加模型难度，却不是输入 schedule 不一致。

本实验只有 `RngRun=10` 的单次 UB 样本。对于 4MB Ring/RHD 这类完成时间较接近的算法对，TP 随机选择可能影响严格次序；严格 pairwise 指标又不设置容差，每翻转一个 pair 就改变 2.5 个百分点。多 seed 可以量化这类边界关系，但不能解释 fullmesh 上三个数量级的系统性差异。

已排除的直接原因包括 wallclock 混用、timeout、缺失完成时间、TEN tie、traffic 生成器不一致和 phase 依赖不一致。1ns 向上取整也不可能解释 FullMesh 的数量级差异。由于最终只保留 TaskTrace，本节能够从代码路径、路由 manifest 和完成时间指纹确认模型语义不一致，但尚未用 PortTrace/PacketTrace 直接测量每条并行链路的 UB 流量分布；具体端口负载比例仍属于待验证证据。

### 8.7 A7 实验结论与模型改进方向

本实验不否定第五至第七章在固定单路径矩阵上的 89%–90% 排序结果，而是说明该结果不能直接推广到具有大规模等价路径的 A7 拓扑。当前 A7 配置下，TEN 1ns 的 13/40 = 32.50% 严格一致率和约 2.29 倍聚合 wallclock 加速都不足以支撑“低成本可靠选算法”的目标。

同时，当前输出不应继续称为 A7 上相对于 UB 的严格理论下界。它是“固定字典序单路径、action-level store-and-forward、无 ACK/packet pipeline”假设下的确定性预测；当 UB 使用不同的路径实现时，TEN 时间可以远高于 UB 模拟时间。

后续改进应按以下顺序推进：

1. 首先对齐路径实现：在 TEN 中复现 UB 的源端 TP 候选选择和逐交换机 HASH，或建立可验证的等价路径期望负载模型，并把 seed/哈希策略写入 manifest；
2. 将链路序列化占用与 propagation delay 分离，加入 packet/segment pipeline，避免整 action 在每一跳重复占用完整传播时间；
3. 对齐完成时间边界：要么在 TEN 中加入 transport/transaction ACK 完成成本，要么从 UB 提取与 TEN 数据到达边界一致的指标；
4. 对接近的算法对执行多 seed UB，并报告稳定赢家、置信区间或 inconclusive，而不是把一次微小差异当作确定关系；
5. 在不改变模型语义的前提下优化 dense FullMesh 的路径解析和 action 调度，降低目前占总 TEN wallclock 77.1% 的 FullMesh 开销。

在完成第 1 项路径语义对齐后，应先重跑这 20 个 case；只有排序一致率和 wallclock 同时改善，才能重新评价 TEN 在 A7 上的工程有效性。不得根据现有 UB 排名反向调参以制造匹配。

## 九、汇报结论与后续工作

本阶段可以对外汇报为：

1. TEN 已形成从算法 phase/action、固定路由、链路争用到 phase-DAG 总时间的完整理论计算链路。
2. 在确定性单路径矩阵中，32-rank 严格 pairwise agreement 为 177/196 = 90.31%，256-rank 的 TEN 1ns 主结果为 165/185 = 89.189%；这些结果支持 TEN 在相同路由契约下进行仿真前排序筛选。
3. 两 Pod A7 的 20 个 case 全部完成，但严格 pairwise agreement 只有 13/40 = 32.50%。主要偏差不是 traffic 或超时问题，而是 TEN 固定字典序单路径与 UB 的 TP/HASH 等价路径分散不一致；16 个 fullmesh 相关 pair 全部翻转。
4. A7 中 TEN 总 wallclock 为 217.932s，UB run-only 为 498.553s，聚合加速仅 2.288 倍；结合 32.50% 的排序一致率，当前版本不适合作为该 A7 配置的算法筛选器。
5. TEN 的 totalTime 只能解释为其显式模型假设下的确定性预测，不能直接当作 UB 的绝对完成时间，也不能在路径契约不一致时称为相对于 UB 的严格下界。
6. 后续应优先对齐 UB 路径选择，再加入 packet pipeline 和 ACK 完成边界，并以多 seed 处理接近的算法对；不要先用现有 UB 结果反向拟合 TEN 参数。
