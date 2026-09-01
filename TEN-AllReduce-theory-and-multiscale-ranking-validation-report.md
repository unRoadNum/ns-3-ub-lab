# TEN 计算 AllReduce 算法理论界与多规模排序验证汇报

## 一、汇报结论

TEN 是一个把集合通信算法计划映射到真实物理拓扑和离散时间层上的确定性排序模型。它同时保留逻辑通信语义和 MTU 级物理传输语义，主要考虑：

- 算法的 phase、chunk、action 以及 phase 依赖；
- rank 到物理 host 的映射和通信域划分；
- `routing_table.csv` 中的等长候选路径以及与 UB 一致的 per-flow HASH 选路；
- 每条物理链路的带宽、传播时延和当前验证配置下的单容量槽；
- action 被切分为 MTU fragment 后的多跳流水、链路争用、等待和中间节点 `forwardDelay`；
- 物理出口上的多 flow、ready-aware、work-conserving MTU 调度。

因此，TEN 输出的不是只由 N、消息大小和带宽决定的标量公式，而是一个拓扑感知的确定性排序分数。当前实现适合回答“在固定路由、固定 MTU、固定调度策略和固定模型假设下，哪个 AllReduce 算法更快”。`total_time_ns` 用于算法排序和结果追踪，不是 UB 仿真绝对完成时间的校准值，也不构成对所有可能路由和调度方案的形式化全局下界。

本次 32-rank 实验的主要结果是：

- 实验矩阵共 100 个 case：5 个拓扑、5 个算法、4 个 payload。
- 20 个“拓扑 × payload”比较 block 中，11 个完整 block 达到 10/10；`ring32 / 4MB` 因两个 UB case 超时而保持 inconclusive。
- 在严格实测数据上，TEN 1ns 与 UB 的算法两两排序一致率为 `184/193 = 95.34%`，TEN 10ns 也为 `184/193 = 95.34%`。
- 两个时间步长下 Top-1 均为 `19/19 = 100%`，完整排序均为 `14/19 = 73.68%`；98 个可比较 case 中均未出现 TEN 高于 UB makespan 的情况。
- 32-rank 的 `ring32__ar_fullmesh__4MB` 和 `ring32__ar_rhd__4MB` 因 UB 仿真超时而不可比较，不用缺失值替代。

补充的 256-rank 实验使用单线程 UB 运行 profile：93/100 个 case 完成，7 个 case 超时；TEN 1ns 和 10ns 的严格 pairwise agreement 均为 `168/177 = 94.92%`。两个时间步长下 Top-1 均为 `17/17 = 100%`，完整排序均为 `12/17 = 70.59%`；93 个可比较 case 中均未出现 TEN 高于 UB makespan 的情况。

新增的两 Pod A7 实验使用 144 个 rank、一个覆盖全部 rank 的通信域和 28 个平面，共运行 5 种算法 × 4 种 payload = 20 个 case。TEN 与单线程 UB 均完成 20/20 个 case，TEN 1ns 和 10ns 的严格 pairwise agreement 均为 `38/40 = 95.00%`。两个时间步长下 Top-1 均为 `4/4 = 100%`，完整排序均为 `2/4`；20 个 case 中均未出现 TEN 高于 UB makespan 的情况。该结果说明 HASH-aware 路径模型已显著缩小 A7 与 UB 的排序差距，但 TEN 仍不是 UB 绝对完成时间的替代品。

## 二、TEN 中“理论界”的含义

### 2.1 从公式模型到拓扑模型

当前 TEN 把一个 phase 的完成分数抽象为：

    T_phase = F(A, G, p, M, R, N, S, MTU, dt, Q)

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
| MTU | 物理分片上限，当前默认为 4096 B |
| dt | `time_step_ns`，时间层映射步长 |
| Q | 出口队列和 MTU 调度策略 |

phase 之间按照依赖形成 DAG：

    start(p)  = max(finish(q) for q in dependencies(p)), 或 0
    finish(p) = start(p) + T_phase(p)
    T_total   = max(finish(p) for all phases p)

这里的关键是，T_phase 不是简单地把所有 action 的时间相加。一个 action 先被切分为多个 MTU fragment；没有共享链路的 fragment 可以并行传输，共享同一条有向链路的 fragment 则按照出口队列调度。一个 phase 的完成分数主要由 phase 依赖、fragment 流水、链路争用、路径长度、传播/转发等待以及最后完成的 action 共同决定。

### 2.2 TEN 的时间扩展结构

TEN 使用基于 `time_step_ns` 的稀疏离散时间层扫描。设时间层为整数 `L`，对应的模型时间为：

    time_ns(L) = L * time_step_ns

代码不会为所有物理节点和所有时间层创建完整副本，也不会把每个 fragment 建成独立的图节点。它维护当前时间层、链路可用时间、fragment stream 的 ready 信息和 phase 状态，只处理存在传输、到达或状态变化的时间层；没有通信活动的时间层直接跳过。

时间层主要用于三类映射：

1. 将实际 ready/arrival 时间向上映射为整数时间层；
2. 判断某个 fragment 是否已经可以参加出口调度；
3. 将最后完成的 phase 层转换为 `total_time_ns` 排序分数。

物理传输仍然保持 MTU 级语义。一个 action 的物理路径为：

    source --link 0--> node 1 --link 1--> ... --link H-1--> destination

在每一条链路上，action 被表示为有序 fragment stream。一个 `StreamSegment` 只保存连续 fragment 的起始序号、数量、fragment 大小、ready 时间规律和当前 hop；它不是把多个 MTU 合成一个更大的传输单元。不同 action 仍然保存在不同的 flow 中。

例如，出口调度模式为 `A, B, C`，每个 fragment 的链路序列化时间为 `tau`，则实际的发送位置为：

    A0: [t0, t0+tau)
    B0: [t0+tau, t0+2*tau)
    C0: [t0+2*tau, t0+3*tau)
    A1: [t0+3*tau, t0+4*tau)

代码可以把这个重复模式记录为 `pattern=[A,B,C]` 和 `repeats=...`，但仍然按照每个 fragment 的位置计算发送、到达和下游 ready 时间。

如果某个 fragment 在链路 `u->v` 上完成发送，则：

    arrival_ns = finish_ns + propagation_delay(u,v)

如果 `v` 还要继续转发，则再加上 `forwardDelay(v)`；该等待不占用上一条链路。最终目的端只使用传播后的到达时间完成 fragment。这样，前一个 fragment 传播时，发送端链路可以继续发送后续 fragment，多个 hop 可以同时处于不同 fragment 的传输阶段。

例如两条 action 都经过 `L0-S0`：它们可以分别在不同的首跳链路上发送；到达 `L0` 后，只有当前已 ready 且获得出口调度的 fragment 使用 `L0-S0`，其余 fragment 留在对应 flow 中等待。`capacity_slots=1` 时，同一条有向链路的两个 fragment 不能在同一时刻进行序列化，但其他没有资源冲突的链路仍可并行工作。

因此，路由和时间调度仍是两个阶段：`RoutePolicy` 为每个 flow/action 确定固定路径，`PackedStreamEvaluator` 在离散时间层上对该路径的 MTU stream 进行调度和完成判断。TEN 得到的是固定路由、固定 action 计划、固定 MTU 调度策略下的确定性排序分数。

## 三、TEN 模型结构与计算流程

### 3.1 输入和中间对象

TEN 的主要数据流如下：

    case inputs
        |
        +-- topology.csv / node.csv
        +-- routing_table.csv / network_attribute.txt
        +-- traffic.csv / experiment-spec.md
        +-- rank mapping and communication domains
        |
        v
    TopologyModel + CaseRoutingContext
        |
        v
    RoutePolicy
        |
        +-- fixed per-flow physical path
        |
        v
    CollectivePlan
        |
        +-- phases / actions / logical chunks
        |
        v
    FragmentLayout
        |
        +-- ordered MTU fragments
        |
        v
    PackedStreamEvaluator
        |
        +-- per-action StreamFlow
        +-- per-link PackedOutputQueue
        +-- sparse time-layer scan
        |
        v
    ten_summary.json / group_ranking.json

#### 算法运行流程

在上述数据流中，一个算法 case 的计算过程可以概括为：

1. 读取 case 输入，建立 `TopologyModel`，得到节点、双向有向链路、带宽、latency、forwardDelay 和 capacity 配置。
2. 建立 rank 到物理 host 的映射和通信域；解析 `CaseRoutingContext`，由 `RoutePolicy` 为每个 flow/action 选择并缓存固定路径。
3. 调用对应算法源码生成按 phase 分组的逻辑通信三元组，表示每个 phase 中的发送 rank、接收 rank 和发送字节数。
4. 根据算法的 block size 创建 logical chunks，并把每个逻辑通信三元组转换为一个 `TransferAction`；再把 action 按 phase 组成 `PhasePlan`，验证 phase/pair projection 和最终 AllReduce 状态。
5. 为每个 action 创建 `FragmentLayout`，把逻辑传输字节映射为不超过 MTU 的有序 fragment；这一步不改变 action 的逻辑身份，也不把不同 action 合并成一个 flow。
6. 初始化每个 rank 的 chunk contributor 状态，按 phase 依赖激活可执行 phase，并把每个 action 的首跳 fragment stream 放入对应物理出口的 `PackedOutputQueue`。
7. 在当前时间层选择 ready flow。相同出口上的多个 action 仍分别维护 fragment 序号；连续的 MTU 调度模式可以批量计算，但每个 fragment 的序列化位置、下游 ready 时间和完成数量仍按 MTU 级规则推进。
8. fragment 到达下一跳后，按 propagation 和中间节点 forwardDelay 计算新的 ready layer；到达最终目的端后更新 action 的 fragment/byte 完成量和 contributor 状态。
9. 一个 phase 的所有 action 完成且状态后置条件满足后记录 phase finish layer；所有 phase 完成后，取最大 finish layer 乘以 `time_step_ns` 作为算法排序分数，并输出 summary 或 group ranking。

因此，TEN 的运行不是“先算出一个公式结果再排序”，而是先把算法转换成可验证的逻辑计划，再把逻辑计划放入拓扑和时间资源模型中执行，最后从 phase-DAG 的完成时间得到算法排名。

对应对象的职责如下：

| 对象 | 主要字段和职责 |
|---|---|
| TopologyModel | 节点、双向展开后的有向链路、带宽、链路 latency、节点 forwardDelay 和 capacity 配置 |
| CaseRoutingContext | HASH、priority、shortest-path、packet-spray、transport mode 和 endpoint seed 等路由输入 |
| RoutePolicy | 解析显式路由和等长候选，并按 per-flow HASH 选择和缓存一条固定物理路径 |
| CollectivePlan | 算法 ID、N、每 rank payload、logical chunks、phases、依赖和状态验证信息 |
| PhasePlan | phase ID、依赖的 phase 以及该 phase 中的逻辑 actions |
| TransferAction | source rank、destination rank、chunk IDs 和逻辑 transfer bytes |
| FragmentLayout | 一个 action 的 fragment 数量、每个 fragment 大小和 fragment 序号范围 |
| StreamSegment / StreamFlow | 同一 action 在同一 hop 上的连续 fragment 参数化表示和有序队列 |
| PackedOutputQueue | 一个物理出口上的聚合队列；内部仍按 action 保存独立 flow |
| PackedPhaseRuntime / PackedActionRuntime | phase/action 的路径、ready layer、发送进度、完成状态和 contributor 更新 |
| PackedLinkState | 物理链路可用时间、出口队列、下一次服务层和运行统计 |

`traffic.csv` 中的一行 task 可以看作算法通信计划的一个逻辑动作投影，但它不等于一个 packet。TEN 中的 `TransferAction` 也不是单个 fragment：一个 action 会通过 `FragmentLayout` 产生多个有序 fragment，并在每一跳由独立的 `StreamFlow` 维护。不同 action 不会合并为同一个数据流；只有重复的 MTU 调度模式可以被批量计算。

### 3.2 路由结构

当前有效矩阵的 RoutePolicy 处理优先级是：

1. `network_attribute.txt` 解析为 `RoutingAlgorithm=HASH`、`UseShortestPaths=true`、`UsePacketSpray=false`；
2. `routing_table.csv` 保留每个逐跳规则的最短 hop metric 以及全部等长最短候选 outPort，而不是预先把候选压成单一端口；
3. `ub_hash_per_flow` 在每一个交换节点逐跳使用与 ns-3 兼容的 `Hash64`（Murmur3 x86_128）和 `sip/dip/priority/local_switch_salt` 选择候选集合中的一个 outPort；
4. 等价 endpoint port 使用稳定的 endpoint selection seed 选择；设备端多个 source flow 的初始注入顺序使用独立的 endpoint injection seed；
5. 选出的物理路径会被缓存并贯穿该 flow/action 的全部 MTU fragment，不使用 multipath、ECMP、packet spray，也不会因后续链路争用而自适应换路。

因此，路由选择和时间调度是两个阶段：`RoutePolicy` 先为每个 flow 确定一条物理路径，`PackedStreamEvaluator` 再决定这条路径上的 MTU fragment 何时占用链路。没有 HASH 路由上下文时才使用显式路径、最短 hop 和 link-ID 字典序回退；这不是当前主矩阵的候选选择规则。

### 3.3 算法计划

`ten_theory_bound_ranker.py` 不根据算法名称重新发明一套通信模式，而是调用现有算法源代码生成逻辑通信三元组，再转换为 `CollectivePlan`。当前支持：

| 算法 | 计划特征 |
|---|---|
| ar_fullmesh | FullMesh 风格的 ReduceScatter 和 AllGather |
| ar_ring | N-1 个 ReduceScatter phase 加 N-1 个 AllGather phase |
| ar_rhd | 对非 2 的幂次规模使用 fold-in/fold-out，再执行递归结构 |
| ar_nhr | 约 log2(N) 级别的 ReduceScatter 和 AllGather |
| ar_nhr_oneshot | full-buffer reduce/broadcast 风格的 one-shot 计划 |

对每个有效的逻辑通信三元组，代码生成一个 `TransferAction`。`TransferAction` 是逻辑通信对象；在物理传输阶段，它会被拆成有序的 MTU fragment，但不同 action 不会被合并，也不会因为使用相同出口而共用一个逻辑 flow。操作类型主要分为：

- REDUCE：把 source 的 contributor 集合合并到 destination；
- COPY：把已有 chunk 状态复制到目标；
- FORWARD：在多跳路径上继续转发 action。

phase 完成不只看所有链路动作是否结束，还要检查该 phase 的状态后置条件是否满足。对于 ReduceScatter 和 AllGather，最终状态中的 contributor 集合必须达到预期。

计划构造直接复用现有算法 schedule builder 和 `generate_logic_comm_pairs()`；TEN 不按算法名称手工改写通信顺序。随后代码把逻辑 pair 映射为 chunk、source/destination、bytes 和 phase 依赖，检查 phase/pair projection 与 `traffic.csv` 一致，并通过最终 contributor 状态校验。FullMesh 使用 N 等份（含余数）chunk；Ring、NHR、RHD 使用各自 schedule 的 chunk/block 大小；NHR-Oneshot 以 full-buffer reduce/broadcast action 建模。物理阶段再使用 MTU 大小生成 fragment layout，并保持同一 action 内的 fragment 顺序。

## 四、TEN 如何计算理论时间

### 4.1 单个 MTU fragment 的时间

当前模型先把一个逻辑 action 划分为多个 fragment，再对每个 fragment 计算链路服务时间。对 fragment `f` 在链路 `e` 上的序列化时间，代码使用：

    serialization_ns(f,e)
      = fragment_bytes(f) / bandwidth_bytes_per_second(e) * 1e9

链路的 `available_ns` 只由序列化推进：

    service_start_ns
      = max(current_layer * time_step_ns, link.available_ns)
    service_finish_ns
      = service_start_ns + serialization_ns(f,e)
    link.available_ns
      = service_finish_ns

传播时延不加入链路占用区间，而是在 fragment 完成序列化后单独计算：

    arrival_ns = service_finish_ns + propagation_delay(e)

如果到达节点还需要继续转发，则：

    next_ready_ns = arrival_ns + forwardDelay(intermediate_node)
    release_layer = max(
        current_layer + 1,
        ceil(next_ready_ns / time_step_ns)
    )

中间节点的 `forwardDelay` 不占用上一条链路，最终目的节点不收取 forwardDelay。这样，当前 fragment 传播时，发送端链路可以继续序列化后续 fragment；下一跳则按照每个 fragment 的实际到达层逐步获得 ready 状态。

一个便于理解的例子是 400Gbps、10ns 链路和 64KB action：

    400Gbps = 50,000,000,000 Byte/s
    MTU = 4096B
    一个 MTU 的 serialization = 4096 / 50,000,000,000 * 1e9 = 81.92ns
    64KB action = 16 个 MTU fragment

首个 fragment 在链路上的服务区间约为 `[0ns, 81.92ns)`，随后在 10ns propagation 后到达下一节点。如果下一节点还需要 200ns forwardDelay，则下一跳最早在约 291.92ns 后 ready；与此同时，源链路已经可以继续发送第二个及后续 fragment。`time_step_ns=1ns` 或 `10ns` 只负责把这些 ready/arrival 时间映射到离散时间层，不会把 16 个 fragment 合成一个 64KB 的链路服务事件。

如果两个 action 同时争用 `L0-S0`，每个 action 的 fragment 仍然在各自 flow 中排队；`capacity_slots=1` 时，该链路每次只服务一个 ready MTU。等待时间只影响被延后的 fragment 和后续流水，不会改变其他无冲突链路的并行传输。

### 4.2 Phase 内的调度

每条物理有向链路维护一个 `PackedLinkState`，其队列结构为：

    physical link
        -> PackedOutputQueue
            -> action_id / StreamFlow
                -> StreamSegment

`StreamFlow` 按 action 分开保存 fragment，`StreamSegment` 只压缩同一 action、同一 hop 上连续 fragment 的描述。不同 action 不会合并成一个 flow，也不会合并成一个更大的 MTU。

在每一个有活动的离散时间层，出口调度主要执行以下步骤：

1. 激活依赖已经完成的 phase，并复制 phase 开始时的 contributor 状态；
2. 将可执行 action 的首跳 fragment stream 放入对应物理出口队列；
3. 在每个物理出口上查找当前已经 ready 的 flow；
4. 先按严格 priority 顺序选择可服务的 priority，再在相同 priority 的 ready flow 之间按 Round Robin 选择顺序；
5. 如果多个 flow 的队首 fragment 大小相同且 ready 时间形成稳定模式，则用 `pattern` 和 `repeats` 批量计算连续 MTU 的发送位置；
6. 如果 fragment 大小不同、ready 条件不满足、队列数量不足，或者更高 priority flow 即将 ready，则缩短批量范围，必要时退化为单个 MTU 服务；
7. 更新每个 action 自己的 fragment 序号、剩余数量和发送统计，并把下游 fragment 按各自的到达时间放入下一跳 flow；
8. 所有 fragment 到达最终目的端后，更新 action 的完成量和 contributor 状态；
9. 一个 phase 的所有 action 完成且状态后置条件满足后记录 phase finish layer；所有 phase 完成后，取最大 finish layer 乘以 `time_step_ns` 作为算法排序分数。

假设一个出口的调度 pattern 为 `[A, B, C]`，MTU 序列化时间为 `tau`，则第 `k` 轮中 action `A/B/C` 的发送位置分别为 `3k`、`3k+1`、`3k+2`。批量计算仍然使用每个位置对应的 `tau`，因此得到的发送顺序仍是：

    A0, B0, C0, A1, B1, C1, ...

批量只减少队列操作和 Python 对象处理次数，不改变 MTU 级的序列化、传播、ready、下游注入和完成判断。不同物理链路的队列彼此独立，因此同一时间层仍可并行服务多个没有资源冲突的链路；同一条 `capacity_slots=1` 链路则每次只能服务一个 MTU。

### 4.3 Phase 和算法总时间

代码在内部维护每个 phase 和 action 的运行状态，包括 phase 的 start/finish layer、action 的发送起始层、fragment/byte 完成量、queue wait 以及 contributor 状态。phase 的完成条件同时包括：

- 该 phase 的全部 action 已经完成；
- 每个 action 的全部 fragment 和字节均已到达目的端；
- contributor state 满足该 phase 的预期状态；
- 没有出现 deadlock、缺失 fragment 或重复完成。

算法的排序分数为所有 phase finish layer 的最大值转换到 `time_step_ns` 后的结果：

    total_time_ns = max(phase.finish_layer) * time_step_ns

因此，TEN 计算的是带有 phase 依赖、MTU 流水、链路竞争和等待的完成分数，而不是所有 action 路径时间的简单累加。phase、action、fragment 和链路状态主要用于内部完成判断与运行统计，不单独写成对外明细文件。

### 4.4 当前输出契约

当前 `ten_theory_bound_ranker.py` 只保留两类对外输出：

| 输出文件 | 内容 |
|---|---|
| `ten_summary.json` | 单个 case 的模型参数、路由信息、action/fragment 计数、critical path timing、排序分数、校验状态和运行统计 |
| `group_ranking.json` | 多个可比较 case 的排序结果、tie 规则、共享模型参数和失败 case 保留信息 |

单 case 运行只生成 `ten_summary.json`；使用 `--case-dirs` 进行多 case ranking 时，除每个 case 的 `ten_summary.json` 外，再生成一个 `group_ranking.json`。两类 JSON 的 `model` 均为 `ten_theory_bound_ranker`。`model_parameters` 记录 MTU、`time_step_ns`、stream 表示、出口队列、调度器和 seed；`routing` 记录 HASH 路由上下文；`timing` 记录 critical path 和 `total_time_ns`；`validation` 和 `runtime` 分别记录正确性与执行统计。

`total_time_ns` 只用于确定性的算法排序和结果追踪，不应当直接解释为 UB 仿真的绝对完成时间。输入生成、case 构建和 UB 仿真不属于 TEN evaluator 的 `wallclock_ms`。

## 五、32-Rank 排序验证实验

### 5.1 实验目的

实验目标不是拟合 UB 仿真的绝对完成时间，而是验证以下相对排序问题：

1. 在同一个拓扑和 payload 下，TEN 能否预测五种 AllReduce 算法的快慢顺序；
2. 不同拓扑是否会改变算法排序；
3. payload 从 64KB 增长到 4MB 时，排序是否保持稳定；
4. TEN 的 1ns 和 10ns 时间步长是否给出稳定的排序结论；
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
| TEN 时间步长 | 主结果 1ns；敏感性结果 10ns |
| TEN 链路容量 | capacity_slots=1 |
| TEN 传输模型 | MTU fragment 流水化；聚合出口队列；稀疏离散时间层扫描 |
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
- TEN 1ns 与 10ns 均完成 100/100 个 case，且 20 个 block 的排序关系一致；
- 路由契约验证通过：最短 hop 候选、HASH per-flow 选择和无 packet spray 均与 case 输入一致；
- 最终仿真完成 98 个 case，2 个 case 为 timeout；
- timeout case 为 `ring32__ar_fullmesh__4MB` 和 `ring32__ar_rhd__4MB`，两者在 30 分钟观察窗口内均没有 task 完成，且没有完整结果 CSV；
- 因此 19 个 block 完整，`ring32 / 4MB` 只有 3 个算法有可测完成时间，整体标记为 `inconclusive`；高估检查只在 98 个可比较 case 上进行。

### 5.4 实验结果矩阵

新增参考精度列按算法列出 1ns / 10ns 比例，计算为 TEN total_time_ns 换算为 us 后除以 UB taskCompletesTime(us) 的最大值；该列仅作绝对时间比例参考，不参与排序或结论，UB 超时或缺失结果记为 —。

下表中的 a < b 表示 a 的模型或实测完成时间小于 b，= 表示精确 tie。TEN 两列中的 1ns 和 10ns 表示对应的 `time_step_ns`，三列完成时间统一以 us 展示；TEN 原始 `total_time_ns` 按 1000ns = 1us 换算。仿真实测值取 `task_statistics.csv` 的 `max(taskCompletesTime(us))`。对于未完成的 case，只列出其余已完成算法的相对顺序并标明缺失算法；该 block 仍不能作为完整排序结论。`matched pairs` 是该 block 中排序一致的算法对数量，分母只包含实际可比较的 pair。

| block | TEN 1ns 排序（完成时间，us） | TEN 10ns 排序（完成时间，us） | 仿真实测排序（完成时间，us） | 参考精度（TEN/UB，1ns / 10ns） | matched pairs（1/10ns） | 状态（match/mismatch；不完整 block 为 inconclusive） |
|---|---|---|---|---|---:|---|
| fullmesh32 / 64KB | ar_fullmesh (0.102) &lt; ar_nhr (2.642) = ar_rhd (2.642) &lt; ar_ring (3.162) &lt; ar_nhr_oneshot (13.210) | ar_fullmesh (0.120) &lt; ar_nhr (2.700) = ar_rhd (2.700) &lt; ar_ring (3.720) &lt; ar_nhr_oneshot (13.300) | ar_fullmesh (0.132) &lt; ar_nhr (2.819) &lt; ar_rhd (2.839) &lt; ar_ring (4.127) &lt; ar_nhr_oneshot (13.585) | ar_fullmesh 77.32% / 90.96%<br>ar_ring 76.62% / 90.14%<br>ar_nhr 93.73% / 95.78%<br>ar_nhr_oneshot 97.24% / 97.90%<br>ar_rhd 93.07% / 95.11% | 9/10; 9/10 | mismatch |
| fullmesh32 / 256KB | ar_fullmesh (0.348) &lt; ar_nhr (10.262) = ar_rhd (10.262) &lt; ar_ring (10.788) &lt; ar_nhr_oneshot (52.530) | ar_fullmesh (0.360) &lt; ar_nhr (10.320) = ar_rhd (10.320) &lt; ar_ring (11.160) &lt; ar_nhr_oneshot (52.600) | ar_fullmesh (0.381) &lt; ar_nhr (10.583) &lt; ar_rhd (10.711) &lt; ar_ring (11.843) &lt; ar_nhr_oneshot (53.693) | ar_fullmesh 91.39% / 94.54%<br>ar_ring 91.09% / 94.23%<br>ar_nhr 96.96% / 97.51%<br>ar_nhr_oneshot 97.83% / 97.97%<br>ar_rhd 95.81% / 96.35% | 9/10; 9/10 | mismatch |
| fullmesh32 / 1MB | ar_fullmesh (1.332) &lt; ar_nhr (40.736) = ar_rhd (40.736) &lt; ar_ring (41.292) &lt; ar_nhr_oneshot (209.820) | ar_fullmesh (1.340) &lt; ar_nhr (40.800) = ar_rhd (40.800) &lt; ar_ring (41.540) &lt; ar_nhr_oneshot (209.900) | ar_fullmesh (1.397) &lt; ar_nhr (41.678) &lt; ar_rhd (42.251) &lt; ar_ring (42.897) &lt; ar_nhr_oneshot (214.123) | ar_fullmesh 95.32% / 95.89%<br>ar_ring 96.26% / 96.84%<br>ar_nhr 97.74% / 97.89%<br>ar_nhr_oneshot 97.99% / 98.03%<br>ar_rhd 96.41% / 96.56% | 9/10; 9/10 | mismatch |
| fullmesh32 / 4MB | ar_fullmesh (5.264) &lt; ar_nhr (162.634) = ar_rhd (162.634) &lt; ar_ring (163.184) &lt; ar_nhr_oneshot (838.970) | ar_fullmesh (5.280) &lt; ar_nhr (162.700) = ar_rhd (162.700) &lt; ar_ring (163.680) &lt; ar_nhr_oneshot (839.000) | ar_fullmesh (5.465) &lt; ar_nhr (166.068) &lt; ar_ring (167.192) &lt; ar_rhd (168.558) &lt; ar_nhr_oneshot (855.845) | ar_fullmesh 96.33% / 96.62%<br>ar_ring 97.60% / 97.90%<br>ar_nhr 97.93% / 97.97%<br>ar_nhr_oneshot 98.03% / 98.03%<br>ar_rhd 96.49% / 96.52% | 8/10; 8/10 | mismatch |
| ring32 / 64KB | ar_ring (3.162) &lt; ar_nhr (7.100) &lt; ar_fullmesh (10.915) &lt; ar_nhr_oneshot (18.002) &lt; ar_rhd (21.080) | ar_ring (3.720) &lt; ar_nhr (7.580) &lt; ar_fullmesh (11.130) &lt; ar_nhr_oneshot (18.500) &lt; ar_rhd (21.560) | ar_ring (4.127) &lt; ar_nhr (7.992) &lt; ar_fullmesh (12.329) &lt; ar_nhr_oneshot (19.053) &lt; ar_rhd (23.711) | ar_fullmesh 88.53% / 90.27%<br>ar_ring 76.62% / 90.14%<br>ar_nhr 88.84% / 94.84%<br>ar_nhr_oneshot 94.48% / 97.10%<br>ar_rhd 88.91% / 90.93% | 10/10; 10/10 | match |
| ring32 / 256KB | ar_ring (10.788) &lt; ar_nhr (25.100) &lt; ar_fullmesh (43.144) &lt; ar_nhr_oneshot (57.342) &lt; ar_rhd (88.579) | ar_ring (11.160) &lt; ar_nhr (25.400) &lt; ar_fullmesh (43.280) &lt; ar_nhr_oneshot (57.800) &lt; ar_rhd (89.850) | ar_ring (11.843) &lt; ar_nhr (26.238) &lt; ar_fullmesh (45.646) &lt; ar_nhr_oneshot (59.158) &lt; ar_rhd (91.785) | ar_fullmesh 94.52% / 94.82%<br>ar_ring 91.09% / 94.23%<br>ar_nhr 95.66% / 96.81%<br>ar_nhr_oneshot 96.93% / 97.70%<br>ar_rhd 96.51% / 97.89% | 10/10; 10/10 | match |
| ring32 / 1MB | ar_ring (41.292) &lt; ar_nhr (98.806) &lt; ar_fullmesh (173.065) &lt; ar_nhr_oneshot (214.654) &lt; ar_rhd (353.165) | ar_ring (41.540) &lt; ar_nhr (99.330) &lt; ar_fullmesh (173.210) &lt; ar_nhr_oneshot (215.160) &lt; ar_rhd (355.350) | ar_ring (42.897) &lt; ar_nhr (101.858) &lt; ar_fullmesh (180.275) &lt; ar_nhr_oneshot (219.589) &lt; ar_rhd (365.130) | ar_fullmesh 96.00% / 96.08%<br>ar_ring 96.26% / 96.84%<br>ar_nhr 97.00% / 97.52%<br>ar_nhr_oneshot 97.75% / 97.98%<br>ar_rhd 96.72% / 97.32% | 10/10; 10/10 | match |
| ring32 / 4MB | ar_ring (163.184) &lt; ar_nhr (396.407) &lt; ar_fullmesh (689.472) &lt; ar_nhr_oneshot (843.798) &lt; ar_rhd (1495.142) | ar_ring (163.680) &lt; ar_nhr (396.620) &lt; ar_fullmesh (689.620) &lt; ar_nhr_oneshot (844.400) &lt; ar_rhd (1500.210) | ar_ring (167.192) &lt; ar_nhr (404.940) &lt; ar_nhr_oneshot (861.310)<br>缺少：ar_fullmesh、ar_rhd | ar_fullmesh — / —<br>ar_ring 97.60% / 97.90%<br>ar_nhr 97.89% / 97.95%<br>ar_nhr_oneshot 97.97% / 98.04%<br>ar_rhd — / — | 3/3; 3/3 | inconclusive |
| ndfm4x8 / 64KB | ar_fullmesh (1.045) &lt; ar_rhd (2.642) &lt; ar_nhr (4.374) &lt; ar_ring (6.324) &lt; ar_nhr_oneshot (13.210) | ar_fullmesh (1.060) &lt; ar_rhd (2.700) &lt; ar_nhr (4.460) &lt; ar_ring (7.440) &lt; ar_nhr_oneshot (13.300) | ar_fullmesh (1.232) &lt; ar_rhd (2.839) &lt; ar_nhr (5.232) &lt; ar_ring (8.079) &lt; ar_nhr_oneshot (13.585) | ar_fullmesh 84.85% / 86.06%<br>ar_ring 78.28% / 92.10%<br>ar_nhr 83.60% / 85.24%<br>ar_nhr_oneshot 97.24% / 97.90%<br>ar_rhd 93.07% / 95.11% | 10/10; 10/10 | match |
| ndfm4x8 / 256KB | ar_fullmesh (3.956) &lt; ar_rhd (10.262) &lt; ar_nhr (16.910) &lt; ar_ring (20.524) &lt; ar_nhr_oneshot (52.530) | ar_fullmesh (3.980) &lt; ar_rhd (10.320) &lt; ar_nhr (17.010) &lt; ar_ring (21.280) &lt; ar_nhr_oneshot (52.600) | ar_fullmesh (4.328) &lt; ar_rhd (10.711) &lt; ar_nhr (20.023) &lt; ar_ring (22.280) &lt; ar_nhr_oneshot (53.693) | ar_fullmesh 91.41% / 91.96%<br>ar_ring 92.12% / 95.51%<br>ar_nhr 84.45% / 84.95%<br>ar_nhr_oneshot 97.83% / 97.97%<br>ar_rhd 95.81% / 96.35% | 10/10; 10/10 | match |
| ndfm4x8 / 1MB | ar_fullmesh (15.751) &lt; ar_rhd (40.736) &lt; ar_ring (75.760) &lt; ar_nhr (77.438) &lt; ar_nhr_oneshot (209.820) | ar_fullmesh (15.770) &lt; ar_rhd (40.800) &lt; ar_ring (76.300) &lt; ar_nhr (77.540) &lt; ar_nhr_oneshot (209.900) | ar_fullmesh (16.491) &lt; ar_rhd (42.251) &lt; ar_nhr (79.444) &lt; ar_ring (80.385) &lt; ar_nhr_oneshot (214.123) | ar_fullmesh 95.51% / 95.63%<br>ar_ring 94.25% / 94.92%<br>ar_nhr 97.47% / 97.60%<br>ar_nhr_oneshot 97.99% / 98.03%<br>ar_rhd 96.41% / 96.56% | 9/10; 9/10 | mismatch |
| ndfm4x8 / 4MB | ar_fullmesh (62.937) &lt; ar_rhd (162.634) &lt; ar_ring (302.978) &lt; ar_nhr (309.438) &lt; ar_nhr_oneshot (838.970) | ar_fullmesh (62.950) &lt; ar_rhd (162.700) &lt; ar_ring (303.970) &lt; ar_nhr (309.540) &lt; ar_nhr_oneshot (839.000) | ar_fullmesh (65.184) &lt; ar_rhd (168.558) &lt; ar_ring (312.869) &lt; ar_nhr (316.737) &lt; ar_nhr_oneshot (855.845) | ar_fullmesh 96.55% / 96.57%<br>ar_ring 96.84% / 97.16%<br>ar_nhr 97.70% / 97.73%<br>ar_nhr_oneshot 98.03% / 98.03%<br>ar_rhd 96.49% / 96.52% | 10/10; 10/10 | match |
| clos8l4s / 64KB | ar_fullmesh (4.970) &lt; ar_rhd (12.264) &lt; ar_nhr (12.714) &lt; ar_nhr_oneshot (19.644) &lt; ar_ring (49.848) | ar_fullmesh (5.170) &lt; ar_rhd (12.920) &lt; ar_nhr (13.260) &lt; ar_nhr_oneshot (19.900) &lt; ar_ring (52.080) | ar_fullmesh (6.486) &lt; ar_rhd (17.192) &lt; ar_nhr (19.333) &lt; ar_nhr_oneshot (24.701) &lt; ar_ring (90.449) | ar_fullmesh 76.63% / 79.71%<br>ar_ring 55.11% / 57.58%<br>ar_nhr 65.76% / 68.59%<br>ar_nhr_oneshot 79.53% / 80.56%<br>ar_rhd 71.34% / 75.15% | 10/10; 10/10 | match |
| clos8l4s / 256KB | ar_fullmesh (14.807) &lt; ar_nhr (25.260) &lt; ar_rhd (29.812) &lt; ar_nhr_oneshot (58.976) &lt; ar_ring (65.100) | ar_fullmesh (14.970) &lt; ar_nhr (26.110) &lt; ar_rhd (30.640) &lt; ar_nhr_oneshot (59.200) &lt; ar_ring (66.960) | ar_fullmesh (16.844) &lt; ar_nhr (32.207) &lt; ar_rhd (35.186) &lt; ar_nhr_oneshot (64.801) &lt; ar_ring (105.786) | ar_fullmesh 87.91% / 88.87%<br>ar_ring 61.54% / 63.30%<br>ar_nhr 78.43% / 81.07%<br>ar_nhr_oneshot 91.01% / 91.36%<br>ar_rhd 84.73% / 87.08% | 10/10; 10/10 | match |
| clos8l4s / 1MB | ar_fullmesh (53.148) &lt; ar_nhr (74.446) &lt; ar_ring (95.604) &lt; ar_rhd (99.676) &lt; ar_nhr_oneshot (216.264) | ar_fullmesh (53.350) &lt; ar_nhr (75.520) &lt; ar_ring (97.340) &lt; ar_rhd (100.640) &lt; ar_nhr_oneshot (216.560) | ar_fullmesh (56.541) &lt; ar_nhr (82.798) &lt; ar_rhd (107.292) &lt; ar_ring (137.392) &lt; ar_nhr_oneshot (225.232) | ar_fullmesh 94.00% / 94.36%<br>ar_ring 69.58% / 70.85%<br>ar_nhr 89.91% / 91.21%<br>ar_nhr_oneshot 96.02% / 96.15%<br>ar_rhd 92.90% / 93.80% | 9/10; 9/10 | mismatch |
| clos8l4s / 4MB | ar_fullmesh (206.508) &lt; ar_ring (217.620) &lt; ar_nhr (271.184) &lt; ar_rhd (379.120) &lt; ar_nhr_oneshot (845.406) | ar_fullmesh (206.730) &lt; ar_ring (219.480) &lt; ar_nhr (272.210) &lt; ar_rhd (379.820) &lt; ar_nhr_oneshot (845.660) | ar_fullmesh (215.386) &lt; ar_ring (263.475) &lt; ar_nhr (285.251) &lt; ar_rhd (396.241) &lt; ar_nhr_oneshot (866.953) | ar_fullmesh 95.88% / 95.98%<br>ar_ring 82.60% / 83.30%<br>ar_nhr 95.07% / 95.43%<br>ar_nhr_oneshot 97.51% / 97.54%<br>ar_rhd 95.68% / 95.86% | 10/10; 10/10 | match |
| dragonfly32 / 64KB | ar_fullmesh (4.929) &lt; ar_nhr (15.378) &lt; ar_rhd (16.886) &lt; ar_nhr_oneshot (22.564) &lt; ar_ring (65.410) | ar_fullmesh (5.070) &lt; ar_nhr (15.750) &lt; ar_rhd (17.200) &lt; ar_nhr_oneshot (22.900) &lt; ar_ring (68.200) | ar_fullmesh (7.023) &lt; ar_rhd (24.004) &lt; ar_nhr (24.047) &lt; ar_nhr_oneshot (29.749) &lt; ar_ring (119.224) | ar_fullmesh 70.19% / 72.20%<br>ar_ring 54.86% / 57.20%<br>ar_nhr 63.95% / 65.50%<br>ar_nhr_oneshot 75.85% / 76.98%<br>ar_rhd 70.35% / 71.65% | 9/10; 9/10 | mismatch |
| dragonfly32 / 256KB | ar_fullmesh (13.507) &lt; ar_nhr (30.762) &lt; ar_rhd (44.086) &lt; ar_nhr_oneshot (61.906) &lt; ar_ring (83.204) | ar_fullmesh (13.730) &lt; ar_nhr (31.130) &lt; ar_rhd (44.380) &lt; ar_nhr_oneshot (62.200) &lt; ar_ring (85.560) | ar_fullmesh (15.734) &lt; ar_nhr (39.834) &lt; ar_rhd (51.438) &lt; ar_nhr_oneshot (69.850) &lt; ar_ring (137.175) | ar_fullmesh 85.84% / 87.26%<br>ar_ring 60.66% / 62.37%<br>ar_nhr 77.23% / 78.15%<br>ar_nhr_oneshot 88.63% / 89.05%<br>ar_rhd 85.71% / 86.28% | 10/10; 10/10 | match |
| dragonfly32 / 1MB | ar_fullmesh (44.011) &lt; ar_nhr (95.404) &lt; ar_ring (113.708) &lt; ar_rhd (153.208) &lt; ar_nhr_oneshot (219.194) | ar_fullmesh (44.470) &lt; ar_nhr (95.760) &lt; ar_ring (115.940) &lt; ar_rhd (153.520) &lt; ar_nhr_oneshot (219.560) | ar_fullmesh (48.767) &lt; ar_nhr (105.916) &lt; ar_rhd (163.637) &lt; ar_ring (168.693) &lt; ar_nhr_oneshot (230.280) | ar_fullmesh 90.25% / 91.19%<br>ar_ring 67.41% / 68.73%<br>ar_nhr 90.08% / 90.41%<br>ar_nhr_oneshot 95.19% / 95.34%<br>ar_rhd 93.63% / 93.82% | 9/10; 9/10 | mismatch |
| dragonfly32 / 4MB | ar_fullmesh (166.027) &lt; ar_ring (235.724) &lt; ar_nhr (354.936) &lt; ar_rhd (589.682) &lt; ar_nhr_oneshot (848.336) | ar_fullmesh (167.070) &lt; ar_ring (238.080) &lt; ar_nhr (355.320) &lt; ar_rhd (590.020) &lt; ar_nhr_oneshot (848.700) | ar_fullmesh (178.468) &lt; ar_ring (294.720) &lt; ar_nhr (371.398) &lt; ar_rhd (613.784) &lt; ar_nhr_oneshot (872.002) | ar_fullmesh 93.03% / 93.61%<br>ar_ring 79.98% / 80.78%<br>ar_nhr 95.57% / 95.67%<br>ar_nhr_oneshot 97.29% / 97.33%<br>ar_rhd 96.07% / 96.13% | 10/10; 10/10 | match |

严格实测汇总：

| 项目 | 结果 |
|---|---:|
| 完整 block | 19/20 |
| 完整排序一致 block | 14/19 |
| inconclusive block | 1/20 |
| 可比较算法对 | 193 |
| TEN 1ns 排序一致算法对 | 184 |
| TEN 1ns 严格 pairwise agreement | 184/193 = 95.34% |
| TEN 10ns 排序一致算法对 | 184 |
| TEN 10ns 严格 pairwise agreement | 184/193 = 95.34% |

`ring32 / 4MB` 的 3 个已完成算法 pair 在两个时间步长下均匹配，但该 block 仍保持 `inconclusive`，不能把部分结果升级为完整五算法排序。两个时间步长下完整 block 的 Top-1 均为 `19/19 = 100%`，完整排序均为 `14/19 = 73.68%`。

### 5.4.1 高估检查

高估定义为 `TEN total_time_ns > UB max(taskCompletesTime(us)) × 1000`，只统计 98 个同时有 TEN 和 UB 完成时间的 case。

| TEN 时间步长 | 可比较 case | TEN 高于 UB case | 高估比例 |
|---|---:|---:|---:|
| 1ns | 98 | 0 | 0% |
| 10ns | 98 | 0 | 0% |

### 5.5 工程墙钟时间

本节的 wallclock 只表示进程执行时间，不等同于 TEN 理论完成时间或 UB 的模拟完成时间。TEN 现在按每个 algorithm case 分别启动进程，并在 1ns 和 10ns 下各记录一次；算法排序仍只在相同拓扑和 payload 的五个 case 之间比较。UB 使用 `ub_run_wallclock_seconds`，从 98 个完成 case 的当前 execution log 中重新解析；两个 timeout 没有有效的 UB `run` summary，不纳入数值汇总。构建、输入生成和 trace 解析时间不计入 UB 仿真行。

TEN 计时器在启动单个 TEN 子进程前开始，在 summary 输出校验和结果读取完成后停止，因此包括进程启动、输入加载、路由构造、模型计算、输出写入及 summary 解析；不包括 case 输入生成和 build。32-rank 的每个时间步长均为 100 次独立 algorithm-case 调用，不是按 topology × payload block 合并调用。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 最小 | 最大 |
|---|---|---:|---:|---:|---:|---:|
| TEN 1ns | 98 个与 UB 配对的 case（总 100 次调用，剔除 2 个 UB timeout） | 98 | 20.222 s | 0.206 s | 0.001 s | 2.853 s |
| TEN 10ns | 98 个与 UB 配对的 case（总 100 次调用，剔除 2 个 UB timeout） | 98 | 14.379 s | 0.147 s | 0.001 s | 2.915 s |
| UB 仿真 | 98 个已完成 case；2 个 timeout | 98 | 512.963 s | 5.234 s | 0.405 s | 33.364 s |

在与 UB 都有有效 run-only 时间的 98 个 case 上，TEN 1ns 的配对总时间为 `20.222 s`、平均约 `0.206 s/case`，因此 `UB/TEN = 25.37x`；TEN 10ns 的配对总时间为 `14.379 s`、平均约 `0.147 s/case`，因此 `UB/TEN = 35.67x`。该比值不是通信加速比，而是独立进程执行成本的参考；两个 timeout 不用右删失值替代。200 次 TEN 调用均未启动 ns-3 仿真，且独立 case 的 `total_time_ns` 与同一拓扑和 payload 下汇总出的排序结果逐项一致。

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
| TEN 时间步长 | 主结果 1ns；敏感性结果 10ns |
| TEN 参数 | MTU fragment 流水化、capacity_slots=1、聚合出口队列、ready-aware/work-conserving 调度、中间缓冲无限、phase-DAG critical path；每个 flow 由 UB-compatible HASH 从等价最短候选中确定性选择一条物理路径 |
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
- TEN 预测记录为 186 条（93 个可配对 case × 1ns、10ns），对应 186 次独立的单算法子进程调用，不是 20 个 block 调用；预测先于 UB 仿真完成并冻结；7 个 UB 超时 case 没有纳入本次配对记录；
- 路由契约验证通过：等价最短候选、`ub_hash_per_flow`、`UseShortestPaths=true` 和 `UsePacketSpray=false` 均被记录并复核；
- UB 完成 93/100 个 case，7 个 case 为 timeout，无普通 failed case；
- timeout case 为 `dragonfly256-custom__ar_fullmesh__16MB`、`dragonfly256-custom__ar_rhd__16MB`、`ring256__ar_fullmesh__16MB`、`ring256__ar_fullmesh__4MB`、`ring256__ar_nhr__16MB`、`ring256__ar_rhd__16MB` 和 `ring256__ar_rhd__4MB`；其中部分重点重跑使用 3600s，其余使用 1800s watchdog；
- 受 timeout 影响的 block 为 ring256/4MB、ring256/16MB 和 dragonfly256-custom/16MB，共 3/20 个 block 不完整；
- 最终证据只保留 TaskTrace；`task_statistics.csv` 和 `throughput.csv` 作为解析摘要保留；
- timeout case 没有被写入伪造的 UB 完成时间，涉及缺失算法的 pair 标记为不可比较。

### 6.4 实验结果矩阵

新增参考精度列按算法列出 1ns / 10ns 比例，计算为 TEN total_time_ns 换算为 us 后除以 UB taskCompletesTime(us) 的最大值；该列仅作绝对时间比例参考，不参与排序或结论，UB 超时或缺失结果记为 —。

下表中的 `a < b` 表示完成时间更小，`=` 表示精确 tie。两列 TEN 时间均由 `timing.total_time_ns` 换算为 us；UB 实测值取 `task_statistics.csv` 的 `max(taskCompletesTime(us))`。matched pairs 列按 `1ns; 10ns` 顺序记录。完整 block 的状态按 TEN 1ns 主结果与 UB 的 10 个 pairwise 比较确定：10/10 为 match，否则为 mismatch；timeout 或缺失算法为 inconclusive。对于不完整 block，只列出已完成算法的实测排序，并在 UB 实测排序中用粗体标出缺失算法；该 block 不作为完整排序结论。所有 tie 均原样保留。

| block | TEN 1ns 排序（完成时间，us） | TEN 10ns 排序（完成时间，us） | UB 实测排序（完成时间，us） | 参考精度（TEN/UB，1ns / 10ns） | matched pairs（1/10ns） | 状态 |
|---|---|---|---|---|---|---|
| fullmesh256 / 64KB | ar_fullmesh (0.032) &lt; ar_nhr (2.778) = ar_rhd (2.778) &lt; ar_ring (8.160) &lt; ar_nhr_oneshot (21.136) | ar_fullmesh (0.040) &lt; ar_nhr (2.880) = ar_rhd (2.880) &lt; ar_ring (10.200) &lt; ar_nhr_oneshot (21.280) | ar_fullmesh (0.060) &lt; ar_nhr (3.037) &lt; ar_rhd (3.057) &lt; ar_ring (15.676) &lt; ar_nhr_oneshot (21.736) | ar_fullmesh 53.12% / 66.40%<br>ar_ring 52.05% / 65.07%<br>ar_nhr 91.48% / 94.84%<br>ar_nhr_oneshot 97.24% / 97.90%<br>ar_rhd 90.88% / 94.22% | 9/10; 9/10 | mismatch |
| fullmesh256 / 256KB | ar_fullmesh (0.062) &lt; ar_nhr (10.610) = ar_rhd (10.610) &lt; ar_ring (15.810) &lt; ar_nhr_oneshot (84.048) | ar_fullmesh (0.080) &lt; ar_nhr (10.720) = ar_rhd (10.720) &lt; ar_ring (20.400) &lt; ar_nhr_oneshot (84.160) | ar_fullmesh (0.091) &lt; ar_nhr (11.016) &lt; ar_rhd (11.144) &lt; ar_ring (23.510) &lt; ar_nhr_oneshot (85.908) | ar_fullmesh 68.16% / 87.95%<br>ar_ring 67.25% / 86.77%<br>ar_nhr 96.31% / 97.31%<br>ar_nhr_oneshot 97.83% / 97.97%<br>ar_rhd 95.21% / 96.20% | 9/10; 9/10 | mismatch |
| fullmesh256 / 4MB | ar_fullmesh (0.676) &lt; ar_nhr (167.284) = ar_rhd (167.284) &lt; ar_ring (172.380) &lt; ar_nhr_oneshot (1342.352) | ar_fullmesh (0.680) &lt; ar_nhr (167.380) = ar_rhd (167.380) &lt; ar_ring (173.400) &lt; ar_nhr_oneshot (1342.400) | ar_fullmesh (0.720) &lt; ar_nhr (170.812) &lt; ar_rhd (173.424) &lt; ar_ring (182.586) &lt; ar_nhr_oneshot (1369.351) | ar_fullmesh 93.93% / 94.49%<br>ar_ring 94.41% / 94.97%<br>ar_nhr 97.93% / 97.99%<br>ar_nhr_oneshot 98.03% / 98.03%<br>ar_rhd 96.46% / 96.51% | 9/10; 9/10 | mismatch |
| fullmesh256 / 16MB | ar_fullmesh (2.642) &lt; ar_nhr (668.636) = ar_rhd (668.636) &lt; ar_ring (673.710) &lt; ar_nhr_oneshot (5368.880) | ar_fullmesh (2.660) &lt; ar_nhr (668.740) = ar_rhd (668.740) &lt; ar_ring (678.300) &lt; ar_nhr_oneshot (5368.960) | ar_fullmesh (2.753) &lt; ar_nhr (682.210) &lt; ar_rhd (693.037) &lt; ar_ring (693.475) &lt; ar_nhr_oneshot (5476.370) | ar_fullmesh 95.97% / 96.62%<br>ar_ring 97.15% / 97.81%<br>ar_nhr 98.01% / 98.03%<br>ar_nhr_oneshot 98.04% / 98.04%<br>ar_rhd 96.48% / 96.49% | 9/10; 9/10 | mismatch |
| ring256 / 64KB | ar_ring (8.160) &lt; ar_nhr (15.868) &lt; ar_nhr_oneshot (66.598) &lt; ar_fullmesh (84.164) &lt; ar_rhd (158.568) | ar_ring (10.200) &lt; ar_nhr (19.100) &lt; ar_nhr_oneshot (70.680) &lt; ar_fullmesh (85.490) &lt; ar_rhd (160.660) | ar_ring (15.676) &lt; ar_nhr (22.307) &lt; ar_nhr_oneshot (73.644) &lt; ar_rhd (163.233) &lt; ar_fullmesh (172.798) | ar_fullmesh 48.71% / 49.47%<br>ar_ring 52.05% / 65.07%<br>ar_nhr 71.14% / 85.62%<br>ar_nhr_oneshot 90.43% / 95.97%<br>ar_rhd 97.14% / 98.42% | 9/10; 9/10 | mismatch |
| ring256 / 256KB | ar_ring (15.810) &lt; ar_nhr (46.684) &lt; ar_nhr_oneshot (129.554) &lt; ar_fullmesh (336.072) &lt; ar_rhd (625.362) | ar_ring (20.400) &lt; ar_nhr (50.960) &lt; ar_nhr_oneshot (133.560) &lt; ar_fullmesh (337.320) &lt; ar_rhd (628.330) | ar_ring (23.510) &lt; ar_nhr (53.721) &lt; ar_nhr_oneshot (137.794) &lt; ar_fullmesh (424.774) &lt; ar_rhd (633.656) | ar_fullmesh 79.12% / 79.41%<br>ar_ring 67.25% / 86.77%<br>ar_nhr 86.90% / 94.86%<br>ar_nhr_oneshot 94.02% / 96.93%<br>ar_rhd 98.69% / 99.16% | 10/10; 10/10 | match |
| ring256 / 4MB | ar_ring (172.380) &lt; ar_nhr (634.174) &lt; ar_nhr_oneshot (1388.190)<br>缺少：ar_fullmesh、ar_rhd | ar_ring (173.400) &lt; ar_nhr (635.990) &lt; ar_nhr_oneshot (1392.360)<br>缺少：ar_fullmesh、ar_rhd | ar_ring (182.586) &lt; ar_nhr (653.866) &lt; ar_nhr_oneshot (1421.215)<br>缺少：ar_fullmesh、ar_rhd | ar_fullmesh — / —<br>ar_ring 94.41% / 94.97%<br>ar_nhr 96.99% / 97.27%<br>ar_nhr_oneshot 97.68% / 97.97%<br>ar_rhd — / — | 3/3; 3/3 | inconclusive |
| ring256 / 16MB | ar_ring (673.710) &lt; ar_nhr_oneshot (5414.808)<br>缺少：ar_fullmesh、ar_nhr、ar_rhd | ar_ring (678.300) &lt; ar_nhr_oneshot (5418.360)<br>缺少：ar_fullmesh、ar_nhr、ar_rhd | ar_ring (693.475) &lt; ar_nhr_oneshot (5528.233)<br>缺少：ar_fullmesh、ar_nhr、ar_rhd | ar_fullmesh — / —<br>ar_ring 97.15% / 97.81%<br>ar_nhr — / —<br>ar_nhr_oneshot 97.95% / 98.01%<br>ar_rhd — / — | 1/1; 1/1 | inconclusive |
| ndfm16x16 / 64KB | ar_fullmesh (0.289) &lt; ar_rhd (2.778) &lt; ar_nhr (5.258) &lt; ar_ring (16.320) &lt; ar_nhr_oneshot (21.136) | ar_fullmesh (0.310) &lt; ar_rhd (2.880) &lt; ar_nhr (5.400) &lt; ar_ring (20.400) &lt; ar_nhr_oneshot (21.280) | ar_fullmesh (0.564) &lt; ar_rhd (3.057) &lt; ar_nhr (5.661) &lt; ar_nhr_oneshot (21.736) &lt; ar_ring (29.976) | ar_fullmesh 51.21% / 54.93%<br>ar_ring 54.44% / 68.05%<br>ar_nhr 92.89% / 95.39%<br>ar_nhr_oneshot 97.24% / 97.90%<br>ar_rhd 90.88% / 94.22% | 9/10; 9/10 | mismatch |
| ndfm16x16 / 256KB | ar_fullmesh (1.108) &lt; ar_rhd (10.610) &lt; ar_nhr (20.444) &lt; ar_ring (31.620) &lt; ar_nhr_oneshot (84.048) | ar_fullmesh (1.120) &lt; ar_rhd (10.720) &lt; ar_nhr (20.600) &lt; ar_ring (40.800) &lt; ar_nhr_oneshot (84.160) | ar_fullmesh (1.396) &lt; ar_rhd (11.144) &lt; ar_nhr (21.137) &lt; ar_ring (45.643) &lt; ar_nhr_oneshot (85.908) | ar_fullmesh 79.35% / 80.21%<br>ar_ring 69.28% / 89.39%<br>ar_nhr 96.72% / 97.46%<br>ar_nhr_oneshot 97.83% / 97.97%<br>ar_rhd 95.21% / 96.20% | 10/10; 10/10 | match |
| ndfm16x16 / 4MB | ar_fullmesh (16.734) &lt; ar_rhd (167.284) &lt; ar_nhr (324.574) &lt; ar_ring (339.660) &lt; ar_nhr_oneshot (1342.352) | ar_fullmesh (16.750) &lt; ar_rhd (167.380) &lt; ar_nhr (324.720) &lt; ar_ring (341.700) &lt; ar_nhr_oneshot (1342.400) | ar_fullmesh (18.449) &lt; ar_rhd (173.424) &lt; ar_nhr (332.040) &lt; ar_ring (358.614) &lt; ar_nhr_oneshot (1369.351) | ar_fullmesh 90.70% / 90.79%<br>ar_ring 94.71% / 95.28%<br>ar_nhr 97.75% / 97.80%<br>ar_nhr_oneshot 98.03% / 98.03%<br>ar_rhd 96.46% / 96.51% | 10/10; 10/10 | match |
| ndfm16x16 / 16MB | ar_fullmesh (68.180) &lt; ar_rhd (668.636) &lt; ar_nhr (1297.788) &lt; ar_ring (1342.320) &lt; ar_nhr_oneshot (5368.880) | ar_fullmesh (68.190) &lt; ar_rhd (668.740) &lt; ar_nhr (1297.940) &lt; ar_ring (1351.500) &lt; ar_nhr_oneshot (5368.960) | ar_fullmesh (73.117) &lt; ar_rhd (693.037) &lt; ar_nhr (1325.414) &lt; ar_ring (1380.381) &lt; ar_nhr_oneshot (5476.370) | ar_fullmesh 93.25% / 93.26%<br>ar_ring 97.24% / 97.91%<br>ar_nhr 97.92% / 97.93%<br>ar_nhr_oneshot 98.04% / 98.04%<br>ar_rhd 96.48% / 96.49% | 10/10; 10/10 | match |
| clos32l8s / 64KB | ar_fullmesh (4.356) &lt; ar_nhr (17.693) &lt; ar_rhd (21.894) &lt; ar_nhr_oneshot (31.664) &lt; ar_ring (338.640) | ar_fullmesh (4.640) &lt; ar_nhr (18.600) &lt; ar_rhd (23.060) &lt; ar_nhr_oneshot (32.080) &lt; ar_ring (346.800) | ar_fullmesh (7.753) &lt; ar_nhr (28.247) &lt; ar_rhd (29.998) &lt; ar_nhr_oneshot (39.927) &lt; ar_ring (670.914) | ar_fullmesh 56.19% / 59.85%<br>ar_ring 50.47% / 51.69%<br>ar_nhr 62.64% / 65.85%<br>ar_nhr_oneshot 79.31% / 80.35%<br>ar_rhd 72.99% / 76.87% | 10/10; 10/10 | match |
| clos32l8s / 256KB | ar_fullmesh (13.515) &lt; ar_nhr (33.536) &lt; ar_rhd (57.988) &lt; ar_nhr_oneshot (94.596) &lt; ar_ring (369.240) | ar_fullmesh (13.890) &lt; ar_nhr (34.870) &lt; ar_rhd (59.940) &lt; ar_nhr_oneshot (94.960) &lt; ar_ring (387.600) | ar_fullmesh (17.483) &lt; ar_nhr (44.508) &lt; ar_rhd (66.992) &lt; ar_nhr_oneshot (104.087) &lt; ar_ring (702.248) | ar_fullmesh 77.30% / 79.45%<br>ar_ring 52.58% / 55.19%<br>ar_nhr 75.35% / 78.35%<br>ar_nhr_oneshot 90.88% / 91.23%<br>ar_rhd 86.56% / 89.47% | 10/10; 10/10 | match |
| clos32l8s / 4MB | ar_fullmesh (193.406) &lt; ar_nhr (333.572) &lt; ar_ring (619.140) &lt; ar_rhd (770.976) &lt; ar_nhr_oneshot (1352.884) | ar_fullmesh (193.700) &lt; ar_nhr (336.390) &lt; ar_ring (632.400) &lt; ar_rhd (775.760) &lt; ar_nhr_oneshot (1353.300) | ar_fullmesh (205.355) &lt; ar_nhr (353.071) &lt; ar_rhd (803.186) &lt; ar_ring (955.353) &lt; ar_nhr_oneshot (1387.530) | ar_fullmesh 94.18% / 94.32%<br>ar_ring 64.81% / 66.20%<br>ar_nhr 94.48% / 95.28%<br>ar_nhr_oneshot 97.50% / 97.53%<br>ar_rhd 95.99% / 96.59% | 9/10; 9/10 | mismatch |
| clos32l8s / 16MB | ar_fullmesh (767.506) &lt; ar_ring (1120.980) &lt; ar_nhr (1291.580) &lt; ar_rhd (3051.434) &lt; ar_nhr_oneshot (5379.412) | ar_fullmesh (767.870) &lt; ar_ring (1137.300) &lt; ar_nhr (1295.250) &lt; ar_rhd (3059.030) &lt; ar_nhr_oneshot (5379.760) | ar_fullmesh (797.510) &lt; ar_nhr (1338.932) &lt; ar_ring (1475.868) &lt; ar_rhd (3165.882) &lt; ar_nhr_oneshot (5494.548) | ar_fullmesh 96.24% / 96.28%<br>ar_ring 75.95% / 77.06%<br>ar_nhr 96.46% / 96.74%<br>ar_nhr_oneshot 97.90% / 97.91%<br>ar_rhd 96.38% / 96.62% | 9/10; 9/10 | mismatch |
| dragonfly256-custom / 64KB | ar_fullmesh (6.201) &lt; ar_nhr (23.336) &lt; ar_rhd (28.598) &lt; ar_nhr_oneshot (32.248) &lt; ar_ring (448.800) | ar_fullmesh (6.290) &lt; ar_nhr (24.040) &lt; ar_rhd (29.020) &lt; ar_nhr_oneshot (32.680) &lt; ar_ring (459.000) | ar_fullmesh (12.658) &lt; ar_nhr (36.977) &lt; ar_rhd (37.669) &lt; ar_nhr_oneshot (40.936) &lt; ar_ring (889.856) | ar_fullmesh 48.99% / 49.69%<br>ar_ring 50.44% / 51.58%<br>ar_nhr 63.11% / 65.01%<br>ar_nhr_oneshot 78.78% / 79.83%<br>ar_rhd 75.92% / 77.04% | 10/10; 10/10 | match |
| dragonfly256-custom / 256KB | ar_fullmesh (20.884) &lt; ar_nhr (56.305) &lt; ar_rhd (88.570) &lt; ar_nhr_oneshot (95.182) &lt; ar_ring (487.050) | ar_fullmesh (21.080) &lt; ar_nhr (56.830) &lt; ar_rhd (89.000) &lt; ar_nhr_oneshot (95.560) &lt; ar_ring (510.000) | ar_fullmesh (27.832) &lt; ar_nhr (70.194) &lt; ar_rhd (98.838) &lt; ar_nhr_oneshot (105.098) &lt; ar_ring (928.495) | ar_fullmesh 75.04% / 75.74%<br>ar_ring 52.46% / 54.93%<br>ar_nhr 80.21% / 80.96%<br>ar_nhr_oneshot 90.57% / 90.92%<br>ar_rhd 89.61% / 90.05% | 10/10; 10/10 | match |
| dragonfly256-custom / 4MB | ar_fullmesh (317.908) &lt; ar_nhr (715.446) &lt; ar_ring (768.060) &lt; ar_rhd (1280.106) &lt; ar_nhr_oneshot (1353.470) | ar_fullmesh (318.130) &lt; ar_nhr (716.480) &lt; ar_ring (785.400) &lt; ar_rhd (1280.520) &lt; ar_nhr_oneshot (1353.920) | ar_fullmesh (335.576) &lt; ar_nhr (742.407) &lt; ar_ring (1214.795) &lt; ar_nhr_oneshot (1388.541) &lt; ar_rhd (1388.847) | ar_fullmesh 94.74% / 94.80%<br>ar_ring 63.23% / 64.65%<br>ar_nhr 96.37% / 96.51%<br>ar_nhr_oneshot 97.47% / 97.51%<br>ar_rhd 92.17% / 92.20% | 9/10; 9/10 | mismatch |
| dragonfly256-custom / 16MB | ar_ring (1771.740) &lt; ar_nhr (2827.662) &lt; ar_nhr_oneshot (5379.998)<br>缺少：ar_fullmesh、ar_rhd | ar_ring (1657.500) &lt; ar_nhr (2829.000) &lt; ar_nhr_oneshot (5380.360)<br>缺少：ar_fullmesh、ar_rhd | ar_ring (2234.686) &lt; ar_nhr (2962.226) &lt; ar_nhr_oneshot (5495.559)<br>缺少：ar_fullmesh、ar_rhd | ar_fullmesh — / —<br>ar_ring 79.28% / 74.17%<br>ar_nhr 95.46% / 95.50%<br>ar_nhr_oneshot 97.90% / 97.90%<br>ar_rhd — / — | 3/3; 3/3 | inconclusive |

### 6.5 工程墙钟时间

本节 wallclock 只表示进程执行时间，不等同于 TEN 理论完成时间或 UB 的模拟完成时间。TEN 按 case 分别记录 1ns、10ns 预测进程时间；UB 使用 `ub_run_wallclock_seconds`，即 UB 仿真程序完成计算所需的 run-only 时间。构建和输入生成时间不计入，trace 解析时间也不计入 UB run-only；timeout case 没有有效的 UB wallclock。下表只汇总双方都成功的 93 个配对 case。

TEN 的每条记录从对应时间步长下单个子进程启动前计时，到 summary 输出校验和预测结果读取完成后停止，因此包含进程启动、输入/路由加载、TEN 计算和摘要解析；不包含 case 输入生成或 build。93 × 2 的 186 条记录是独立 case-level 调用。UB 的 run-only 从 UB 仿真计算启动到仿真程序结束，排除输入生成、build 和 trace 解析；两者均不把模型完成时间或模拟虚拟时间当作 wallclock。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 最小 | 最大 |
|---|---|---:|---:|---:|---:|---:|
| TEN 1ns | 93 个配对成功 case | 93 | 2150.495 s | 23.124 s | 0.009 s | 448.832 s |
| TEN 10ns | 93 个配对成功 case | 93 | 619.332 s | 6.659 s | 0.009 s | 141.739 s |
| UB 仿真 | 93 个已完成 case；7 个 timeout | 93 | 5219.332 s | 56.122 s | 0.924 s | 611.029 s |

对 93 个配对 case，`UB/TEN` 的总时间比为：1ns `2.43x`、10ns `8.43x`。这些比值只反映当前工具执行成本，不是通信加速比。

### 6.6 256-Rank 结果记录

严格实测视图下，UB 的 20 个 topology × payload block 中，17 个 block 的五种算法全部完成，3 个 block 因 timeout 不完整。7 个 timeout case 仍保留在矩阵和失败清单中；它们导致 23 个理论 pair 不可比较，因此严格实测视图的分母为 `200 - 23 = 177`，而不是用 timeout 值替代完成时间。

| TEN 结果 | 匹配 pair | 可比较 pair | 严格一致率 |
|---|---:|---:|---:|
| TEN 1ns（主结果） | 168 | 177 | 94.92% |
| TEN 10ns（敏感性） | 168 | 177 | 94.92% |

TEN 的 1ns/10ns 排序在 20/20 个 block、200/200 个 pair 上保持相同关系。fullmesh256 的 `ar_nhr = ar_rhd` 是反复出现的精确 tie，表中保留 tie，不按 UB 排序强行打破。17 个完整 block 中，两个时间步长的 Top-1 均为 `17/17 = 100%`，完整排序均为 `12/17 = 70.59%`。主结论是相对算法排序的一致性，而不是 TEN 对绝对 UB 完成时间的准确预测。

### 6.6.1 高估检查

高估定义为 `TEN total_time_ns > UB max(taskCompletesTime(us)) × 1000`，只统计 93 个同时有 TEN 和 UB 完成时间的 case。

| TEN 时间步长 | 可比较 case | TEN 高于 UB case | 高估比例 |
|---|---:|---:|---:|
| 1ns | 93 | 0 | 0% |
| 10ns | 93 | 0 | 0% |

## 七、三个实验的统一分析

> 本节的实验统计已按当前结果目录更新；mismatch 的机制解释仍需结合 trace 和更细粒度证据独立确认。当前 TEN 的正式模型定义以第二至第四节为准。

### 7.1 相对排序能力

三组实验的主要结论都以同一 topology × payload block 内的算法相对排序为中心，而不是以 TEN 与 UB 的绝对完成时间是否相等为中心。主结果采用当前目录中的 TEN 1ns 结果，同时列出 10ns 敏感性结果；TEN tie 不被人为打破，timeout、failed 和 incomplete case 不伪造完成时间。

| 实验 | TEN 结果 | 匹配 pair | 可比较 pair | 严格一致率 |
|---|---|---:|---:|---:|
| 32-rank | 1ns | 184 | 193 | 95.34% |
| 32-rank | 10ns | 184 | 193 | 95.34% |
| 256-rank | 1ns | 168 | 177 | 94.92% |
| 256-rank | 10ns | 168 | 177 | 94.92% |
| A7 / 144-rank | 1ns | 38 | 40 | 95.00% |
| A7 / 144-rank | 10ns | 38 | 40 | 95.00% |

三个实验必须作为相互独立的排序验证结果，不能把 pair 放入同一个分母后再计算“总体准确率”。32-rank 的两个时间步长均为 `184/193 = 95.34%`，严格 mismatch 为 9 个；19 个完整 block 中 Top-1 为 `19/19 = 100%`，完整排序为 `14/19 = 73.68%`。256-rank 的两个时间步长均为 `168/177 = 94.92%`，严格 mismatch 为 9 个；17 个完整 block 中 Top-1 为 `17/17 = 100%`，完整排序为 `12/17 = 70.59%`。A7 的两个时间步长均为 `38/40 = 95.00%`，严格 mismatch 为 2 个；Top-1 为 `4/4 = 100%`，完整排序为 `2/4 = 50.00%`。跨实验分析只用于判断某种 mismatch 机制是否重复出现，不产生合并后的主结果或普适“预测正确概率”。

### 7.2 Mismatch 的集中分布

当前三组实验的严格 mismatch 分布如下；比例的分母是各拓扑家族中实际可比较的 pair：

| 拓扑家族 | 32-rank mismatch / 可比较 pair | 32-rank mismatch 比例 | 256-rank mismatch / 可比较 pair | 256-rank mismatch 比例 |
|---|---:|---:|---:|---:|
| FullMesh | 5/40 | 12.50% | 4/40 | 10.00% |
| Ring | 0/33 | 0.00% | 1/24 | 4.17% |
| ND-FullMesh | 1/40 | 2.50% | 1/40 | 2.50% |
| Clos | 1/40 | 2.50% | 2/40 | 5.00% |
| custom Dragonfly-like | 2/40 | 5.00% | 1/33 | 3.03% |

A7 不属于上面两个规模的拓扑家族矩阵，单独统计为 `2/40 = 5.00%`；两个翻转分别出现在 64KB 的 `ar_nhr/ar_rhd` 和 4MB 的 `ar_ring/ar_rhd`。

当前结果显示，mismatch 仍集中在 FullMesh 的 NHR/RHD tie、少数 Ring/ND-FullMesh/Clos/Dragonfly-like 局部算法对，以及 A7 的两个局部算法对；这些现象描述排序分布，不等同于已经完成的端口级根因定位。

其中 FullMesh 的一个重复模式在两个规模中独立复现：

1. FullMesh 上 `ar_nhr = ar_rhd`：32-rank 和 256-rank 各有 4 个 payload。TEN 给出精确 tie，UB 则测得 `ar_nhr < ar_rhd`，属于“模型 tie 对 UB 严格次序”，不是 TEN 给出相反赢家。
2. 其余 mismatch 是拓扑和 payload 相关的局部顺序差异：32-rank 的 9 个 mismatch 中有 1 个额外的 FullMesh 严格翻转和 4 个其他拓扑 mismatch；256-rank 的 5 个非 FullMesh mismatch 分布在 Ring、ND-FullMesh、Clos 和 custom Dragonfly-like；A7 另有 2 个。由于这些局部差异没有统一的跨规模重复模式，不能仅凭当前汇总表归结为单一调度机制。

解释结果时应把 tie 与严格顺序翻转分开，并保留 timeout 导致的不可比较 pair；不应把当前排序 mismatch 直接解释为 TEN 的绝对时间误差。

### 7.3 已排除的主要因素

首先，mismatch 不是由 TEN 和 UB 使用了不同的 AllReduce 逻辑 schedule 导致。`ten_theory_bound_ranker.py::build_collective_plan()` 直接调用生成 `traffic.csv` 的同一套 `generate_logic_comm_pairs()` 和算法 schedule builder，并检查两者的 phase/pair projection 完全一致；TEN 和 UB 输入也都要求一个 phase 的全部 task 完成后才释放下一 phase。

其次，当前主矩阵中的 mismatch 不能归因于算法专属地修改路由或运行时自适应换路。32-rank 的 100 个 case 全部通过当前 routing contract 校验；256-rank 的 100 个 case 全部通过 `routing_contract` 校验，同一拓扑的 case 使用相同 `routing_hash` 和相同候选生成规则。FullMesh、Ring 和 ND-FullMesh 的逐跳候选确实只有一个；但 Clos 和 Dragonfly-like 保留了多条等价最短候选（32-rank 分别为 224/324 个多候选规则，256-rank 分别为 7,936/7,312 个，最大候选数分别为 4/5 和 8/6）。TEN 与 UB 都按固定的 `ub_hash_per_flow` 选择每个 flow 的一条实际物理路径，不使用 multipath、ECMP、packet spray 或拥塞自适应换路。因此 HASH 候选分布仍可能改变 Clos/Dragonfly-like 的共享链路负载，但它是预先冻结且算法间不变的输入因素，不能简单写成“没有候选路径”。

再次，当前 1ns 与 10ns 没有造成排序变化：32-rank 的 20 个 block、256-rank 的 20 个 block、A7 的 4 个 block 均保持相同关系。因此本轮观察到的 mismatch 不是由这两个时间步长之间的离散层映射变化造成的。

### 7.4 MTU fragment 流水与跨 hop 资源竞争

当前 TEN 已经把逻辑 action 映射为有序 MTU fragment stream，并在每个 hop 上分别维护 fragment 的 ready 时间、序列化位置和下游可注入时间。一个 fragment 在前一跳传播时，发送端可以继续序列化同一 flow 的后续 fragment；前后 fragment 也可以在不同 hop 上同时处于传输状态。传播/转发等待与链路序列化时间分开计算，离散时间层只用于扫描和批量推进。

连续 MTU 的 packed 表示只压缩内部状态和队列操作，不把不同 action 合并为同一个 flow，也不把多个 MTU 变成更大的传输单元。每个 MTU 的序列化位置、ready 时间、下游注入和完成计数仍按 MTU 级规则推进。因此当前 TEN 已能表示基本的 MTU 流水，但没有复现 UB 的全部 packet/transport/credit 细节。

UB 侧还会把 WQE 切成 TA segment 和 packet，并由交换机 allocator、端口队列和 credit 共同决定每个 packet 的发送时机；transport/transaction completion 也可能晚于最后一个正向数据 packet。因此，当前剩余局部 mismatch 的候选原因应表述为 TEN 与 UB 在资源竞争和完成边界上的粒度差异，而不能再表述为 TEN 完全没有 MTU 流水。

这种边界对不同算法的影响不一定同方向：长流更容易获得跨 hop 的 packet pipeline 收益，密集短流则更容易受到端口仲裁、credit 和控制响应影响。当前结果只能支持这一模型边界解释，不能仅凭排序表断定某个局部 mismatch 的唯一根因。

### 7.5 FullMesh：理想 tie 与反向 ACK 流量

在 2 的幂 rank 数下，NHR 和 RHD 具有相同的 phase 数、每 phase action 数和每 phase 字节量。FullMesh 中所有 host pair 都是一跳直连，TEN 又只建模正向数据 action，因此两种 peer permutation 在模型中退化为完全相同的资源问题。代表性内部统计为：

| 规模与 payload | NHR/RHD phase | action | logical bytes | TEN 1ns |
|---|---:|---:|---:|---:|
| 32-rank / 1MB | 10 | 320 | 65,011,712B | 40.736us |
| 256-rank / 4MB | 16 | 4,096 | 2,139,095,040B | 167.284us |

UB 则仍然存在 TEN 没有建模的反向控制流。`ub-transport.cc::BuildCurrentAckDecision()` 在关闭 retransmission 时仍设置 `shouldAck=true`，每个收到的数据 packet 都会触发 transport response；URMA_WRITE 完成还需要 `ub-transaction.cc::ExecuteRemoteWriteAndBuildAck()` 生成 transaction ACK。

两种算法的方向结构不同。RHD 的 XOR peer 在每个 phase 形成成对双向数据交换，因此 `A -> B` 方向既承载 A 发往 B 的数据，也承载 B 发往 A 的反向 ACK。NHR 多数 phase 是 `r -> r-delta` 的单向循环，数据方向和反向 ACK 通常分布在相反的 full-duplex wire 上。该机制会使 UB 中 RHD 比理想数据模型承担更多同向控制流竞争，而 TEN 中二者仍保持 tie。

八个 FullMesh block 中，UB 均测得 NHR 略快于 RHD，因而打破 TEN 中的理想 tie。反向协议流量是与代码和跨规模结果一致的候选解释；但最终实验没有保留 PacketTrace/PortTrace，因此 ACK 字节在具体端口上的贡献比例仍未被直接测量，不能把这一比例写成已完成的端口级根因证明。

### 7.6 Clos、Dragonfly-like 与其他局部翻转

当前结果中，32-rank 有 5 个 FullMesh mismatch（其中 4 个是 NHR/RHD tie、1 个是 4MB 的严格翻转）以及 4 个其他拓扑 mismatch；256-rank 有 4 个 FullMesh tie mismatch 以及 5 个其他拓扑 mismatch；A7 还有 2 个局部 mismatch。当前 TEN 的调度器保留多个 action flow，但数据结构使用出口级聚合队列，并在 MTU 粒度上执行 ready-aware、work-conserving 调度；中间 buffer 为 unbounded。它没有显式复现 UB 的 ingress-port VOQ、有限队列、CBFC credit、packet allocator 和反向 ACK。UB 则按 packet 在端口队列之间仲裁，实际到达次序和控制流共同影响发送时机。Clos/Dragonfly-like 中固定 HASH 候选分布还会把不同算法的 flow 映射到不同的共享 uplink/global-link 热点；两者的资源竞争粒度仍然不同。

不同算法产生的 task 数也相差几个数量级：

| rank 数 | `ar_fullmesh` / `ar_ring` | `ar_nhr` / `ar_rhd` | `ar_nhr_oneshot` |
|---:|---:|---:|---:|
| 32 | 1,984 | 320 | 62 |
| 256 | 130,560 | 4,096 | 510 |

因此，稀疏长流可能从 packet pipeline 获益，密集小流可能更容易受端口仲裁、ACK、队列和 CBFC backpressure 影响。该差异可以作为 Clos、Dragonfly-like 和 A7 局部次序差异的候选解释，但不能从当前汇总结果推导唯一因果链。ND-FullMesh 在 32-rank 和 256-rank 均为 1/40 个 mismatch，说明规则化、较多直连的拓扑在本矩阵中更接近 TEN 当前的 action/link 抽象。

不过，最终证据只保留 TaskTrace 及其 `task_statistics.csv`、`throughput.csv` 摘要，没有 PortTrace、PacketTrace 或 queue/credit 事件。TaskTrace 可以证明完成次序发生了变化，却不能单独定位某个 Clos uplink、Dragonfly global link、ACK 或 CBFC stall 是唯一根因。因此，本节对 32-rank、256-rank 和 A7 剩余局部 mismatch 的解释属于“代码支持且与分布一致的机制假设”，不能升级为端口级已验证根因。

### 7.7 时间步长稳定性

当前结果中，32-rank 的 1ns/10ns 排序在 20 个 block 中全部稳定，256-rank 的 1ns/10ns 排序在 20 个 block 中全部稳定，A7 的 1ns/10ns 排序在 4 个 block 中全部稳定。三组实验的 1ns 与 10ns pairwise 统计完全相同。

因此，本报告将 1ns 作为主结果，将 10ns 作为敏感性结果。时间步长稳定只说明当前两个离散扫描步长没有改变排序，不代表 TEN 与 UB 的 packet/transport 语义已经完全等价。

### 7.8 Wallclock 与模型完成时间的边界

三个实验都必须区分 TEN/UB 的进程 wallclock 与模型完成时间。TEN 的 `total_time_ns` 和 UB 的 `taskCompletesTime(us)` 用于排序比较；wallclock 只表示机器运行程序所需时间，不代表网络完成时间、模拟虚拟时间或算法复杂度证明。

32-rank 的 TEN 按 case 独立计时：1ns 的 100 个调用总计 `20.222s`，10ns 的 100 个调用总计 `14.379s`；UB 的 98 个已完成 case 总计 `512.963s`。按总时间计算，`UB/TEN` 分别为 1ns `25.37x`、10ns `35.67x`。这只是工具执行成本参照，不是通信加速比。

256-rank 配对结果中，TEN 1ns、10ns 的总 wallclock 分别为 `2150.495s`、`619.332s`，93 个配对 case 的平均值分别为 `23.124s`、`6.659s`；UB 总 wallclock 为 `5219.332s`，平均 `56.122s`。按总时间计算，`UB/TEN` 分别为 1ns `2.43x`、10ns `8.43x`。这个差异只能说明当前实现的执行成本不同，不能直接推导 TEN 的理论排序错误或绝对时间准确。

A7 的 TEN 1ns、10ns 总 wallclock 分别为 `66.984s`、`71.793s`，20 个 case 的平均值分别为 `3.349s`、`3.590s`；UB 总 wallclock 为 `498.553s`，平均 `24.928s`。按总时间计算，`UB/TEN` 分别为 1ns `7.44x`、10ns `6.94x`。

### 7.9 模型边界、证据边界与统一结论

TEN 与 UB 不是同一个模型。TEN 已包含 action 到 MTU fragment 的映射、MTU 级流水化、传播/转发等待与序列化分离、固定 per-flow HASH 路径、出口级聚合队列、ready-aware/work-conserving 调度和 phase-DAG critical path；但仍不包含 UB 的完整 packet allocator、ingress-port VOQ、有限协议队列、CBFC credit、transport ACK、transaction ACK、CNP、PFC、重传、拥塞控制及全部 completion 细节。UB 侧固定使用 CBFC、SP、HASH、`UseShortestPaths=true`、`UsePacketSpray=false`、`EnableRetrans=false`。两者的差异必须作为模型边界写入结论，不能隐藏。

最终排序证据只使用 TaskTrace 派生的 `task_statistics.csv` 和 `throughput.csv` 摘要；PortTrace、PacketTrace 和其他 trace 不作为最终证据。32-rank 的 `ring32__ar_fullmesh__4MB` 和 `ring32__ar_rhd__4MB` 为 timeout，影响 `ring32 / 4MB` block；256-rank 的 7 个 timeout 影响 3 个 block。这些 case 均保留原状态，相关 pair 只记为不可比较，不使用右删失值替代严格实测结果。`dragonfly32` 和 `dragonfly256-custom` 都是 custom Dragonfly-like realization，`canonical_dragonfly=false`，不能将其结果推广为 canonical Dragonfly 的一般结论。

三个实验支持同一方向的结论：32-rank 的 1ns/10ns 均为 `184/193 = 95.34%`，256-rank 的 1ns/10ns 均为 `168/177 = 94.92%`，A7 的 1ns/10ns 均为 `38/40 = 95.00%`。这些比例分别属于各自实验，不能合并为总体准确率。当前 evidence 支持 TEN 在固定 schedule、固定 per-flow HASH 路径和当前 MTU/出口队列抽象下提供有用的拓扑感知 AllReduce 相对排序预测；剩余 mismatch 仍应从 packet/transport completion、反向控制流和共享交换结构的 packet/credit 调度角度进一步验证。当前证据不支持把 TEN `total_time_ns` 当作 UB 绝对完成时间的精确替代，也不允许根据 UB 结果反向拟合 TEN 参数。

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
| TEN 参数 | 1ns/10ns、capacity_slots=1、MTU fragment 流水化、聚合出口队列、ready-aware/work-conserving 调度、`ub_hash_per_flow`、HASH、`UseShortestPaths=true`、`UsePacketSpray=false`、RTP、priority=7、中间缓冲无限、phase-DAG critical path |
| TEN 端点选择 | 默认 endpoint/injection seed=0；`ar_rhd/16MB` 的 1ns、10ns 结果使用 seed=2，按结果目录中的实际运行参数记录 |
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
- TEN 1ns 和 10ns 标定均完成 20/20 个 case，状态全部为 success；
- 单线程 UB 仿真完成 20/20 个 case，状态全部为 success，均存在 simulation-finished 标记和 `task_statistics.csv`，没有 timeout、failed 或缺失完成时间；
- 排序只使用 TEN 的 modeled completion time 和 UB 的模拟任务完成时间，不使用两种工具的 wallclock；
- 所有 40 个算法对均可比较，TEN 与 UB 在本矩阵中均没有完成时间 tie。
- TEN 当前每个 case 只保留 `ten_summary.json`；多 case ranking 另外输出 `group_ranking.json`，summary 输出不生成 debug 诊断目录；
- TEN 根记录 `ten_wallclock.csv` 使用精简字段，保留 `predicted_time_ns`、`wallclock_seconds`、状态和时间戳；UB 根记录使用 `ub_wallclock_mtp1.csv` 的 `ub_run_wallclock_seconds`，两者均属于工程运行成本证据，不是网络完成时间。

### 8.4 实验结果矩阵

新增参考精度列按算法列出 1ns / 10ns 比例，计算为 TEN total_time_ns 换算为 us 后除以 UB taskCompletesTime(us) 的最大值；该列仅作绝对时间比例参考，不参与排序或结论，UB 超时或缺失结果记为 —。

下表中 `a < b` 表示 a 的完成时间更小。TEN 原始结果由 ns 换算为 us；UB 结果由 20 个 `task_statistics.csv` 重新计算 `max(taskCompletesTime(us))`。matched pairs 表示同一 payload 下 10 个无序算法对中，TEN 与 UB 给出相同严格次序的数量。

| payload block | TEN 1ns 排序（完成时间，us） | TEN 10ns 排序（完成时间，us） | UB 实测排序（完成时间，us） | 参考精度（TEN/UB，1ns / 10ns） | matched pairs（1/10ns） | 状态 |
|---|---|---|---|---|---:|---|
| 64KB | ar_fullmesh (0.930 us) &lt; ar_nhr (9.724 us) &lt; ar_rhd (10.620 us) &lt; ar_nhr_oneshot (23.824 us) &lt; ar_ring (102.960 us) | ar_fullmesh (0.950 us) &lt; ar_nhr (9.960 us) &lt; ar_rhd (10.860 us) &lt; ar_nhr_oneshot (24.160 us) &lt; ar_ring (102.960 us) | ar_fullmesh (1.631362 us) &lt; ar_rhd (13.642707 us) &lt; ar_nhr (15.164196 us) &lt; ar_nhr_oneshot (27.079187 us) &lt; ar_ring (199.069957 us) | ar_fullmesh 57.01% / 58.23%<br>ar_ring 51.72% / 51.72%<br>ar_nhr 64.12% / 65.68%<br>ar_nhr_oneshot 87.98% / 89.22%<br>ar_rhd 77.84% / 79.60% | 9/10; 9/10 | mismatch |
| 256KB | ar_fullmesh (1.788 us) &lt; ar_nhr (17.617 us) &lt; ar_rhd (28.358 us) &lt; ar_nhr_oneshot (80.000 us) &lt; ar_ring (131.560 us) | ar_fullmesh (1.930 us) &lt; ar_nhr (18.010 us) &lt; ar_rhd (28.640 us) &lt; ar_nhr_oneshot (80.320 us) &lt; ar_ring (137.280 us) | ar_fullmesh (2.460490 us) &lt; ar_nhr (23.224151 us) &lt; ar_rhd (31.747376 us) &lt; ar_nhr_oneshot (84.375971 us) &lt; ar_ring (227.835763 us) | ar_fullmesh 72.67% / 78.44%<br>ar_ring 57.74% / 60.25%<br>ar_nhr 75.86% / 77.55%<br>ar_nhr_oneshot 94.81% / 95.19%<br>ar_rhd 89.32% / 90.21% | 10/10; 10/10 | match |
| 4MB | ar_fullmesh (15.438 us) &lt; ar_nhr (161.024 us) &lt; ar_ring (304.304 us) &lt; ar_rhd (345.652 us) &lt; ar_nhr_oneshot (1,203.472 us) | ar_fullmesh (15.480 us) &lt; ar_nhr (161.470 us) &lt; ar_ring (311.740 us) &lt; ar_rhd (345.970 us) &lt; ar_nhr_oneshot (1,203.760 us) | ar_fullmesh (19.286812 us) &lt; ar_nhr (168.838842 us) &lt; ar_rhd (389.692715 us) &lt; ar_ring (403.378222 us) &lt; ar_nhr_oneshot (1,230.311651 us) | ar_fullmesh 80.04% / 80.26%<br>ar_ring 75.44% / 77.28%<br>ar_nhr 95.37% / 95.64%<br>ar_nhr_oneshot 97.82% / 97.84%<br>ar_rhd 88.70% / 88.78% | 9/10; 9/10 | mismatch |
| 16MB | ar_fullmesh (62.687 us) &lt; ar_nhr (616.124 us) &lt; ar_ring (750.750 us) &lt; ar_rhd (1,498.384 us) &lt; ar_nhr_oneshot (4,798.592 us) | ar_fullmesh (63.190 us) &lt; ar_nhr (616.660 us) &lt; ar_ring (757.900 us) &lt; ar_rhd (1,498.720 us) &lt; ar_nhr_oneshot (4,798.980 us) | ar_fullmesh (73.522146 us) &lt; ar_nhr (638.291609 us) &lt; ar_ring (859.339302 us) &lt; ar_rhd (1,535.562630 us) &lt; ar_nhr_oneshot (4,897.305827 us) | ar_fullmesh 85.26% / 85.95%<br>ar_ring 87.36% / 88.20%<br>ar_nhr 96.53% / 96.61%<br>ar_nhr_oneshot 97.98% / 97.99%<br>ar_rhd 97.58% / 97.60% | 10/10; 10/10 | match |

严格 pairwise 汇总为：

| 时间步长 / payload | 匹配 pair | 可比较 pair | 一致率 |
|---|---:|---:|---:|
| 1ns / 64KB | 9 | 10 | 90.00% |
| 1ns / 256KB | 10 | 10 | 100.00% |
| 1ns / 4MB | 9 | 10 | 90.00% |
| 1ns / 16MB | 10 | 10 | 100.00% |
| 1ns / 合计 | 38 | 40 | 95.00% |
| 10ns / 64KB | 9 | 10 | 90.00% |
| 10ns / 256KB | 10 | 10 | 100.00% |
| 10ns / 4MB | 9 | 10 | 90.00% |
| 10ns / 16MB | 10 | 10 | 100.00% |
| 10ns / 合计 | 38 | 40 | 95.00% |

四个 payload 中只有两个局部算法对发生翻转，且 1ns、10ns 的翻转位置相同，分布如下：

| 算法对或算法组 | mismatch 数（1ns/10ns） | 该类可比较 pair | 说明 |
|---|---:|---:|---|
| ar_nhr / ar_rhd | 1 / 1 | 4 | 64KB 翻转 |
| ar_ring / ar_rhd | 1 / 1 | 4 | 4MB 翻转 |

新版 TEN 在两个时间步长和四个 payload 上都正确预测 `ar_fullmesh` 为第一名、`ar_nhr` 为第二名；256KB 和 16MB 还正确预测了五种算法的完整顺序。因而当前误差已经从 FullMesh 的系统性翻转收敛为两个中间算法之间的局部翻转。

### 8.5 工程墙钟时间

本节沿用第六章的计时口径：UB 使用 `ub_run_wallclock_seconds`，不把 case 准备和 trace 解析时间计入仿真行。A7 的 TEN runner 每次只计算一个 case 的一种算法，因此每个时间步长的 TEN 与 UB 都是 20 条逐 case 记录。这里比较的是工具进程成本，不是网络完成时间，也不参与算法排序。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 最小 | 最大 |
|---|---|---:|---:|---:|---:|---:|
| TEN 1ns summary | 20 个单算法 case | 20 | 66.984 s | 3.349 s | 0.012 s | 38.086 s |
| TEN 10ns summary | 20 个单算法 case | 20 | 71.793 s | 3.590 s | 0.016 s | 40.252 s |
| UB 单线程仿真 | 20 个已完成 case | 20 | 498.553 s | 24.928 s | 1.168 s | 151.465 s |

按总时间计算，UB/TEN 为：1ns `7.44x`、10ns `6.94x`，即当前 TEN summary 工具耗时分别约为 UB run-only 的 13.4% 和 14.4%。这些比值不能解释为算法通信加速，因为 TEN 使用抽象 phase-DAG、summary 输出和不同的进程轮询方式；它只反映本次机器上的工具执行成本。TEN runner 的轮询间隔为 `0.05s`，单 case 的退出检测最多引入约 0.05s，不能解释排序变化。

本轮汇总只报告时间步长级总量和平均值，不再把缺少统一原始分位数口径的算法级 wallclock 拆分写入主表。

### 8.6 剩余排序翻转与模型边界

#### 8.6.1 TEN HASH-aware 路径与 UB 路径契约已经对齐

新版 TEN 已将 A7 的路径契约显式建模为 `ub_hash_per_flow`：使用 ns-3 兼容的 Hash64、源/宿地址、priority 和本地交换机 salt，在每个交换机 hop 的最短候选端口中做确定性选择，并对完整物理路径缓存结果。

当前 FullMesh 64KB summary 记录 `routing_algorithm=HASH`、`hash_path_builds=40,453`、`hash_hop_decisions=121,630`、`endpoint_candidate_sets_built=20,592` 和 `endpoint_candidate_pairs_considered=1,153,152`，并使用 `UseShortestPaths=true`、`UsePacketSpray=false`。当前结果中 FullMesh 与其他四种算法的 16 个 pair 全部匹配；剩余差异只出现在 64KB 的 NHR/RHD 局部次序，说明路径语义已经消除了原先的 FullMesh 系统性偏差，但尚不能宣称所有算法 pair 完全一致。

#### 8.6.2 剩余局部翻转与模型边界

当前 TEN 已包含 action 到 MTU fragment 的映射、MTU 级流水化、序列化与 propagation/forwardDelay 分离、聚合出口队列以及 ready-aware/work-conserving 调度；它仍未完整复现 UB 的 packet/transport/transaction ACK 和 credit 完成边界。因此，下面的局部翻转只能作为模型边界下的候选解释，不能直接写成某个端口或队列的已验证根因。

剩余两个 mismatch 都是局部算法对翻转，而不是 FullMesh 的系统性偏移：

- 64KB：TEN 为 `ar_nhr < ar_rhd`，UB 为 `ar_rhd < ar_nhr`；
- 4MB：TEN 为 `ar_ring < ar_rhd`，UB 为 `ar_rhd < ar_ring`。

这些翻转可以由 packet/transport pipeline、ACK/credit 完成边界或单次调度细节提出候选解释，但不能仅凭当前 TaskTrace 认定唯一根因。UB 的 `taskCompletesTime(us)` 包含 segment、packet、transport 和 transaction 完成边界，因此不同算法从流水、队列和反向控制流中获得的收益可能不同。

其中 4MB Ring/RHD 的 UB 完成时间较接近，单次 `RngRun=10` 结果可能不足以证明稳定赢家；64KB NHR/RHD 也应结合 packet/queue evidence 或多 seed 仿真确认其机制。

#### 8.6.3 次要因素与证据边界

144 不是 2 的幂，RHD 的 FoldIn/FoldOut、NHR 的非 2 次幂映射和不同算法的 phase 宽度会增加排序难度，但 TEN 与 UB 使用同一套 traffic schedule，不能把输入不一致作为解释。当前已排除 timeout、缺失完成时间、TEN tie、wallclock 混用和 traffic 生成器不一致。

由于本实验只使用一个 `RngRun=10`，并且没有为严格 pairwise 设置容差，接近算法对的单次顺序仍应标记为待确认。当前证据足以支持“新版 HASH-aware 路径模型显著改善排序”，但不足以把两个局部翻转归因到某个具体端口、队列或 ACK 流量。后续需要多 seed、PacketTrace/PortTrace 或 debug 诊断数据来补齐证据。

### 8.7 A7 实验结论与模型改进方向

本实验表明，新版 HASH-aware TEN 已能在 A7 两 Pod、144-rank、四个 payload 上提供较可靠的相对排序：1ns 和 10ns 的严格 pairwise agreement 均为 `38/40 = 95.00%`，两个时间步长的 Top-1 均为 `4/4 = 100%`，完整五算法排序均为 `2/4 = 50.00%`。剩余误差只涉及两个中间算法对，属于局部顺序翻转。

因此，A7 当前可以把 TEN 用作固定配置下的低成本 Top-1/Top-2 粗粒度筛选器，但不能把它当作五算法完整全序的保证，也不能把 `total_time_ns` 当作 UB 的绝对完成时间或严格硬件理论下界。它是“HASH-aware per-flow 路径、MTU fragment 流水化、聚合出口队列、ready-aware/work-conserving 调度，以及不完整 packet/ACK completion”假设下的确定性 coarse prediction。

后续改进应按以下顺序推进：

1. 对两个剩余翻转执行多 `RngRun` UB，报告稳定赢家、波动范围或 `inconclusive`；
2. 用 debug route evidence、PacketTrace 或 PortTrace 检查候选路径负载和 packet/queue 行为；
3. 进一步核对 packet/segment pipeline 与 transport/transaction ACK 的完成边界；
4. 在不改变模型语义的前提下继续优化 dense FullMesh 的路径解析、MTU 调度和 summary/debug 输出。

路径语义对齐已经完成，本轮 20-case 重跑结果应作为新版 A7 主结果保存。后续任何模型改动都必须重新跑完整矩阵，并同时报告排序指标、模型完成时间和工具 wallclock；不得根据现有 UB 排名反向调参以制造匹配。

## 九、汇报结论与后续工作

本阶段可以对外汇报为：

1. TEN 已形成从算法 phase/action、固定路由、链路争用到 phase-DAG 总时间的完整理论计算链路。
2. 在确定性单路径矩阵中，32-rank 的 1ns/10ns 严格 pairwise agreement 均为 `184/193 = 95.34%`，256-rank 的 1ns/10ns 均为 `168/177 = 94.92%`；这些结果支持 TEN 在相同路由契约下进行仿真前排序筛选。
3. 两 Pod A7 的 20 个 case 全部完成，新版 HASH-aware TEN 在 1ns/10ns 下与 UB 的严格 pairwise agreement 均为 `38/40 = 95.00%`；两个时间步长的 Top-1 均为 `4/4`，完整排序均为 `2/4`。
4. 三组实验当前均未出现 TEN 排序分数高于 UB 实测 makespan 的 case。TEN/UB 工具 wallclock 总时间比为：32-rank 1ns/10ns 分别 `25.37x`/`35.67x`，256-rank 分别 `2.43x`/`8.43x`，A7 分别 `7.44x`/`6.94x`；这些比值是工具执行成本比较，不能解释为通信算法加速比。
5. 当前剩余 mismatch 主要包括两规模 FullMesh 上 NHR/RHD 的模型 tie 与 UB 严格次序差异，以及少量拓扑和 payload 相关的局部翻转。TEN 的 `total_time_ns` 应解释为包含 MTU fragment 流水化、固定 HASH 路径和出口级聚合队列抽象的确定性排序分数，不能直接当作 UB 的绝对完成时间或严格硬件下界。
6. 后续应以 packet/queue/ACK 证据确认局部翻转，并在保持模型语义不变的前提下优化 dense FullMesh 的执行成本；不要根据现有 UB 排名反向拟合 TEN 参数。
