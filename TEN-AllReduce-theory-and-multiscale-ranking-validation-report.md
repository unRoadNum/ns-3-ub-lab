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
- 在严格实测数据上，TEN 1ns 与仿真之间的算法两两排序一致率为 178/193 = 92.228%；仅完整 block 计算时为 175/190 = 92.105%。
- 1ns 与 0.5ns 的 TEN 排序在 20 个 block 中全部稳定，说明本次排序结论不是由过粗时间量子导致的随机变化。
- ndfm4x8 在 4 个 payload 中有 3 个完整 block 达到 10/10；Clos 和 custom Dragonfly-like 各有 1 个完整 block 达到 10/10。
- 32-rank 的 `ring32__ar_fullmesh__4MB` 和 `ring32__ar_rhd__4MB` 因仿真长时间没有任何 task 完成而超时，`ring32 / 4MB` 严格结果保持 inconclusive；不可比较 pair 不用右删失值替代。

补充的 256-rank 实验使用单线程 UB 运行 profile：93/100 个 case 完成，7 个 case 超时；TEN 1ns、10ns、100ns 的严格 pairwise agreement 分别为 165/177 = 93.220%、165/177 = 93.220% 和 153/177 = 86.441%。

新增的两 Pod A7 实验使用 144 个 rank、一个覆盖全部 rank 的通信域和 28 个平面，共运行 5 种算法 × 4 种 payload = 20 个 case。新版 TEN 与单线程 UB 均完成 20/20 个 case，严格 pairwise agreement 为 37/40 = 92.50%。TEN 在四个 payload 上都正确给出 FullMesh 和 NHR 的前两名，16MB block 的五算法完整排序完全一致；其余三个 block 只有一个局部算法对发生翻转。该结果说明 HASH-aware 路径模型已显著缩小 A7 与 UB 的排序差距，但 TEN 仍不是 UB 绝对完成时间的替代品。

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

当前有效矩阵的 RoutePolicy 处理优先级是：

1. `network_attribute.txt` 解析为 `RoutingAlgorithm=HASH`、`UseShortestPaths=true`、`UsePacketSpray=false`；
2. `routing_table.csv` 保留每个逐跳规则的最短 hop metric 以及全部等长最短候选 outPort，而不是预先把候选压成单一端口；
3. `ub_hash_per_flow` 在每一个交换节点逐跳使用与 ns-3 兼容的 `Hash64`（Murmur3 x86_128）和 `sip/dip/priority/local_switch_salt` 选择候选集合中的一个 outPort；
4. 选出的物理路径会被缓存并贯穿该 flow/action，不使用 multipath、ECMP、packet spray，也不会因后续链路争用而自适应换路。

因此，路由选择和时间调度是两个阶段：RoutePolicy 先为每个 flow 确定一条物理路径，TenEvaluator 再决定这条路径上的每一跳何时占用链路。没有 HASH 路由上下文时才使用显式路径、最短 hop 和 link-ID 字典序回退；这不是当前主矩阵的候选选择规则。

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

计划构造直接复用现有算法 schedule builder 和 `generate_logic_comm_pairs()`；TEN 不按算法名称手工改写通信顺序。随后代码把逻辑 pair 映射为 chunk、source/destination、bytes 和 phase 依赖，检查 phase/pair projection 与 `traffic.csv` 一致，并通过最终 contributor 状态校验。FullMesh 使用 N 等份（含余数）chunk；Ring、NHR、RHD 使用各自 schedule 的 chunk/block 大小；NHR-Oneshot 以 full-buffer reduce/broadcast action 建模。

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

每条有向物理链路维护独立的 capacity lane，因此“同一时间层”并不等于全局串行。候选键的比较是精确的 `(-unlock_score, expected_remaining_layers, path_length, action_id)`；代码没有 epsilon tie-break。算法总时间相同才保留为精确 tie，CSV 展示时的算法名字排序只用于稳定输出，不改变 rank 或 pairwise tie。

### 4.3 Phase 和算法总时间

代码记录每个 phase 的：

- readyTime；
- phaseTime；
- finishTime；
- actionCount；
- chunkCount；
- logicalBytes；
- criticalResourceCount（debug phase 记录）。

算法总时间为所有 phase finish time 的最大值，并同时记录由 phase 依赖关系构成的 critical phase path。也就是说，TEN 计算的是“带有并行和等待的 DAG 完成时间”，不是所有 action 路径时间的简单累加。

### 4.4 当前四类理论输出

当前 ten_phase_model.py 保留四类主要输出：

| 输出文件 | 内容 |
|---|---|
| ten_phase_model_manifest.json | case 参数、路由策略、TEN 参数、调度策略以及每个算法对应的源码文件路径；当前不保存源码 hash |
| ten_theory_summary.json | 每个算法的总模型时间、状态、critical phase path 和失败信息 |
| ten_algorithm_ranking.csv | 算法总时间、rank、状态和失败信息 |
| ten_phase_results.csv | 每个 phase 的时间、action/chunk 数量和逻辑字节数；关键资源诊断保留在 debug phase 输出 |

当前输出 schema 为 v4。`ten_theory_summary.json` 和 ranking CSV 是主排序摘要；manifest 记录 route policy、量子、容量和模型边界；debug 输出才包含完整的 action/link/path 诊断。`criticalResourceCount` 可出现在 debug phase 记录中，但不是当前 `ten_phase_results.csv` 的稳定字段；报告不把它当作主结果。输出解析会先校验 summary 状态和算法覆盖，再写入排序结果；输入生成和构建不属于 TEN wallclock 计时。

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
| TEN 路由 | 固定 rank mapping；按 UB-compatible per-flow HASH 从等价最短候选中确定性选择一条物理路径；不使用 multipath/ECMP/packet spray |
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

路由输入校验确认：fullmesh32、ring32、ndfm4x8 的每个逐跳规则只有一个等价最短候选；clos8l4s 有 224 个多候选规则，最大候选数为 4；dragonfly32 有 324 个多候选规则，最大候选数为 5。所有 case 均使用 `route_selection=ub_hash_per_flow`、`shortest_hop=true`、`packet_spray=false`；因此 Clos 和 Dragonfly-like 的候选分布是受控的 HASH 路径输入，而不是单一 outPort 路由。

### 5.3 执行和安全检查

- 100/100 个 case 通过 prepare-only 输入验证；
- 第一阶段 64KB canary 共 25 个 case，25/25 完成；
- 64KB checkpoint 中没有 Potential Deadlock、deadlock、重复 buffer full 或输出碰撞；
- TEN 1ns 与 0.5ns 在全部 20 个 block 中排序稳定；
- 路由契约验证通过：最短 hop 候选、HASH per-flow 选择和无 packet spray 均与 case 输入一致；
- 最终仿真完成 98 个 case，2 个 case 为 timeout；
- timeout case 为 `ring32__ar_fullmesh__4MB` 和 `ring32__ar_rhd__4MB`，两者在 30 分钟观察窗口内均没有 task 完成，且没有完整结果 CSV；
- 因此 19 个 block 完整，`ring32 / 4MB` 只有 3 个算法有可测完成时间，整体标记为 `inconclusive`。

### 5.4 实验结果矩阵

下表中的 a < b 表示 a 的模型或实测完成时间小于 b，= 表示精确 tie。TEN 两列中的 1ns 和 0.5ns 表示对应的 time_quantum，三列完成时间统一以 us 展示；TEN 原始 `total_time_ns` 按 1000ns = 1us 换算。仿真实测值取 `task_statistics.csv` 的 `max(taskCompletesTime(us))`。对于未完成的 case，只列出其余已完成算法的相对顺序并标明缺失算法；该 block 仍不能作为完整排序结论。`matched pairs` 是该 block 中排序一致的算法对数量，分母只包含实际可比较的 pair。

| block | TEN 1ns 排序（完成时间，us） | TEN 0.5ns 排序（完成时间，us） | 仿真实测排序（完成时间，us） | matched pairs | 状态（match/mismatch；不完整 block 为 inconclusive） |
|---|---|---|---|---:|---|
| fullmesh32 / 64KB | ar_fullmesh (0.102 us) &lt; ar_nhr (2.642 us) = ar_rhd (2.642 us) &lt; ar_ring (3.162 us) &lt; ar_nhr_oneshot (13.21 us) | ar_fullmesh (0.102 us) &lt; ar_nhr (2.641 us) = ar_rhd (2.641 us) &lt; ar_ring (3.162 us) &lt; ar_nhr_oneshot (13.21 us) | ar_fullmesh (0.13192 us) &lt; ar_nhr (2.81888 us) &lt; ar_rhd (2.83872 us) &lt; ar_ring (4.12672 us) &lt; ar_nhr_oneshot (13.585 us) | 9/10 | mismatch |
| ring32 / 64KB | ar_ring (3.162 us) &lt; ar_nhr (7.18 us) &lt; ar_fullmesh (13.872 us) &lt; ar_rhd (28.582 us) &lt; ar_nhr_oneshot (81.902 us) | ar_ring (3.162 us) &lt; ar_nhr (7.179 us) &lt; ar_fullmesh (13.872 us) &lt; ar_rhd (28.566 us) &lt; ar_nhr_oneshot (81.902 us) | ar_ring (4.12672 us) &lt; ar_nhr (7.99232 us) &lt; ar_fullmesh (12.329 us) &lt; ar_nhr_oneshot (19.05308 us) &lt; ar_rhd (23.71054 us) | 9/10 | mismatch |
| ndfm4x8 / 64KB | ar_fullmesh (1.326 us) &lt; ar_rhd (2.642 us) &lt; ar_nhr (4.998 us) &lt; ar_ring (6.324 us) &lt; ar_nhr_oneshot (13.21 us) | ar_fullmesh (1.326 us) &lt; ar_rhd (2.641 us) &lt; ar_nhr (4.996 us) &lt; ar_ring (6.324 us) &lt; ar_nhr_oneshot (13.21 us) | ar_fullmesh (1.23164 us) &lt; ar_rhd (2.83872 us) &lt; ar_nhr (5.23234 us) &lt; ar_ring (8.0786 us) &lt; ar_nhr_oneshot (13.585 us) | 10/10 | match |
| clos8l4s / 64KB | ar_fullmesh (7.32 us) &lt; ar_nhr (18.512 us) &lt; ar_rhd (19.108 us) &lt; ar_nhr_oneshot (46.672 us) &lt; ar_ring (49.848 us) | ar_fullmesh (7.32 us) &lt; ar_nhr (18.508 us) &lt; ar_rhd (19.102 us) &lt; ar_nhr_oneshot (46.672 us) &lt; ar_ring (49.848 us) | ar_fullmesh (6.48612 us) &lt; ar_rhd (17.192 us) &lt; ar_nhr (19.333 us) &lt; ar_nhr_oneshot (24.70128 us) &lt; ar_ring (90.44932 us) | 9/10 | mismatch |
| dragonfly32 / 64KB | ar_fullmesh (6.786 us) &lt; ar_nhr (22.806 us) &lt; ar_rhd (23.402 us) &lt; ar_nhr_oneshot (61.882 us) &lt; ar_ring (65.41 us) | ar_fullmesh (6.786 us) &lt; ar_nhr (22.801 us) &lt; ar_rhd (23.395 us) &lt; ar_nhr_oneshot (61.882 us) &lt; ar_ring (65.41 us) | ar_fullmesh (7.02256 us) &lt; ar_rhd (24.00444 us) &lt; ar_nhr (24.04716 us) &lt; ar_nhr_oneshot (29.7494 us) &lt; ar_ring (119.22352 us) | 9/10 | mismatch |
| fullmesh32 / 256KB | ar_fullmesh (0.348 us) &lt; ar_nhr (10.262 us) = ar_rhd (10.262 us) &lt; ar_ring (10.788 us) &lt; ar_nhr_oneshot (52.53 us) | ar_fullmesh (0.348 us) &lt; ar_nhr (10.26 us) = ar_rhd (10.26 us) &lt; ar_ring (10.788 us) &lt; ar_nhr_oneshot (52.53 us) | ar_fullmesh (0.3808 us) &lt; ar_nhr (10.58344 us) &lt; ar_rhd (10.71072 us) &lt; ar_ring (11.8428 us) &lt; ar_nhr_oneshot (53.6926 us) | 9/10 | mismatch |
| ring32 / 256KB | ar_ring (10.788 us) &lt; ar_nhr (26.852 us) &lt; ar_fullmesh (47.328 us) &lt; ar_rhd (112.388 us) &lt; ar_nhr_oneshot (325.686 us) | ar_ring (10.788 us) &lt; ar_nhr (26.847 us) &lt; ar_fullmesh (47.328 us) &lt; ar_rhd (112.368 us) &lt; ar_nhr_oneshot (325.686 us) | ar_ring (11.8428 us) &lt; ar_nhr (26.2378 us) &lt; ar_fullmesh (45.6459 us) &lt; ar_nhr_oneshot (59.1582 us) &lt; ar_rhd (91.78454 us) | 9/10 | mismatch |
| ndfm4x8 / 256KB | ar_fullmesh (4.524 us) &lt; ar_rhd (10.262 us) &lt; ar_nhr (19.5 us) &lt; ar_ring (21.576 us) &lt; ar_nhr_oneshot (52.53 us) | ar_fullmesh (4.524 us) &lt; ar_rhd (10.26 us) &lt; ar_nhr (19.496 us) &lt; ar_ring (21.576 us) &lt; ar_nhr_oneshot (52.53 us) | ar_fullmesh (4.32774 us) &lt; ar_rhd (10.71072 us) &lt; ar_nhr (20.02252 us) &lt; ar_ring (22.2798 us) &lt; ar_nhr_oneshot (53.6926 us) | 10/10 | match |
| clos8l4s / 256KB | ar_fullmesh (22.08 us) &lt; ar_nhr (54.402 us) &lt; ar_rhd (61.876 us) &lt; ar_ring (80.352 us) &lt; ar_nhr_oneshot (172.496 us) | ar_fullmesh (22.08 us) &lt; ar_nhr (54.392 us) &lt; ar_rhd (61.864 us) &lt; ar_ring (80.352 us) &lt; ar_nhr_oneshot (172.496 us) | ar_fullmesh (16.84412 us) &lt; ar_nhr (32.20656 us) &lt; ar_rhd (35.18564 us) &lt; ar_nhr_oneshot (64.80144 us) &lt; ar_ring (105.78556 us) | 9/10 | mismatch |
| dragonfly32 / 256KB | ar_fullmesh (19 us) &lt; ar_nhr (65.332 us) &lt; ar_rhd (72.806 us) &lt; ar_ring (103.54 us) &lt; ar_nhr_oneshot (227.026 us) | ar_fullmesh (19 us) &lt; ar_nhr (65.321 us) &lt; ar_rhd (72.793 us) &lt; ar_ring (103.54 us) &lt; ar_nhr_oneshot (227.026 us) | ar_fullmesh (15.73446 us) &lt; ar_nhr (39.83424 us) &lt; ar_rhd (51.43796 us) &lt; ar_nhr_oneshot (69.84956 us) &lt; ar_ring (137.17536 us) | 9/10 | mismatch |
| fullmesh32 / 1MB | ar_fullmesh (1.332 us) &lt; ar_nhr (40.736 us) = ar_rhd (40.736 us) &lt; ar_ring (41.292 us) &lt; ar_nhr_oneshot (209.82 us) | ar_fullmesh (1.331 us) &lt; ar_nhr (40.734 us) = ar_rhd (40.734 us) &lt; ar_ring (41.261 us) &lt; ar_nhr_oneshot (209.82 us) | ar_fullmesh (1.39744 us) &lt; ar_nhr (41.67768 us) &lt; ar_rhd (42.25144 us) &lt; ar_ring (42.89736 us) &lt; ar_nhr_oneshot (214.123 us) | 9/10 | mismatch |
| ring32 / 1MB | ar_ring (41.292 us) &lt; ar_nhr (105.508 us) &lt; ar_fullmesh (181.152 us) &lt; ar_rhd (447.592 us) &lt; ar_nhr_oneshot (1300.884 us) | ar_ring (41.261 us) &lt; ar_nhr (105.488 us) &lt; ar_fullmesh (181.016 us) &lt; ar_rhd (447.587 us) &lt; ar_nhr_oneshot (1300.884 us) | ar_ring (42.89736 us) &lt; ar_nhr (101.85832 us) &lt; ar_fullmesh (180.27532 us) &lt; ar_nhr_oneshot (219.5886 us) &lt; ar_rhd (365.12992 us) | 9/10 | mismatch |
| ndfm4x8 / 1MB | ar_fullmesh (17.316 us) &lt; ar_rhd (40.736 us) &lt; ar_nhr (77.498 us) &lt; ar_ring (82.584 us) &lt; ar_nhr_oneshot (209.82 us) | ar_fullmesh (17.303 us) &lt; ar_rhd (40.734 us) &lt; ar_nhr (77.495 us) &lt; ar_ring (82.522 us) &lt; ar_nhr_oneshot (209.82 us) | ar_fullmesh (16.49148 us) &lt; ar_rhd (42.25144 us) &lt; ar_nhr (79.44448 us) &lt; ar_ring (80.38516 us) &lt; ar_nhr_oneshot (214.123 us) | 10/10 | match |
| clos8l4s / 1MB | ar_fullmesh (81.12 us) &lt; ar_nhr (197.926 us) &lt; ar_ring (202.368 us) &lt; ar_rhd (232.92 us) &lt; ar_nhr_oneshot (675.824 us) | ar_fullmesh (81.06 us) &lt; ar_nhr (197.914 us) &lt; ar_ring (202.244 us) &lt; ar_rhd (232.912 us) &lt; ar_nhr_oneshot (675.824 us) | ar_fullmesh (56.54148 us) &lt; ar_nhr (82.79848 us) &lt; ar_rhd (107.29236 us) &lt; ar_ring (137.3918 us) &lt; ar_nhr_oneshot (225.23184 us) | 9/10 | mismatch |
| dragonfly32 / 1MB | ar_fullmesh (68.2 us) &lt; ar_nhr (235.398 us) &lt; ar_ring (256.06 us) &lt; ar_rhd (270.392 us) &lt; ar_nhr_oneshot (887.644 us) | ar_fullmesh (68.15 us) &lt; ar_nhr (235.385 us) &lt; ar_ring (255.905 us) &lt; ar_rhd (270.383 us) &lt; ar_nhr_oneshot (887.644 us) | ar_fullmesh (48.7668 us) &lt; ar_nhr (105.91554 us) &lt; ar_rhd (163.63738 us) &lt; ar_ring (168.6928 us) &lt; ar_nhr_oneshot (230.27996 us) | 9/10 | mismatch |
| fullmesh32 / 4MB | ar_fullmesh (5.264 us) &lt; ar_nhr (162.634 us) = ar_rhd (162.634 us) &lt; ar_ring (163.184 us) &lt; ar_nhr_oneshot (838.97 us) | ar_fullmesh (5.263 us) &lt; ar_nhr (162.632 us) = ar_rhd (162.632 us) &lt; ar_ring (163.153 us) &lt; ar_nhr_oneshot (838.965 us) | ar_fullmesh (5.4648 us) &lt; ar_nhr (166.06784 us) &lt; ar_ring (167.19168 us) &lt; ar_rhd (168.55784 us) &lt; ar_nhr_oneshot (855.8446 us) | 8/10 | mismatch |
| ring32 / 4MB | ar_ring (163.184 us) &lt; ar_nhr (420.076 us) &lt; ar_fullmesh (715.904 us) &lt; ar_rhd (1788.484 us) &lt; ar_nhr_oneshot (5201.614 us) | ar_ring (163.153 us) &lt; ar_nhr (420.059 us) &lt; ar_fullmesh (715.768 us) &lt; ar_rhd (1788.467 us) &lt; ar_nhr_oneshot (5201.583 us) | ar_ring (167.19168 us) &lt; ar_nhr (404.94 us) &lt; ar_nhr_oneshot (861.3102 us) **(missing: ar_fullmesh, ar_rhd)** | 3/3 | inconclusive |
| ndfm4x8 / 4MB | ar_fullmesh (68.432 us) &lt; ar_rhd (162.634 us) &lt; ar_nhr (309.498 us) &lt; ar_ring (326.368 us) &lt; ar_nhr_oneshot (838.97 us) | ar_fullmesh (68.419 us) &lt; ar_rhd (162.632 us) &lt; ar_nhr (309.495 us) &lt; ar_ring (326.306 us) &lt; ar_nhr_oneshot (838.965 us) | ar_fullmesh (65.18368 us) &lt; ar_rhd (168.55784 us) &lt; ar_ring (312.86876 us) &lt; ar_nhr (316.73722 us) &lt; ar_nhr_oneshot (855.8446 us) | 9/10 | mismatch |
| clos8l4s / 4MB | ar_fullmesh (317.04 us) &lt; ar_ring (689.936 us) &lt; ar_nhr (772.024 us) &lt; ar_rhd (917.124 us) &lt; ar_nhr_oneshot (2689.104 us) | ar_fullmesh (316.98 us) &lt; ar_ring (689.812 us) &lt; ar_nhr (772.014 us) &lt; ar_rhd (917.116 us) &lt; ar_nhr_oneshot (2689.088 us) | ar_fullmesh (215.38644 us) &lt; ar_ring (263.47528 us) &lt; ar_nhr (285.25138 us) &lt; ar_rhd (396.24058 us) &lt; ar_nhr_oneshot (866.95344 us) | 10/10 | match |
| dragonfly32 / 4MB | ar_fullmesh (264.8 us) &lt; ar_ring (865.52 us) &lt; ar_nhr (915.666 us) &lt; ar_rhd (1060.766 us) &lt; ar_nhr_oneshot (3530.074 us) | ar_fullmesh (264.75 us) &lt; ar_ring (865.365 us) &lt; ar_nhr (915.654 us) &lt; ar_rhd (1060.756 us) &lt; ar_nhr_oneshot (3530.053 us) | ar_fullmesh (178.468 us) &lt; ar_ring (294.71992 us) &lt; ar_nhr (371.39848 us) &lt; ar_rhd (613.78376 us) &lt; ar_nhr_oneshot (872.00156 us) | 10/10 | match |

严格实测汇总：

| 项目 | 结果 |
|---|---:|
| match block | 5/20 |
| mismatch block | 14/20 |
| inconclusive block | 1/20 |
| 可比较算法对 | 193 |
| 排序一致算法对 | 178 |
| 严格 pairwise agreement | 178/193 = 92.228% |

只统计完整 block 时为 `175/190 = 92.105%`。`ring32 / 4MB` 的 3 个已完成算法 pair 均匹配，但该 block 仍保持 `inconclusive`，不能把部分结果升级为完整五算法排序。

### 5.5 工程墙钟时间

本节的 wallclock 只表示进程执行时间，不等同于 TEN 理论完成时间或 UB 的模拟完成时间。TEN 现在按每个 algorithm case 分别启动进程，并在 1ns 和 0.5ns 下各记录一次；算法排序仍只在相同拓扑和 payload 的五个 case 之间比较。UB 使用 `ub_run_wallclock_seconds`，从 98 个完成 case 的当前 execution log 中重新解析；两个 timeout 没有有效的 UB `run` summary，不纳入数值汇总。构建、输入生成和 trace 解析时间不计入 UB 仿真行。

TEN 计时器在启动单个 TEN 子进程前开始，在 summary 输出校验和结果读取完成后停止，因此包括进程启动、输入加载、路由构造、模型计算、输出写入及 summary 解析；不包括 case 输入生成和 build。32-rank 的每个量子均为 100 次独立 algorithm-case 调用，不是按 topology × payload block 合并调用。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 最小 | 最大 |
|---|---|---:|---:|---:|---:|---:|
| TEN 1ns | 100 个独立 algorithm-case 调用；每次只计算该 case 算法 | 100 | 21.885 s | 0.219 s | 0.147 s | 0.437 s |
| TEN 0.5ns | 100 个独立 algorithm-case 调用；每次只计算该 case 算法 | 100 | 21.075 s | 0.211 s | 0.144 s | 0.427 s |
| UB 仿真 | 98 个已完成 case；2 个 timeout | 98 | 512.963 s | 5.234 s | 0.405 s | 33.364 s |

在与 UB 都有有效 run-only 时间的 98 个 case 上，TEN 1ns 的配对总时间为 `21.311843 s`、平均 `0.217468 s/case`，因此 `UB/TEN = 24.069x`；TEN 0.5ns 的配对总时间为 `20.502027 s`、平均 `0.209204 s/case`，因此 `UB/TEN = 25.020x`。该比值不是通信加速比，而是独立进程执行成本的参考；两个 timeout 不用右删失值替代。新的 200 次 TEN 调用均未启动 ns-3 仿真，且独立 case 的 `total_time_ns` 与同一拓扑和 payload 下汇总出的排序结果逐项一致。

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
| TEN 参数 | capacity_slots=1，action-store-and-forward，中间缓冲无限，phase-DAG critical path；每个 flow 由 UB-compatible HASH 从等价最短候选中确定性选择一条物理路径 |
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

`dragonfly256-custom` 是 custom Dragonfly-like realization，`canonical_dragonfly=false`，不能将其表述为严格 canonical Dragonfly-256。路由表保留等价最短候选，TEN 与 UB 均按 `ub_hash_per_flow` 在每个交换节点选择一条物理路径；不使用 ECMP、multipath、packet spray，也不进行拥塞自适应换路。

256-rank 路由输入校验显示：fullmesh256、ring256、ndfm16x16 的每个逐跳规则只有一个等价最短候选；clos32l8s 有 7,936 个多候选规则，最大候选数为 8；dragonfly256-custom 有 7,312 个多候选规则，最大候选数为 6。两种有交换结构的拓扑因此包含固定 HASH 候选分布，但每个已解析 flow 仍只有一条实际物理路径。

### 6.3 执行和安全检查

- 100/100 个 case 通过 prepare-only 输入验证；
- TEN 预测记录为 300 条（100 case × 1ns、10ns、100ns），对应 300 次独立的单算法子进程调用，不是 20 个 block 调用；预测先于 UB 仿真完成并冻结；
- 路由契约验证通过：等价最短候选、`ub_hash_per_flow`、`UseShortestPaths=true` 和 `UsePacketSpray=false` 均被记录并复核；
- UB 完成 93/100 个 case，7 个 case 为 timeout，无普通 failed case；
- timeout case 为 `dragonfly256-custom__ar_fullmesh__16MB`、`dragonfly256-custom__ar_rhd__16MB`、`ring256__ar_fullmesh__16MB`、`ring256__ar_fullmesh__4MB`、`ring256__ar_nhr__16MB`、`ring256__ar_rhd__16MB` 和 `ring256__ar_rhd__4MB`；其中部分重点重跑使用 3600s，其余使用 1800s watchdog；
- 受 timeout 影响的 block 为 ring256/4MB、ring256/16MB 和 dragonfly256-custom/16MB，共 3/20 个 block 不完整；
- 最终证据只保留 TaskTrace；`task_statistics.csv` 和 `throughput.csv` 作为解析摘要保留；
- timeout case 没有被写入伪造的 UB 完成时间，涉及缺失算法的 pair 标记为不可比较。

### 6.4 实验结果矩阵

下表中的 `a < b` 表示完成时间更小，`=` 表示精确 tie。三列 TEN 时间均由 `ten_predicted_completion_time_ns` 换算为 us；UB 实测值取 `task_statistics.csv` 的 `max(taskCompletesTime(us))`。matched pairs 列按 `1ns; 10ns; 100ns` 顺序记录。完整 block 的状态按 TEN 1ns 主结果与 UB 的 10 个 pairwise 比较确定：10/10 为 match，否则为 mismatch；timeout 或缺失算法为 inconclusive。对于不完整 block，只列出已完成算法的实测排序，并在 UB 实测排序中用粗体标出缺失算法；该 block 不作为完整排序结论。所有 tie 均原样保留。

| block | TEN 1ns 排序（完成时间，us） | TEN 10ns 排序（完成时间，us） | TEN 100ns 排序（完成时间，us） | UB 实测排序（完成时间，us） | matched pairs（1/10/100ns） | 状态 |
|---|---|---|---|---|---|---|
| fullmesh256 / 64KB | ar_fullmesh (0.032 us) < ar_nhr (2.778 us) = ar_rhd (2.778 us) < ar_ring (8.16 us) < ar_nhr_oneshot (21.136 us) | ar_fullmesh (0.04 us) < ar_nhr (2.88 us) = ar_rhd (2.88 us) < ar_ring (10.2 us) < ar_nhr_oneshot (21.28 us) | ar_fullmesh (0.2 us) < ar_nhr (3.6 us) = ar_rhd (3.6 us) < ar_nhr_oneshot (22.4 us) < ar_ring (51 us) | ar_fullmesh (0.06024 us) < ar_nhr (3.03684 us) < ar_rhd (3.05668 us) < ar_ring (15.67616 us) < ar_nhr_oneshot (21.736 us) | 9/10; 9/10; 8/10 | mismatch |
| ring256 / 64KB | ar_ring (8.16 us) < ar_nhr (15.948 us) < ar_rhd (229.02 us) < ar_fullmesh (264.192 us) < ar_nhr_oneshot (673.71 us) | ar_ring (10.2 us) < ar_nhr (19.18 us) < ar_rhd (231.2 us) < ar_fullmesh (330.24 us) < ar_nhr_oneshot (678.3 us) | ar_ring (51 us) < ar_nhr (54.2 us) < ar_rhd (249.4 us) < ar_nhr_oneshot (714 us) < ar_fullmesh (1651.2 us) | ar_ring (15.67616 us) < ar_nhr (22.30688 us) < ar_nhr_oneshot (73.64432 us) < ar_rhd (163.2328 us) < ar_fullmesh (172.7984 us) | 8/10; 8/10; 9/10 | mismatch |
| ndfm16x16 / 64KB | ar_fullmesh (0.864 us) < ar_rhd (2.778 us) < ar_nhr (5.318 us) < ar_ring (16.32 us) < ar_nhr_oneshot (21.136 us) | ar_fullmesh (1.08 us) < ar_rhd (2.88 us) < ar_nhr (5.46 us) < ar_ring (20.4 us) < ar_nhr_oneshot (21.28 us) | ar_rhd (3.6 us) < ar_fullmesh (5.4 us) < ar_nhr (6.4 us) < ar_nhr_oneshot (22.4 us) < ar_ring (102 us) | ar_fullmesh (0.56436 us) < ar_rhd (3.05668 us) < ar_nhr (5.66076 us) < ar_nhr_oneshot (21.736 us) < ar_ring (29.97592 us) | 9/10; 9/10; 9/10 | mismatch |
| clos32l8s / 64KB | ar_fullmesh (18 us) < ar_nhr (23.565 us) < ar_rhd (26.068 us) < ar_nhr_oneshot (75.892 us) < ar_ring (338.64 us) | ar_fullmesh (22.2 us) < ar_nhr (24.27 us) < ar_rhd (26.58 us) < ar_nhr_oneshot (76.36 us) < ar_ring (346.8 us) | ar_nhr (29 us) < ar_rhd (29.6 us) < ar_nhr_oneshot (80 us) < ar_fullmesh (106.2 us) < ar_ring (510 us) | ar_fullmesh (7.75282 us) < ar_nhr (28.24716 us) < ar_rhd (29.99752 us) < ar_nhr_oneshot (39.92684 us) < ar_ring (670.914 us) | 10/10; 10/10; 7/10 | match |
| dragonfly256-custom / 64KB | ar_fullmesh (19.872 us) < ar_nhr (31.654 us) < ar_rhd (33.988 us) < ar_nhr_oneshot (78.934 us) < ar_ring (448.8 us) | ar_fullmesh (24.44 us) < ar_nhr (32.82 us) < ar_rhd (34.68 us) < ar_nhr_oneshot (79.42 us) < ar_ring (459 us) | ar_rhd (38.6 us) < ar_nhr (40.6 us) < ar_nhr_oneshot (83.2 us) < ar_fullmesh (115.8 us) < ar_ring (663 us) | ar_fullmesh (12.65826 us) < ar_nhr (36.97732 us) < ar_rhd (37.6694 us) < ar_nhr_oneshot (40.93572 us) < ar_ring (889.8559 us) | 10/10; 10/10; 6/10 | match |
| fullmesh256 / 256KB | ar_fullmesh (0.062 us) < ar_nhr (10.61 us) = ar_rhd (10.61 us) < ar_ring (15.81 us) < ar_nhr_oneshot (84.048 us) | ar_fullmesh (0.08 us) < ar_nhr (10.72 us) = ar_rhd (10.72 us) < ar_ring (20.4 us) < ar_nhr_oneshot (84.16 us) | ar_fullmesh (0.2 us) < ar_nhr (11.4 us) = ar_rhd (11.4 us) < ar_ring (51 us) < ar_nhr_oneshot (84.8 us) | ar_fullmesh (0.09096 us) < ar_nhr (11.01644 us) < ar_rhd (11.14372 us) < ar_ring (23.50976 us) < ar_nhr_oneshot (85.90816 us) | 9/10; 9/10; 9/10 | mismatch |
| ring256 / 256KB | ar_ring (15.81 us) < ar_nhr (47.204 us) < ar_fullmesh (511.872 us) < ar_rhd (900.106 us) < ar_nhr_oneshot (2679.03 us) | ar_ring (20.4 us) < ar_nhr (51.48 us) < ar_fullmesh (660.48 us) < ar_rhd (903.84 us) < ar_nhr_oneshot (2682.6 us) | ar_ring (51 us) < ar_nhr (74.2 us) < ar_rhd (932.6 us) < ar_fullmesh (1651.2 us) < ar_nhr_oneshot (2703 us) | ar_ring (23.50976 us) < ar_nhr (53.72072 us) < ar_nhr_oneshot (137.7942 us) < ar_fullmesh (424.7737 us) < ar_rhd (633.6559 us) | 8/10; 8/10; 7/10 | mismatch |
| ndfm16x16 / 256KB | ar_fullmesh (1.674 us) < ar_rhd (10.61 us) < ar_nhr (20.524 us) < ar_ring (31.62 us) < ar_nhr_oneshot (84.048 us) | ar_fullmesh (2.16 us) < ar_rhd (10.72 us) < ar_nhr (20.68 us) < ar_ring (40.8 us) < ar_nhr_oneshot (84.16 us) | ar_fullmesh (5.4 us) < ar_rhd (11.4 us) < ar_nhr (21.8 us) < ar_nhr_oneshot (84.8 us) < ar_ring (102 us) | ar_fullmesh (1.39628 us) < ar_rhd (11.14372 us) < ar_nhr (21.1366 us) < ar_ring (45.64312 us) < ar_nhr_oneshot (85.90816 us) | 10/10; 10/10; 9/10 | match |
| clos32l8s / 256KB | ar_fullmesh (33.75 us) < ar_nhr (62.199 us) < ar_rhd (80.078 us) < ar_nhr_oneshot (280.356 us) < ar_ring (369.24 us) | ar_fullmesh (43.2 us) < ar_nhr (62.9 us) < ar_rhd (80.6 us) < ar_nhr_oneshot (280.72 us) < ar_ring (387.6 us) | ar_nhr (67.1 us) < ar_rhd (84.4 us) < ar_fullmesh (106.2 us) < ar_nhr_oneshot (282.8 us) < ar_ring (510 us) | ar_fullmesh (17.4832 us) < ar_nhr (44.50768 us) < ar_rhd (66.99184 us) < ar_nhr_oneshot (104.0866 us) < ar_ring (702.2485 us) | 10/10; 10/10; 8/10 | match |
| dragonfly256-custom / 256KB | ar_fullmesh (37.126 us) < ar_nhr (87.112 us) < ar_rhd (110.58 us) < ar_nhr_oneshot (291.262 us) < ar_ring (487.05 us) | ar_fullmesh (47.28 us) < ar_nhr (88.17 us) < ar_rhd (111.28 us) < ar_nhr_oneshot (291.64 us) < ar_ring (510 us) | ar_nhr (94.8 us) < ar_fullmesh (115.8 us) < ar_rhd (116.4 us) < ar_nhr_oneshot (293.8 us) < ar_ring (663 us) | ar_fullmesh (27.83212 us) < ar_nhr (70.19356 us) < ar_rhd (98.83764 us) < ar_nhr_oneshot (105.098 us) < ar_ring (928.4946 us) | 10/10; 10/10; 9/10 | match |
| fullmesh256 / 4MB | ar_fullmesh (0.676 us) < ar_nhr (167.284 us) = ar_rhd (167.284 us) < ar_ring (172.38 us) < ar_nhr_oneshot (1342.352 us) | ar_fullmesh (0.68 us) < ar_nhr (167.38 us) = ar_rhd (167.38 us) < ar_ring (173.4 us) < ar_nhr_oneshot (1342.4 us) | ar_fullmesh (0.8 us) < ar_nhr (168 us) = ar_rhd (168 us) < ar_ring (204 us) < ar_nhr_oneshot (1342.4 us) | ar_fullmesh (0.71968 us) < ar_nhr (170.8119 us) < ar_rhd (173.4242 us) < ar_ring (182.5862 us) < ar_nhr_oneshot (1369.351 us) | 9/10; 9/10; 9/10 | mismatch |
| ring256 / 4MB | ar_ring (172.38 us) < ar_nhr (676.396 us) < ar_fullmesh (5581.056 us) < ar_rhd (14321.78 us) < ar_nhr_oneshot (42787.47 us) | ar_ring (173.4 us) < ar_nhr (678.44 us) < ar_fullmesh (5614.08 us) < ar_rhd (14325.04 us) < ar_nhr_oneshot (42789 us) | ar_ring (204 us) < ar_nhr (704.8 us) < ar_fullmesh (6604.8 us) < ar_rhd (14339.6 us) < ar_nhr_oneshot (42789 us) | ar_ring (182.5862 us) < ar_nhr (653.8657 us) < ar_nhr_oneshot (1421.215 us) **(missing: ar_fullmesh, ar_rhd)** | 3/3; 3/3; 3/3 | inconclusive |
| ndfm16x16 / 4MB | ar_fullmesh (18.252 us) < ar_rhd (167.284 us) < ar_nhr (324.654 us) < ar_ring (344.76 us) < ar_nhr_oneshot (1342.352 us) | ar_fullmesh (18.36 us) < ar_rhd (167.38 us) < ar_nhr (324.8 us) < ar_ring (346.8 us) < ar_nhr_oneshot (1342.4 us) | ar_fullmesh (21.6 us) < ar_rhd (168 us) < ar_nhr (325.6 us) < ar_ring (408 us) < ar_nhr_oneshot (1342.4 us) | ar_fullmesh (18.44882 us) < ar_rhd (173.4242 us) < ar_nhr (332.0397 us) < ar_ring (358.6143 us) < ar_nhr_oneshot (1369.351 us) | 10/10; 10/10; 10/10 | match |
| clos32l8s / 4MB | ar_fullmesh (356.1 us) < ar_nhr (835.127 us) < ar_ring (995.52 us) < ar_rhd (1160.202 us) < ar_nhr_oneshot (4369.844 us) | ar_fullmesh (358.2 us) < ar_nhr (835.75 us) < ar_ring (999.6 us) < ar_rhd (1160.74 us) < ar_nhr_oneshot (4370 us) | ar_fullmesh (421.2 us) < ar_nhr (840 us) < ar_ring (1122 us) < ar_rhd (1163.6 us) < ar_nhr_oneshot (4370 us) | ar_fullmesh (205.3552 us) < ar_nhr (353.0712 us) < ar_rhd (803.1855 us) < ar_ring (955.3528 us) < ar_nhr_oneshot (1387.53 us) | 9/10; 9/10; 9/10 | mismatch |
| dragonfly256-custom / 4MB | ar_fullmesh (388.948 us) < ar_nhr (1204.307 us) < ar_ring (1269.9 us) < ar_rhd (1642.898 us) < ar_nhr_oneshot (4538.038 us) | ar_fullmesh (391.24 us) < ar_nhr (1205.43 us) < ar_ring (1275 us) < ar_rhd (1643.64 us) < ar_nhr_oneshot (4538.2 us) | ar_fullmesh (460 us) < ar_nhr (1213.2 us) < ar_ring (1428 us) < ar_rhd (1647.4 us) < ar_nhr_oneshot (4538.2 us) | ar_fullmesh (335.576 us) < ar_nhr (742.4073 us) < ar_ring (1214.795 us) < ar_nhr_oneshot (1388.541 us) < ar_rhd (1388.847 us) | 9/10; 9/10; 9/10 | mismatch |
| fullmesh256 / 16MB | ar_fullmesh (2.642 us) < ar_nhr (668.636 us) = ar_rhd (668.636 us) < ar_ring (673.71 us) < ar_nhr_oneshot (5368.88 us) | ar_fullmesh (2.66 us) < ar_nhr (668.74 us) = ar_rhd (668.74 us) < ar_ring (678.3 us) < ar_nhr_oneshot (5368.96 us) | ar_fullmesh (2.8 us) < ar_nhr (669.2 us) = ar_rhd (669.2 us) < ar_ring (714 us) < ar_nhr_oneshot (5369.6 us) | ar_fullmesh (2.75296 us) < ar_nhr (682.2104 us) < ar_rhd (693.037 us) < ar_ring (693.475 us) < ar_nhr_oneshot (5476.37 us) | 9/10; 9/10; 9/10 | mismatch |
| ring256 / 16MB | ar_ring (673.71 us) < ar_nhr (2689.634 us) < ar_fullmesh (21812.35 us) < ar_rhd (57270.87 us) < ar_nhr_oneshot (171133.1 us) | ar_ring (678.3 us) < ar_nhr (2693.74 us) < ar_fullmesh (21960.96 us) < ar_rhd (57273.86 us) < ar_nhr_oneshot (171135.6 us) | ar_ring (714 us) < ar_nhr (2722.4 us) < ar_fullmesh (23116.8 us) < ar_rhd (57280 us) < ar_nhr_oneshot (171156 us) | ar_ring (693.475 us) < ar_nhr_oneshot (5528.233 us) **(missing: ar_fullmesh, ar_nhr, ar_rhd)** | 1/1; 1/1; 1/1 | inconclusive |
| ndfm16x16 / 16MB | ar_fullmesh (71.334 us) < ar_rhd (668.636 us) < ar_nhr (1297.868 us) < ar_ring (1347.42 us) < ar_nhr_oneshot (5368.88 us) | ar_fullmesh (71.82 us) < ar_rhd (668.74 us) < ar_nhr (1298.02 us) < ar_ring (1356.6 us) < ar_nhr_oneshot (5368.96 us) | ar_fullmesh (75.6 us) < ar_rhd (669.2 us) < ar_nhr (1298.6 us) < ar_ring (1428 us) < ar_nhr_oneshot (5369.6 us) | ar_fullmesh (73.1165 us) < ar_rhd (693.037 us) < ar_nhr (1325.414 us) < ar_ring (1380.381 us) < ar_nhr_oneshot (5476.37 us) | 10/10; 10/10; 10/10 | match |
| clos32l8s / 16MB | ar_fullmesh (1388.25 us) < ar_ring (3000.84 us) < ar_nhr (3308.464 us) < ar_rhd (4616.584 us) < ar_nhr_oneshot (17456.06 us) | ar_fullmesh (1397.7 us) < ar_ring (3019.2 us) < ar_nhr (3309.15 us) < ar_rhd (4617.08 us) < ar_nhr_oneshot (17456.32 us) | ar_fullmesh (1471.2 us) < ar_ring (3162 us) < ar_nhr (3312.3 us) < ar_rhd (4618.6 us) < ar_nhr_oneshot (17458.4 us) | ar_fullmesh (797.5102 us) < ar_nhr (1338.932 us) < ar_ring (1475.868 us) < ar_rhd (3165.882 us) < ar_nhr_oneshot (5494.548 us) | 9/10; 9/10; 9/10 | mismatch |
| dragonfly256-custom / 16MB | ar_fullmesh (1515.466 us) < ar_ring (3776.55 us) < ar_nhr (4778.651 us) < ar_rhd (6546.328 us) < ar_nhr_oneshot (18127.57 us) | ar_fullmesh (1525.78 us) < ar_ring (3799.5 us) < ar_nhr (4779.82 us) < ar_rhd (6547.06 us) < ar_nhr_oneshot (18127.84 us) | ar_fullmesh (1606 us) < ar_ring (3978 us) < ar_nhr (4785.2 us) < ar_rhd (6549.6 us) < ar_nhr_oneshot (18130 us) | ar_ring (2234.686 us) < ar_nhr (2962.226 us) < ar_nhr_oneshot (5495.559 us) **(missing: ar_fullmesh, ar_rhd)** | 3/3; 3/3; 3/3 | inconclusive |

### 6.5 工程墙钟时间

本节 wallclock 只表示进程执行时间，不等同于 TEN 理论完成时间或 UB 的模拟完成时间。TEN 按 case 分别记录 1ns、10ns、100ns 预测进程时间；UB 使用 `ub_run_wallclock_seconds`，即 UB 仿真程序完成计算所需的 run-only 时间。构建和输入生成时间不计入，trace 解析时间也不计入 UB run-only；timeout case 没有有效的 UB wallclock。下表只汇总双方都成功的 93 个配对 case。

TEN 的每条记录从对应量子下单个子进程启动前计时，到 summary 输出校验和预测结果读取完成后停止，因此包含进程启动、输入/路由加载、TEN 计算和摘要解析；不包含 case 输入生成或 build。100 × 3 的 300 条记录是独立 case-level 调用。UB 的 run-only 从 UB 仿真计算启动到仿真程序结束，排除输入生成、build 和 trace 解析；两者均不把模型完成时间或模拟虚拟时间当作 wallclock。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 最小 | 最大 |
|---|---|---:|---:|---:|---:|---:|
| TEN 1ns | 93 个配对成功 case | 93 | 784.514 s | 8.436 s | 1.461 s | 130.764 s |
| TEN 10ns | 93 个配对成功 case | 93 | 749.798 s | 8.062 s | 1.314 s | 124.769 s |
| TEN 100ns | 93 个配对成功 case | 93 | 767.079 s | 8.248 s | 1.194 s | 126.547 s |
| UB 仿真 | 93 个已完成 case；7 个 timeout | 93 | 5219.332 s | 56.122 s | 0.924 s | 611.029 s |

作为完整矩阵的附加记录，TEN 全部 100 个 case 的总 wallclock 为：1ns `1077.856s`、10ns `1036.564s`、100ns `1052.224s`；这些总量不与 93-case UB 配对平均混用。对 93 个配对 case，`UB/TEN` 的总时间比为：1ns `6.653x`、10ns `6.961x`、100ns `6.804x`；逐 case 比值的算术平均分别为 `8.589x`、`9.205x`、`9.557x`。这些比值只反映当前工具执行成本，不是通信加速比。

### 6.6 256-Rank 结果记录

严格实测视图下，UB 的 20 个 topology × payload block 中，17 个 block 的五种算法全部完成，3 个 block 因 timeout 不完整。7 个 timeout case 仍保留在矩阵和失败清单中；它们导致 23 个理论 pair 不可比较，因此严格实测视图的分母为 `200 - 23 = 177`，而不是用 timeout 值替代完成时间。

| TEN 结果 | 匹配 pair | 可比较 pair | 严格一致率 |
|---|---:|---:|---:|
| TEN 1ns（主结果） | 165 | 177 | 93.220% |
| TEN 10ns（敏感性） | 165 | 177 | 93.220% |
| TEN 100ns（敏感性） | 153 | 177 | 86.441% |

TEN 的 1ns/10ns 排序在 20/20 个 block、200/200 个 pair 上稳定；1ns/100ns 在 11/20 个 block、184/200 个 pair 上稳定；三种量子全部稳定的 block 为 11/20。fullmesh256 的 `ar_nhr = ar_rhd` 是反复出现的精确 tie，表中保留 tie，不按 UB 排序强行打破。主结论是相对算法排序的一致性，而不是 TEN 对绝对 UB 完成时间的准确预测。

本节的可复核明细保存在 `scratch/20260811-ten-256rank-ranking-validation/analysis/`：`ten_analysis_report.md`、`ten_pairwise_agreement.csv`、`ten_all_three_stability.csv`、`ten_wallclock_summary.csv`、`ten_potential_ties.csv` 及 `ten_blocks/` 下的逐 block 结果；UB 的 case 状态、run log 和摘要文件保留在对应 `cases/` 与 `simulation/ub-run-results-mtp1/` 目录。

## 七、两个实验的统一分析

### 7.1 相对排序能力

两个规模的主要结论都以同一 topology × payload block 内的算法相对排序为中心，而不是以 TEN 与 UB 的绝对完成时间是否相等为中心。主结果统一采用 TEN 1ns 与单线程 UB 的严格实测视图；TEN tie 不被人为打破，timeout、failed 和 incomplete case 不伪造完成时间。

| 实验 | TEN 结果 | 匹配 pair | 可比较 pair | 严格一致率 |
|---|---|---:|---:|---:|
| 32-rank | 1ns 主结果 | 178 | 193 | 92.228% |
| 256-rank | 1ns 主结果 | 165 | 177 | 93.220% |
| 256-rank | 10ns 敏感性 | 165 | 177 | 93.220% |
| 256-rank | 100ns 敏感性 | 153 | 177 | 86.441% |

两个规模必须作为两个独立实验报告，不能把 pair 放入同一个分母后再计算“总体准确率”。32-rank 主结果为 `178/193 = 92.228%`，严格 mismatch 为 15 个；若只保留完整 block，则为 `175/190 = 92.105%`。256-rank 主结果为 `165/177 = 93.220%`，严格 mismatch 为 12 个。跨规模分析只用于判断某种 mismatch 机制是否重复出现，不产生合并后的主结果或普适“预测正确概率”。

### 7.2 Mismatch 的集中分布

两个实验的严格 mismatch 都不是均匀分布，但应分别统计：

| 拓扑家族 | 32-rank mismatch / 可比较 pair | 32-rank mismatch 比例 | 256-rank mismatch / 可比较 pair | 256-rank mismatch 比例 |
|---|---:|---:|---:|---:|
| FullMesh | 5/40 | 12.50% | 4/40 | 10.00% |
| Ring | 3/33 | 9.09% | 4/24 | 16.67% |
| ND-FullMesh | 1/40 | 2.50% | 1/40 | 2.50% |
| Clos | 3/40 | 7.50% | 2/40 | 5.00% |
| custom Dragonfly-like | 3/40 | 7.50% | 1/33 | 3.03% |

算法参与度也分别计算。32-rank 的 15 个 mismatch 中，`ar_rhd` 涉及 12 个、`ar_nhr` 7 个、`ar_ring` 6 个、`ar_nhr_oneshot` 5 个，`ar_fullmesh` 没有参与；256-rank 的 12 个 mismatch 中，`ar_rhd` 涉及 8 个、`ar_nhr_oneshot` 6 个、`ar_nhr` 5 个、`ar_ring` 3 个、`ar_fullmesh` 2 个。这里的“涉及”按一个 mismatch 的两个端点分别计数，因此每个实验内的算法计数之和大于该实验的 mismatch 数。

其中两个模式在两个实验中独立复现，但 32-rank 的 timeout 使 Ring 模式只在 3 个完整 payload block 中可比较：

1. FullMesh 上 `ar_nhr = ar_rhd`：32-rank 和 256-rank 各有 4 个，对应各自的四个 payload。TEN 给出精确 tie，UB 则稳定测得 `ar_nhr < ar_rhd`。它们属于“模型 tie 对 UB 严格次序”，不是 TEN 给出相反赢家。
2. Ring 上 `ar_nhr_oneshot` 与 `ar_rhd`：32-rank 有 3 个完整 block 可比较；256-rank 在 64KB 和 256KB 两个完整 block 中观察到该翻转，4MB 和 16MB block 因 timeout 只能保留为不可比较。TEN 稳定预测 `ar_rhd < ar_nhr_oneshot`，UB 在可比较的完整 block 中测得 `ar_nhr_oneshot < ar_rhd`，属于严格顺序翻转。

32-rank 的 15 个 mismatch 中有 4 个是 TEN tie 与 UB 严格次序之间的差异，另有 11 个严格顺序翻转；256-rank 分别为 4 个和 8 个。解释结果时应把这两类分开，而不是合并成一个总数。

### 7.3 已排除的主要因素

首先，mismatch 不是由 TEN 和 UB 使用了不同的 AllReduce 逻辑 schedule 导致。`ten_phase_model.py::build_collective_plan()` 直接调用生成 `traffic.csv` 的同一套 `generate_logic_comm_pairs()` 和算法 schedule builder，并检查两者的 phase/pair projection 完全一致；TEN 和 UB 输入也都要求一个 phase 的全部 task 完成后才释放下一 phase。

其次，当前主矩阵中的 mismatch 不能归因于算法专属地修改路由或运行时自适应换路。32-rank 的 100 个 case 全部通过当前 routing contract 校验；256-rank 的 100 个 case 全部通过 `routing_contract` 校验，同一拓扑的 case 使用相同 `routing_hash` 和相同候选生成规则。FullMesh、Ring 和 ND-FullMesh 的逐跳候选确实只有一个；但 Clos 和 Dragonfly-like 保留了多条等价最短候选（32-rank 分别为 224/324 个多候选规则，256-rank 分别为 7,936/7,312 个，最大候选数分别为 4/5 和 8/6）。TEN 与 UB 都按固定的 `ub_hash_per_flow` 选择每个 flow 的一条实际物理路径，不使用 multipath、ECMP、packet spray 或拥塞自适应换路。因此 HASH 候选分布仍可能改变 Clos/Dragonfly-like 的共享链路负载，但它是预先冻结且算法间不变的输入因素，不能简单写成“没有候选路径”。

再次，两个主要重复模式不是时间量子偶然换序。FullMesh 的 NHR/RHD tie 以及 Ring 的 oneshot/RHD 翻转在 256-rank 的 1ns、10ns、100ns 下关系均不变；32-rank 的 1ns/0.5ns 排序也全部稳定。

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

排除上述两个重复模式后，32-rank 还剩 8 个 mismatch，256-rank 还剩 12 个；它们主要出现在共享交换结构或相对接近的算法对上。TEN 的调度器为每条有向物理链路配置一个 action lane，并按 `unlock_score`、剩余路径时间、路径长度和 `action_id` 确定性选择整个 action；中间 buffer 为 unbounded。UB 则按 4KB packet 在 ingress queue 间 round-robin，并由 CBFC credit、有限队列、packet/transaction ACK 和实际到达次序共同决定发送时机。Clos/Dragonfly-like 中固定 HASH 候选分布还会把不同算法的 action 映射到不同的共享 uplink/global-link 热点；这会与上述 packet/credit 调度差异叠加。两者的资源竞争粒度不同。

不同算法产生的 task 数也相差几个数量级：

| rank 数 | `ar_fullmesh` / `ar_ring` | `ar_nhr` / `ar_rhd` | `ar_nhr_oneshot` |
|---:|---:|---:|---:|
| 32 | 1,984 | 320 | 62 |
| 256 | 130,560 | 4,096 | 510 |

因此，稀疏长流从 packet pipeline 获益，密集小流更容易受端口仲裁、ACK、队列和 CBFC backpressure 影响。该差异能够解释为什么 Clos 上 `ar_fullmesh` 相对 oneshot、RHD 或 NHR 的局部次序会变化，也能解释 custom Dragonfly-like 中不同 peer permutation 对固定 global-link 热点的敏感性。ND-FullMesh 在 32-rank 中为 1/40 个 mismatch，在 256-rank 中为 1/40 个，两个实验都表明规则化、较多直连的拓扑更接近 TEN 当前的 action/link 抽象。

不过，最终证据只保留 TaskTrace 及其 `task_statistics.csv`、`throughput.csv` 摘要，没有 PortTrace、PacketTrace 或 queue/credit 事件。TaskTrace 可以证明完成次序发生了变化，却不能单独定位某个 Clos uplink、Dragonfly global link、ACK 或 CBFC stall 是唯一根因。因此，本节对 32-rank 剩余 8 个和 256-rank 剩余 12 个 mismatch 的解释属于“代码支持且与分布一致的机制假设”，不能升级为端口级已验证根因。

### 7.7 时间量子稳定性

32-rank 实验的 1ns/0.5ns 排序在 20 个 block 中全部稳定。256-rank 的 1ns/10ns 排序在 20/20 个 block 稳定，1ns/100ns 在 11/20 个 block 稳定，三种 quantum 全部稳定的 block 为 11/20。

因此，1ns 仍作为两个实验的主结果量子，但 256-rank 中不能把 10ns 或 100ns 的排序变化简单当作数值噪声。变化必须作为敏感性结果记录；当算法对非常接近时，应继续使用更细量子或标记为不稳定，而不能为了匹配 UB 选择量子。与此同时，两个跨规模重复 mismatch 在各自敏感性量子下都保持关系不变，说明它们主要来自模型语义，而不是量化舍入。

### 7.8 Wallclock 与模型完成时间的边界

两个实验都必须区分 TEN/UB 的进程 wallclock 与模型完成时间。TEN 的 `total_time_ns` 和 UB 的 `taskCompletesTime(us)` 用于排序比较；wallclock 只表示机器运行程序所需时间，不代表网络完成时间、模拟虚拟时间或算法复杂度证明。

32-rank 的 TEN 现在按 case 独立计时：1ns 的 100 个调用总计 `21.885s`，0.5ns 的 100 个调用总计 `21.075s`。与 UB 都有有效 run-only 时间的 98 个 case 上，`UB/TEN` 分别为 1ns `24.069x`、0.5ns `25.020x`；这只是工具执行成本参照，不是通信加速比。32-rank 的主排序仍是 1ns，0.5ns 仅用于收敛检查。

256-rank 配对结果中，TEN 1ns、10ns、100ns 的平均进程 wallclock 分别为 8.436s、8.062s、8.248s，UB `ub_run_wallclock_seconds` 平均为 56.122s；逐 case 的平均 `UB/TEN` 分别为 8.589x、9.205x、9.557x。这个差异只能说明当前实现的执行成本不同，不能直接推导 TEN 的理论排序错误或绝对时间准确。

### 7.9 模型边界、证据边界与统一结论

TEN 与 UB 不是同一个模型。TEN 不包含 packetization、MTU、packet pipeline、transport completion、transport ACK、transaction ACK、CNP、PFC、CBFC、重传、拥塞控制和有限协议队列；UB 侧固定使用 CBFC、SP、HASH、UseShortestPaths=true、UsePacketSpray=false、EnableRetrans=false。两者的差异必须作为模型边界写入结论，不能隐藏。

最终排序证据只使用 TaskTrace 派生的 `task_statistics.csv` 和 `throughput.csv` 摘要；PortTrace、PacketTrace 和其他 trace 不作为最终证据。32-rank 的 `ring32__ar_fullmesh__4MB` 和 `ring32__ar_rhd__4MB` 为 timeout，影响 `ring32 / 4MB` block；256-rank 的 7 个 timeout 影响 3 个 block。这些 case 均保留原状态，相关 pair 只记为不可比较，不使用右删失值替代严格实测结果。`dragonfly32` 和 `dragonfly256-custom` 都是 custom Dragonfly-like realization，`canonical_dragonfly=false`，不能将其结果推广为 canonical Dragonfly 的一般结论。

两个实验分别支持同一方向的结论：32-rank 的严格 pairwise agreement 为 `178/193 = 92.228%`，256-rank 为 `165/177 = 93.220%`；它们各自在本实验矩阵内表明，TEN 能在固定 schedule、固定 per-flow HASH 路径选择（每个 flow 最终一条物理路径）和当前 action-level 资源模型下提供有用的拓扑感知 AllReduce 相对排序预测。两个比例不合并为总体准确率。跨规模重复出现的 mismatch 则标出了共同的模型改进方向，即 packet-level pipeline、反向 ACK 流量以及共享交换结构中的 packet/credit 调度，同时应进一步检查 Clos/Dragonfly-like 的固定候选负载分布。当前证据不支持把 TEN `totalTime` 当作 UB 绝对完成时间的精确替代，也不允许根据 UB 结果反向拟合 TEN 参数。

## 八、A7 两 Pod、144-Rank 排序验证实验

### 8.1 实验目的

本实验把同一组五种 AllReduce 算法放到 `a7_l1_in_rack(2).py` 对应的两 Pod A7 拓扑上，检验新版 HASH-aware TEN 是否能在具有大量等价平面和并行物理链路的拓扑上复现 UB 的相对算法排序。目标仍是比较 TEN 预测完成时间与 UB 模拟完成时间的相对顺序，不要求两者绝对数值相等；同时单独记录工具进程 wallclock，不能把它混入排序指标。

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
| TEN 参数 | 1ns、capacity_slots=1、`ub_hash_per_flow`、HASH、`UseShortestPaths=true`、`UsePacketSpray=false`、RTP、priority=7、action-store-and-forward、中间缓冲无限、phase-DAG critical path |
| UB 运行 profile | 单线程 `mtp_threads=1`、`dependency_visibility_delay=0ns`、`RngRun=10`、串行执行、单 case timeout 2h |
| 主指标 | 同一 payload block 内的 pairwise ordering agreement |
| UB 排序指标 | `task_statistics.csv` 中 `max(taskCompletesTime(us))` |
| TEN 输出 profile | 默认 `summary`；完整诊断仅在显式 `debug` profile 下写入 `debug/ten_diagnostics.json` |
| TEN runner 轮询 | `POLL_INTERVAL_SECONDS=0.05`；仅影响进程 wallclock 检测延迟，不影响 TEN modeled completion time |

拓扑输入严格保持 A7 脚本的两 Pod 推导结果：每个 Pod 有 72 个 NPU，每个 NPU 分别连接 28 个平面的 L1；每个 L1 的 144 个端口中，72 个连接本 Pod 的 NPU，另外 72 个连接本平面的 L2。因为两 Pod 配置自动得到 `L2_PER_PLANE=1`，所以每个 L1 与该平面的唯一 L2 之间存在 72 条并行物理链路。

| 链路类型 | 数量 | 带宽 | propagation delay |
|---|---:|---:|---:|
| NPU-L1 | 144 × 28 = 4,032 | 448Gbps | 10ns |
| L1-L2 | 56 × 72 = 4,032 | 448Gbps | 150ns |
| 合计 | 8,064 | 448Gbps | 按链路类型取值 |

`node.csv` 将 NPU 端口数设为 28、L1/L2 端口数设为 144，节点 `allocationDelay=1ns`、`forwardDelay=0ns`。`routing_table.csv` 有 16,128 行；相同源宿地址的多行和范围规则会在 UB 与 TEN 的路由编译阶段形成多个等价候选端口。新版 TEN 使用与 UB 兼容的 per-flow HASH 路径选择，HASH key 包含源/宿地址、priority 和本地交换机 salt；当前仍关闭 packet spray，并对每个 flow 选择一条确定性物理路径。

UB 侧固定使用 CBFC、SP、HASH、`UseShortestPaths=true`、`EnableMultiPath=false`、`UsePacketSpray=false` 和 `EnableRetrans=false`。最终只启用 TaskTrace 作为行为证据；PacketTrace、PortTrace、QueueTrace、flow-control trace 和 congestion-control trace 均关闭，`UB_PARSE_TRACE_ENABLE=true` 仅用于解析 TaskTrace。

### 8.3 执行和输入检查

- 20 个 `traffic.csv` 均通过 `generate_cases.py` 的逐行校验：每一行与项目 `build_traffic.py` 使用的同一算法 schedule 完全相同，taskId 连续、端点合法、传输量为正、phase 连续，并覆盖全部 144 个 rank；
- 20 个 case 共用相同的 `node.csv`、`topology.csv` 和 `routing_table.csv`，拓扑校验确认 228 个节点、8,064 条物理链路以及 16,128 条压缩路由记录；
- TEN 1ns 标定完成 20/20 个 case，状态全部为 success；
- 单线程 UB 仿真完成 20/20 个 case，状态全部为 success，均存在 simulation-finished 标记和 `task_statistics.csv`，没有 timeout、failed 或缺失完成时间；
- 排序只使用 TEN 的 modeled completion time 和 UB 的模拟任务完成时间，不使用两种工具的 wallclock；
- 所有 40 个算法对均可比较，TEN 与 UB 在本矩阵中均没有完成时间 tie。
- TEN 当前每个 case 的 `ten_theory_summary.json` 和 `ten_phase_model_manifest.json` 为 schema 4、`output_profile=summary`；summary 输出不生成 debug 诊断目录；
- TEN 根记录 `ten_wallclock.csv` 使用精简字段，保留 `predicted_time_ns`、`wallclock_seconds`、状态和时间戳；UB 根记录使用 `ub_wallclock_mtp1.csv` 的 `ub_run_wallclock_seconds`，两者均属于工程运行成本证据，不是网络完成时间。

### 8.4 实验结果矩阵

下表中 `a < b` 表示 a 的完成时间更小。TEN 原始结果由 ns 换算为 us；UB 结果由 20 个 `task_statistics.csv` 重新计算 `max(taskCompletesTime(us))`。matched pairs 表示同一 payload 下 10 个无序算法对中，TEN 与 UB 给出相同严格次序的数量。

| payload block | TEN 1ns 排序（完成时间，us） | UB 实测排序（完成时间，us） | matched pairs | 状态 |
|---|---|---|---:|---|
| 64KB | ar_fullmesh (3.612 us) &lt; ar_nhr (15.284 us) &lt; ar_rhd (17.940 us) &lt; ar_nhr_oneshot (58.928 us) &lt; ar_ring (102.960 us) | ar_fullmesh (1.631362 us) &lt; ar_rhd (13.642707 us) &lt; ar_nhr (15.164196 us) &lt; ar_nhr_oneshot (27.079187 us) &lt; ar_ring (199.069957 us) | 9/10 | mismatch |
| 256KB | ar_fullmesh (4.284 us) &lt; ar_nhr (43.398 us) &lt; ar_rhd (62.590 us) &lt; ar_ring (131.560 us) &lt; ar_nhr_oneshot (227.456 us) | ar_fullmesh (2.460490 us) &lt; ar_nhr (23.224151 us) &lt; ar_rhd (31.747376 us) &lt; ar_nhr_oneshot (84.375971 us) &lt; ar_ring (227.835763 us) | 9/10 | mismatch |
| 4MB | ar_fullmesh (19.792 us) &lt; ar_nhr (605.620 us) &lt; ar_ring (688.688 us) &lt; ar_rhd (955.668 us) &lt; ar_nhr_oneshot (3,597.872 us) | ar_fullmesh (19.286812 us) &lt; ar_nhr (168.838842 us) &lt; ar_rhd (389.692715 us) &lt; ar_ring (403.378222 us) &lt; ar_nhr_oneshot (1,230.311651 us) | 9/10 | mismatch |
| 16MB | ar_fullmesh (71.654 us) &lt; ar_nhr (2,404.742 us) &lt; ar_ring (2,474.472 us) &lt; ar_rhd (3,813.502 us) &lt; ar_nhr_oneshot (14,383.232 us) | ar_fullmesh (73.522146 us) &lt; ar_nhr (638.291609 us) &lt; ar_ring (859.339302 us) &lt; ar_rhd (1,535.562630 us) &lt; ar_nhr_oneshot (4,897.305827 us) | 10/10 | match |

严格 pairwise 汇总为：

| payload | 匹配 pair | 可比较 pair | 一致率 |
|---|---:|---:|---:|
| 64KB | 9 | 10 | 90.00% |
| 256KB | 9 | 10 | 90.00% |
| 4MB | 9 | 10 | 90.00% |
| 16MB | 10 | 10 | 100.00% |
| 合计 | 37 | 40 | 92.50% |

四个 payload 中只有三个局部算法对发生翻转，分布如下：

| 算法对或算法组 | mismatch 数 | 该类可比较 pair | 说明 |
|---|---:|---:|---|
| ar_nhr / ar_rhd | 1 | 4 | 64KB 翻转 |
| ar_ring / ar_nhr_oneshot | 1 | 4 | 256KB 翻转 |
| ar_ring / ar_rhd | 1 | 4 | 4MB 翻转 |

新版 TEN 在四个 payload 上都正确预测 `ar_fullmesh` 为第一名、`ar_nhr` 为第二名；16MB 还正确预测了五种算法的完整顺序。因而当前误差已经从 FullMesh 的系统性翻转收敛为三个中间算法之间的局部翻转。

### 8.5 工程墙钟时间

本节沿用第六章的计时口径：UB 使用 `ub_run_wallclock_seconds`，不把 case 准备和 trace 解析时间计入仿真行。A7 的 TEN runner 每次只计算一个 case 的一种算法，因此 TEN 与 UB 都是 20 条逐 case 记录。这里比较的是工具进程成本，不是网络完成时间，也不参与算法排序。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 中位数 | 最小 | 最大 |
|---|---|---:|---:|---:|---:|---:|---:|
| TEN 1ns summary | 20 个单算法 case | 20 | 38.433 s | 1.922 s | 0.834 s | 0.580 s | 4.074 s |
| UB 单线程仿真 | 20 个已完成 case | 20 | 498.553 s | 24.928 s | 13.139 s | 1.168 s | 151.465 s |

按总时间计算，UB/TEN 为 `12.972x`，即当前 TEN summary 工具耗时约为 UB run-only 的 7.7%。这一比值不能解释为算法通信加速，因为 TEN 使用抽象 phase-DAG、summary 输出和不同的进程轮询方式；它只反映本次机器上的工具执行成本。TEN runner 的轮询间隔为 `0.05s`，单 case 的退出检测最多引入约 0.05s，不能解释排序变化。

TEN 的五种算法总 wallclock 分别为：FullMesh `15.512s`、Ring `13.950s`、NHR `3.326s`、NHR-Oneshot `2.505s`、RHD `3.139s`。FullMesh 和 Ring 更耗时，主要反映 action 数量、路径解析和 phase 调度压力；这与 TEN 的模型完成时间排序是两个不同维度。

### 8.6 剩余排序翻转与模型边界

#### 8.6.1 TEN HASH-aware 路径与 UB 路径契约已经对齐

新版 TEN 已将 A7 的路径契约显式建模为 `ub_hash_per_flow`：使用 ns-3 兼容的 Hash64、源/宿地址、priority 和本地交换机 salt，在每个交换机 hop 的最短候选端口中做确定性选择，并对完整物理路径缓存结果。

当前 FullMesh 64KB manifest 记录 `routing_algorithm=HASH`、`hash_path_builds=20,592`、`hash_hop_decisions=61,920`，并使用 `UseShortestPaths=true`、`UsePacketSpray=false`。当前结果中 FullMesh 与其他四种算法的 16 个 pair 全部匹配，说明该路径语义与 UB 契约一致。

#### 8.6.2 剩余局部翻转与 action/packet completion 边界

TEN 把一个 action 在每一跳的 `propagation delay + 整体序列化时间` 作为同一链路 lane 的完整占用，并要求整个 action 完成当前 hop 后才能进入下一 hop。UB 则将 WQE 切成 TA segment 和 packet，链路可以在前一个 packet 传播时继续序列化后续 packet，多跳之间也可形成 packet pipeline。TEN manifest 明确排除了 packetization、MTU、cut-through/byte-level pipeline、UB ACK 和 transport completion。

剩余三个 mismatch 都是局部算法对翻转，而不是 FullMesh 的系统性偏移：

- 64KB：TEN 为 `ar_nhr < ar_rhd`，UB 为 `ar_rhd < ar_nhr`；
- 256KB：TEN 为 `ar_ring < ar_nhr_oneshot`，UB 为 `ar_nhr_oneshot < ar_ring`；
- 4MB：TEN 为 `ar_ring < ar_rhd`，UB 为 `ar_rhd < ar_ring`。

这些翻转可以由模型边界提出候选解释，但不能仅凭当前 TaskTrace 认定唯一根因。TEN 仍采用 action-level store-and-forward，并排除 packetization、MTU、packet pipeline、UB ACK、transport completion、VOQ、flow-control 和动态 queue feedback。UB 的 `taskCompletesTime(us)` 则包含 segment、packet、transport 和 transaction 完成边界，因此不同算法从流水、队列和反向控制流中获得的收益可能不同。

其中 4MB Ring/RHD 的 UB 完成时间较接近，单次 `RngRun=10` 结果可能不足以证明稳定赢家；256KB Ring/NHR-Oneshot 的差异更大，应优先用 debug route evidence 和多 seed 仿真确认其机制。

#### 8.6.3 次要因素与证据边界

144 不是 2 的幂，RHD 的 FoldIn/FoldOut、NHR 的非 2 次幂映射和不同算法的 phase 宽度会增加排序难度，但 TEN 与 UB 使用同一套 traffic schedule，不能把输入不一致作为解释。当前已排除 timeout、缺失完成时间、TEN tie、wallclock 混用和 traffic 生成器不一致。

由于本实验只使用一个 `RngRun=10`，并且没有为严格 pairwise 设置容差，接近算法对的单次顺序仍应标记为待确认。当前证据足以支持“新版 HASH-aware 路径模型显著改善排序”，但不足以把三个局部翻转归因到某个具体端口、队列或 ACK 流量。后续需要多 seed、PacketTrace/PortTrace 或 debug 诊断数据来补齐证据。

### 8.7 A7 实验结论与模型改进方向

本实验表明，新版 HASH-aware TEN 已能在 A7 两 Pod、144-rank、四个 payload 上提供较可靠的相对排序：严格 pairwise agreement 为 `37/40 = 92.50%`，FullMesh 和 NHR 的 Top-1/Top-2 在四个 payload 上全部正确，16MB block 的完整五算法排序完全一致。剩余误差只涉及三个中间算法对，属于局部顺序翻转。

因此，A7 当前可以把 TEN 用作固定配置下的低成本 Top-1/Top-2 粗粒度筛选器，但不能把它当作五算法完整全序的保证，也不能把 `total_time_ns` 当作 UB 的绝对完成时间或严格硬件理论下界。它仍然是“HASH-aware per-flow 路径、action-level store-and-forward、无 packet/ACK completion”假设下的确定性 coarse prediction。

后续改进应按以下顺序推进：

1. 对三个剩余翻转执行多 `RngRun` UB，报告稳定赢家、波动范围或 `inconclusive`；
2. 用 debug route evidence、PacketTrace 或 PortTrace 检查候选路径负载和 packet/queue 行为；
3. 将链路序列化占用与 propagation delay 分离，逐步加入 packet/segment pipeline；
4. 对齐完成时间边界：加入 transport/transaction ACK 成本，或从 UB 提取与 TEN 数据到达边界一致的指标；
5. 在不改变模型语义的前提下继续优化 dense FullMesh 的路径解析、action 调度和 summary/debug 输出。

路径语义对齐已经完成，本轮 20-case 重跑结果应作为新版 A7 主结果保存。后续任何模型改动都必须重新跑完整矩阵，并同时报告排序指标、模型完成时间和工具 wallclock；不得根据现有 UB 排名反向调参以制造匹配。

## 九、汇报结论与后续工作

本阶段可以对外汇报为：

1. TEN 已形成从算法 phase/action、固定路由、链路争用到 phase-DAG 总时间的完整理论计算链路。
2. 在确定性单路径矩阵中，32-rank 严格 pairwise agreement 为 `178/193 = 92.228%`，256-rank 的 TEN 1ns 主结果为 `165/177 = 93.220%`；这些结果支持 TEN 在相同路由契约下进行仿真前排序筛选。
3. 两 Pod A7 的 20 个 case 全部完成，新版 HASH-aware TEN 与 UB 的严格 pairwise agreement 为 37/40 = 92.50%；FullMesh 和 NHR 的 Top-1/Top-2 在四个 payload 上全部一致，16MB 完整排序一致。
4. A7 中 TEN summary 总 wallclock 为 38.433s，UB run-only 为 498.553s，UB/TEN 为 12.972x；该比值是工具执行成本比较，受到 summary 输出和 0.05s 轮询影响，不能解释为通信算法加速比。
5. A7 剩余三个 mismatch 只涉及中间算法对。TEN 的 `totalTime` 仍只能解释为显式 HASH-aware、action-level 模型假设下的确定性预测，不能直接当作 UB 的绝对完成时间或严格硬件下界。
6. 后续应以多 seed、packet/queue/ACK 证据确认三个局部翻转，并在保持模型语义不变的前提下优化 dense FullMesh 的执行成本；不要根据现有 UB 排名反向拟合 TEN 参数。
