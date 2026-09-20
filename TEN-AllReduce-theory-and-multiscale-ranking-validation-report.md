# TEN 计算 AllReduce 算法理论界与多规模排序验证汇报

## 一、汇报摘要

本报告验证 TEN 是否能够在固定路由、固定 MTU、固定调度策略和固定模型假设下，作为 AllReduce 算法的拓扑感知相对排序器。TEN 的 `total_time_ns` 是用于排序的确定性分数，不是 UB 仿真绝对完成时间的校准值，也不是所有路由和调度方案下的形式化全局下界。

三个实验的核心结果如下。所有实验表格仅展示 1ns，统计更新于 2026-09-11。

| 实验 | 规模与完成情况 | 严格 pairwise agreement（1ns） | Top-1（完整 block） | 完整排序 |
| --- | --- | --- | --- | --- |
| 32-rank | 100 个 TEN 结果；98 个 UB 完成 | 187/193 = 96.89% | 19/19 = 100.00% | 14/19 = 73.68% |
| 256-rank | 93 个 TEN 结果；93 个 UB 完成 | 171/177 = 96.61% | 17/17 = 100.00% | 11/17 = 64.71% |
| A7 / 144-rank | 20 个 TEN 结果；20 个 UB 完成 | 40/40 = 100.00% | 4/4 = 100.00% | 4/4 = 100.00% |

本次数据来源：

- 32-rank：`scratch/20260807-ten-32rank-ranking-validation/ten-current-1ns-validation-20260910-1ns`。
- 256-rank：`scratch/20260811-ten-256rank-ranking-validation/ten-current-1ns-validation-20260909/1ns`。
- A7 / 144-rank：`scratch/a7_l1_in_rack/ten-current-1ns-validation-20260909/1ns`。

32-rank UB 排序使用新 TEN 目录保留的 `ten_v3_ub_comparison.csv`；256-rank 与 A7 从已完成 case 的 `output/task_statistics.csv` 取最大完成时间，并以各自 UB `status.json` 判断完成状态。32-rank UB wallclock 使用 `scratch/20260910-32rank-multipath-audit/` 的执行记录，详见5.5；其余两组使用各自 UB `status.json` 中的 wallclock 记录。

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
5. 选出的物理路径会被缓存并贯穿该 flow/action 的全部 MTU fragment，每个 flow 固定单路径，不做逐包分流或拥塞自适应换路。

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
8. 所有 fragment 到达最终目的端后，累计完成量并加入理想 transaction ACK 返回延迟，再确定 action 完成层和 contributor 状态；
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

本轮三个结果集均使用 model v3 的 `data_plus_ideal_transaction_ack` 完成模型，ACK 大小为26 B。非本地 action 的完成层按最后数据到达时间加反向路径理想 ACK 延迟后向上取整；phase 依赖等待该完成层。ACK 延迟包含序列化、传播及中间节点转发，不进入数据链路队列。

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
4. TEN 在 1ns 时间步长下的排序一致率与工程运行成本；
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
| TEN 时间步长 | 1ns |
| TEN 链路容量 | capacity_slots=1 |
| TEN 传输模型 | MTU fragment 流水化；聚合出口队列；稀疏离散时间层扫描 |
| TEN 缓冲 | 中间节点无限缓冲 |
| TEN 路由 | 固定 rank mapping；按 UB-compatible per-flow HASH 从等价最短候选中确定性选择一条物理路径；每个 flow 固定单路径，不做逐包分流或拥塞自适应换路 |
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

### 5.3 执行和结果范围

本次采用 `scratch/20260807-ten-32rank-ranking-validation/ten-current-1ns-validation-20260910-1ns` 中的 100 个 case 级结果，均完成且 `time_step_ns=1`。

UB 可比较 case 为 98 个；完整 block 为 19/20。不完整 block 只比较已有完成时间的算法对，缺失结果不以 timeout 时长代替。

### 5.4 实验结果矩阵

TEN 数值为排序分数，按 ns/1000 展示；UB 为任务完成时间（us）。排序和 tie 判定使用原始精度，表内保留六位小数。完整 block 的 10/10 为 match，否则为 mismatch；不完整 block 不作完整排序结论。

| block | TEN 1ns 排序（分数换算为 us） | UB 实测排序（us） | matched pairs（1ns） | 状态 |
| --- | --- | --- | --- | --- |
| fullmesh32 / 64KB | ar_fullmesh (0.124000) &lt; ar_nhr (2.750000) = ar_rhd (2.750000) &lt; ar_ring (3.844000) &lt; ar_nhr_oneshot (13.320000) | ar_fullmesh (0.131920) &lt; ar_nhr (2.818880) &lt; ar_rhd (2.838720) &lt; ar_ring (4.126720) &lt; ar_nhr_oneshot (13.585000) | 9/10 | mismatch |
| fullmesh32 / 256KB | ar_fullmesh (0.370000) &lt; ar_nhr (10.368000) = ar_rhd (10.368000) &lt; ar_ring (11.470000) &lt; ar_nhr_oneshot (52.640000) | ar_fullmesh (0.380800) &lt; ar_nhr (10.583440) &lt; ar_rhd (10.710720) &lt; ar_ring (11.842800) &lt; ar_nhr_oneshot (53.692600) | 9/10 | mismatch |
| fullmesh32 / 1MB | ar_fullmesh (1.352000) &lt; ar_nhr (40.842000) = ar_rhd (40.842000) &lt; ar_ring (41.912000) &lt; ar_nhr_oneshot (209.930000) | ar_fullmesh (1.397440) &lt; ar_nhr (41.677680) &lt; ar_rhd (42.251440) &lt; ar_ring (42.897360) &lt; ar_nhr_oneshot (214.123000) | 9/10 | mismatch |
| fullmesh32 / 4MB | ar_fullmesh (5.284000) &lt; ar_nhr (162.740000) = ar_rhd (162.740000) &lt; ar_ring (163.804000) &lt; ar_nhr_oneshot (839.070000) | ar_fullmesh (5.464800) &lt; ar_nhr (166.067840) &lt; ar_ring (167.191680) &lt; ar_rhd (168.557840) &lt; ar_nhr_oneshot (855.844600) | 8/10 | mismatch |
| ring32 / 64KB | ar_ring (3.844000) &lt; ar_nhr (7.754000) &lt; ar_fullmesh (11.253000) &lt; ar_nhr_oneshot (18.658000) &lt; ar_rhd (21.734000) | ar_ring (4.126720) &lt; ar_nhr (7.992320) &lt; ar_fullmesh (12.329000) &lt; ar_nhr_oneshot (19.053080) &lt; ar_rhd (23.710540) | 10/10 | match |
| ring32 / 256KB | ar_ring (11.470000) &lt; ar_nhr (25.752000) &lt; ar_fullmesh (43.482000) &lt; ar_nhr_oneshot (57.998000) &lt; ar_rhd (89.233000) | ar_ring (11.842800) &lt; ar_nhr (26.237800) &lt; ar_fullmesh (45.645900) &lt; ar_nhr_oneshot (59.158200) &lt; ar_rhd (91.784540) | 10/10 | match |
| ring32 / 1MB | ar_ring (41.912000) &lt; ar_nhr (99.460000) &lt; ar_fullmesh (173.403000) &lt; ar_nhr_oneshot (215.307000) &lt; ar_rhd (353.819000) | ar_ring (42.897360) &lt; ar_nhr (101.858320) &lt; ar_fullmesh (180.275320) &lt; ar_nhr_oneshot (219.588600) &lt; ar_rhd (365.129920) | 10/10 | match |
| ring32 / 4MB | ar_ring (163.804000) &lt; ar_nhr (397.061000) &lt; ar_fullmesh (689.808000) &lt; ar_nhr_oneshot (844.452000) &lt; ar_rhd (1495.794000) | ar_ring (167.191680) &lt; ar_nhr (404.940000) &lt; ar_nhr_oneshot (861.310200)<br>无有效结果：ar_fullmesh、ar_rhd | 3/3 | 不完整（仅部分可比较） |
| ndfm4x8 / 64KB | ar_fullmesh (1.087000) &lt; ar_rhd (2.750000) &lt; ar_nhr (4.544000) &lt; ar_ring (7.626000) &lt; ar_nhr_oneshot (13.320000) | ar_fullmesh (1.231640) &lt; ar_rhd (2.838720) &lt; ar_nhr (5.232340) &lt; ar_ring (8.078600) &lt; ar_nhr_oneshot (13.585000) | 10/10 | match |
| ndfm4x8 / 256KB | ar_fullmesh (3.998000) &lt; ar_rhd (10.368000) &lt; ar_nhr (17.080000) &lt; ar_ring (21.826000) &lt; ar_nhr_oneshot (52.640000) | ar_fullmesh (4.327740) &lt; ar_rhd (10.710720) &lt; ar_nhr (20.022520) &lt; ar_ring (22.279800) &lt; ar_nhr_oneshot (53.692600) | 10/10 | match |
| ndfm4x8 / 1MB | ar_fullmesh (15.793000) &lt; ar_rhd (40.842000) &lt; ar_ring (77.062000) &lt; ar_nhr (77.606000) &lt; ar_nhr_oneshot (209.930000) | ar_fullmesh (16.491480) &lt; ar_rhd (42.251440) &lt; ar_nhr (79.444480) &lt; ar_ring (80.385160) &lt; ar_nhr_oneshot (214.123000) | 9/10 | mismatch |
| ndfm4x8 / 4MB | ar_fullmesh (62.979000) &lt; ar_rhd (162.740000) &lt; ar_ring (304.280000) &lt; ar_nhr (309.606000) &lt; ar_nhr_oneshot (839.070000) | ar_fullmesh (65.183680) &lt; ar_rhd (168.557840) &lt; ar_ring (312.868760) &lt; ar_nhr (316.737220) &lt; ar_nhr_oneshot (855.844600) | 10/10 | match |
| clos8l4s / 64KB | ar_fullmesh (6.256000) &lt; ar_rhd (17.000000) &lt; ar_nhr (19.136000) &lt; ar_nhr_oneshot (24.380000) &lt; ar_ring (89.714000) | ar_fullmesh (6.486120) &lt; ar_rhd (17.192000) &lt; ar_nhr (19.333000) &lt; ar_nhr_oneshot (24.701280) &lt; ar_ring (90.449320) | 10/10 | match |
| clos8l4s / 256KB | ar_fullmesh (16.091000) &lt; ar_nhr (31.680000) &lt; ar_rhd (34.548000) &lt; ar_nhr_oneshot (63.712000) &lt; ar_ring (104.904000) | ar_fullmesh (16.844120) &lt; ar_nhr (32.206560) &lt; ar_rhd (35.185640) &lt; ar_nhr_oneshot (64.801440) &lt; ar_ring (105.785560) | 10/10 | match |
| clos8l4s / 1MB | ar_fullmesh (54.432000) &lt; ar_nhr (80.866000) &lt; ar_rhd (104.412000) &lt; ar_ring (135.408000) &lt; ar_nhr_oneshot (221.001000) | ar_fullmesh (56.541480) &lt; ar_nhr (82.798480) &lt; ar_rhd (107.292360) &lt; ar_ring (137.391800) &lt; ar_nhr_oneshot (225.231840) | 10/10 | match |
| clos8l4s / 4MB | ar_fullmesh (207.792000) &lt; ar_ring (257.424000) &lt; ar_nhr (277.604000) &lt; ar_rhd (383.856000) &lt; ar_nhr_oneshot (850.142000) | ar_fullmesh (215.386440) &lt; ar_ring (263.475280) &lt; ar_nhr (285.251380) &lt; ar_rhd (396.240580) &lt; ar_nhr_oneshot (866.953440) | 10/10 | match |
| dragonfly32 / 64KB | ar_fullmesh (6.635000) &lt; ar_rhd (23.732000) &lt; ar_nhr (23.908000) &lt; ar_nhr_oneshot (29.410000) &lt; ar_ring (118.296000) | ar_fullmesh (7.022560) &lt; ar_rhd (24.004440) &lt; ar_nhr (24.047160) &lt; ar_nhr_oneshot (29.749400) &lt; ar_ring (119.223520) | 10/10 | match |
| dragonfly32 / 256KB | ar_fullmesh (15.131000) &lt; ar_nhr (39.292000) &lt; ar_rhd (50.932000) &lt; ar_nhr_oneshot (68.752000) &lt; ar_ring (136.090000) | ar_fullmesh (15.734460) &lt; ar_nhr (39.834240) &lt; ar_rhd (51.437960) &lt; ar_nhr_oneshot (69.849560) &lt; ar_ring (137.175360) | 10/10 | match |
| dragonfly32 / 1MB | ar_fullmesh (45.635000) &lt; ar_nhr (103.934000) &lt; ar_rhd (160.054000) &lt; ar_ring (166.594000) &lt; ar_nhr_oneshot (226.032000) | ar_fullmesh (48.766800) &lt; ar_nhr (105.915540) &lt; ar_rhd (163.637380) &lt; ar_ring (168.692800) &lt; ar_nhr_oneshot (230.279960) | 10/10 | match |
| dragonfly32 / 4MB | ar_fullmesh (167.651000) &lt; ar_ring (288.610000) &lt; ar_nhr (363.465000) &lt; ar_rhd (596.528000) &lt; ar_nhr_oneshot (855.182000) | ar_fullmesh (178.468000) &lt; ar_ring (294.719920) &lt; ar_nhr (371.398480) &lt; ar_rhd (613.783760) &lt; ar_nhr_oneshot (872.001560) | 10/10 | match |

| 指标 | 1ns 结果 |
| --- | --- |
| 严格 pairwise agreement | 187/193 = 96.89% |
| Top-1（完整 block） | 19/19 = 100.00% |
| 完整排序一致 | 14/19 = 73.68% |

### 5.5 工程墙钟时间

本节统计 TEN wallclock 和 UB wallclock，单位统一为秒。TEN 数据来自 `ten_summary.json`，UB 数据来自对应实验的执行记录。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 最小 | 最大 |
| --- | --- | --- | --- | --- | --- | --- |
| TEN 1ns（全部） | 所选目录的全部有效 case | 100 | 25.512329 s | 0.255123 s | 0.001392 s | 5.471909 s |
| TEN 1ns（配对） | 仅与 UB 完成 case 配对 | 98 | 19.821149 s | 0.202257 s | 0.001392 s | 2.727434 s |
| UB wallclock | 98 个完成 case | 98 | 187.390000 s | 1.912143 s | 0.823000 s | 6.249000 s |

按相同 98 个 case ID 配对，UB/TEN = `9.45x`（`187.390000 / 19.821149`）。全部 TEN 与配对 TEN 的统计范围分别列出，不能混用分母；本比值使用下述 multipath audit 的 UB 运行配置，仅作为工具成本参考。

32-rank UB wallclock 来自 `scratch/20260910-32rank-multipath-audit/execution-records/*.json`，仅统计 completed 记录。98 个 case 均完成；`ring32__ar_fullmesh__4MB` 和 `ring32__ar_rhd__4MB` 在此轮被跳过，不计入统计。最小值对应 `ring32__ar_nhr_oneshot__256KB`，最大值对应 `dragonfly32__ar_fullmesh__4MB`。

该轮 UB 使用 `EnableMultiPath=true`，仅启用 TaskTrace；原排序参考来自历史控制组。本次更新 UB wallclock 来源，第5.4节的 UB 排序和第八章的数值比例仍使用原保留记录。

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
| TEN 时间步长 | 1ns |
| TEN 参数 | MTU fragment 流水化、capacity_slots=1、聚合出口队列、ready-aware/work-conserving 调度、中间缓冲无限、phase-DAG critical path；每个 flow 由 UB-compatible HASH 从等价最短候选中确定性选择一条物理路径 |
| UB 运行 profile | 单线程 `mtp_threads=1`，`dependency_visibility_delay=0ns`，串行执行，`--no-build` |
| 主指标 | 同一 block 内的 pairwise ordering agreement |
| 仿真排序指标 | `task_statistics.csv` 中 `max(taskCompletesTime(us))` |

所有 case 统一使用 400Gbps 链路、10ns propagation delay、host forward/allocation 为 0ns、交换机/路由器 forwardDelay 为 200ns、edge_count=1、phase_delay=0ns、priority=7、URMA_WRITE、on-demand transport、CBFC、SP、HASH、UseShortestPaths=true、UsePacketSpray=false、EnableRetrans=false。TEN 包含理想 transaction ACK 尾延迟，但不模拟 ACK 排队、transport ACK、CNP、PFC、CBFC、重传和拥塞控制；本节采用上表中固定的 UB 运行 profile。

拓扑输入校验结果如下：

| topology | 节点数 | 链路数 | host degree | 交换机/路由器 | 结构摘要 |
|---|---:|---:|---:|---:|---|
| fullmesh256 | 256 | 32,640 | 255 | 0 | host 全互连 |
| ring256 | 256 | 256 | 2 | 0 | 256 节点环 |
| ndfm16x16 | 256 | 3,840 | 30 | 0 | 16×16 ND-FullMesh |
| clos32l8s | 296 | 512 | 1 | 32 leaf + 8 spine | 256 host、256 host-leaf、256 leaf-spine |
| dragonfly256-custom | 320 | 480 | 1 | 64 routers | 16 groups × 4 routers；256 host-router、96 local、128 global |

`dragonfly256-custom` 是 custom Dragonfly-like realization，`canonical_dragonfly=false`，不能将其表述为严格 canonical Dragonfly-256。路由表保留等价最短候选，TEN 与 UB 均按 `ub_hash_per_flow` 在每个交换节点选择一条物理路径；每个 flow 固定单路径，不做逐包分流或拥塞自适应换路。

256-rank 路由输入校验显示：fullmesh256、ring256、ndfm16x16 的每个逐跳规则只有一个等价最短候选；clos32l8s 有 7,936 个多候选规则，最大候选数为 8；dragonfly256-custom 有 7,312 个多候选规则，最大候选数为 6。两种有交换结构的拓扑因此包含固定 HASH 候选分布，但每个已解析 flow 仍只有一条实际物理路径。

### 6.3 执行和结果范围

本次采用 `scratch/20260811-ten-256rank-ranking-validation/ten-current-1ns-validation-20260909/1ns` 中的 93 个 case 级结果，均完成且 `time_step_ns=1`。

UB 可比较 case 为 93 个；完整 block 为 17/20。不完整 block 只比较已有完成时间的算法对，缺失结果不以 timeout 时长代替。

本轮 TEN 目录只保留 93 个已与 UB 配对的结果；7 个 UB timeout 对应的 TEN 结果在本目录中缺失，不沿用旧目录分数补齐。

### 6.4 实验结果矩阵

TEN 数值为排序分数，按 ns/1000 展示；UB 为任务完成时间（us）。排序和 tie 判定使用原始精度，表内保留六位小数。完整 block 的 10/10 为 match，否则为 mismatch；不完整 block 不作完整排序结论。

| block | TEN 1ns 排序（分数换算为 us） | UB 实测排序（us） | matched pairs（1ns） | 状态 |
| --- | --- | --- | --- | --- |
| fullmesh256 / 64KB | ar_fullmesh (0.052000) &lt; ar_nhr (2.946000) = ar_rhd (2.946000) &lt; ar_ring (13.260000) &lt; ar_nhr_oneshot (21.312000) | ar_fullmesh (0.060240) &lt; ar_nhr (3.036840) &lt; ar_rhd (3.056680) &lt; ar_ring (15.676160) &lt; ar_nhr_oneshot (21.736000) | 9/10 | mismatch |
| fullmesh256 / 256KB | ar_fullmesh (0.082000) &lt; ar_nhr (10.780000) = ar_rhd (10.780000) &lt; ar_ring (20.910000) &lt; ar_nhr_oneshot (84.224000) | ar_fullmesh (0.090960) &lt; ar_nhr (11.016440) &lt; ar_rhd (11.143720) &lt; ar_ring (23.509760) &lt; ar_nhr_oneshot (85.908160) | 9/10 | mismatch |
| fullmesh256 / 4MB | ar_fullmesh (0.698000) &lt; ar_nhr (167.454000) = ar_rhd (167.454000) &lt; ar_ring (177.990000) &lt; ar_nhr_oneshot (1342.512000) | ar_fullmesh (0.719680) &lt; ar_nhr (170.811880) &lt; ar_rhd (173.424200) &lt; ar_ring (182.586160) &lt; ar_nhr_oneshot (1369.351360) | 9/10 | mismatch |
| fullmesh256 / 16MB | ar_fullmesh (2.664000) &lt; ar_nhr (668.804000) = ar_rhd (668.804000) &lt; ar_ring (679.320000) &lt; ar_nhr_oneshot (5369.040000) | ar_fullmesh (2.752960) &lt; ar_nhr (682.210440) &lt; ar_rhd (693.037000) &lt; ar_ring (693.474960) &lt; ar_nhr_oneshot (5476.369600) | 9/10 | mismatch |
| ring256 / 64KB | ar_ring (13.260000) &lt; ar_nhr (21.234000) &lt; ar_nhr_oneshot (71.970000) &lt; ar_fullmesh (86.856000) &lt; ar_rhd (156.812000) | ar_ring (15.676160) &lt; ar_nhr (22.306880) &lt; ar_nhr_oneshot (73.644320) &lt; ar_rhd (163.232820) &lt; ar_fullmesh (172.798380) | 9/10 | mismatch |
| ring256 / 256KB | ar_ring (20.910000) &lt; ar_nhr (52.052000) &lt; ar_nhr_oneshot (134.926000) &lt; ar_fullmesh (338.766000) &lt; ar_rhd (630.724000) | ar_ring (23.509760) &lt; ar_nhr (53.720720) &lt; ar_nhr_oneshot (137.794160) &lt; ar_fullmesh (424.773740) &lt; ar_rhd (633.655860) | 10/10 | match |
| ring256 / 4MB | ar_ring (177.990000) &lt; ar_nhr (639.540000) &lt; ar_nhr_oneshot (1393.560000)<br>无有效结果：ar_fullmesh、ar_rhd | ar_ring (182.586160) &lt; ar_nhr (653.865680) &lt; ar_nhr_oneshot (1421.215040)<br>无有效结果：ar_fullmesh、ar_rhd | 3/3 | 不完整（仅部分可比较） |
| ring256 / 16MB | ar_ring (679.320000) &lt; ar_nhr_oneshot (5420.178000)<br>无有效结果：ar_fullmesh、ar_nhr、ar_rhd | ar_ring (693.474960) &lt; ar_nhr_oneshot (5528.233280)<br>无有效结果：ar_fullmesh、ar_nhr、ar_rhd | 1/1 | 不完整（仅部分可比较） |
| ndfm16x16 / 64KB | ar_fullmesh (0.331000) &lt; ar_rhd (2.946000) &lt; ar_nhr (5.508000) &lt; ar_nhr_oneshot (21.312000) &lt; ar_ring (27.030000) | ar_fullmesh (0.564360) &lt; ar_rhd (3.056680) &lt; ar_nhr (5.660760) &lt; ar_nhr_oneshot (21.736000) &lt; ar_ring (29.975920) | 10/10 | match |
| ndfm16x16 / 256KB | ar_fullmesh (1.150000) &lt; ar_rhd (10.780000) &lt; ar_nhr (20.698000) &lt; ar_ring (42.330000) &lt; ar_nhr_oneshot (84.224000) | ar_fullmesh (1.396280) &lt; ar_rhd (11.143720) &lt; ar_nhr (21.136600) &lt; ar_ring (45.643120) &lt; ar_nhr_oneshot (85.908160) | 10/10 | match |
| ndfm16x16 / 4MB | ar_fullmesh (16.776000) &lt; ar_rhd (167.454000) &lt; ar_nhr (324.826000) &lt; ar_ring (350.370000) &lt; ar_nhr_oneshot (1342.512000) | ar_fullmesh (18.448820) &lt; ar_rhd (173.424200) &lt; ar_nhr (332.039720) &lt; ar_ring (358.614280) &lt; ar_nhr_oneshot (1369.351360) | 10/10 | match |
| ndfm16x16 / 16MB | ar_fullmesh (68.222000) &lt; ar_rhd (668.804000) &lt; ar_nhr (1298.042000) &lt; ar_ring (1353.030000) &lt; ar_nhr_oneshot (5369.040000) | ar_fullmesh (73.116500) &lt; ar_rhd (693.037000) &lt; ar_nhr (1325.414100) &lt; ar_ring (1380.381480) &lt; ar_nhr_oneshot (5476.369600) | 10/10 | match |
| clos32l8s / 64KB | ar_fullmesh (5.640000) &lt; ar_nhr (27.967000) &lt; ar_rhd (29.642000) &lt; ar_nhr_oneshot (39.410000) &lt; ar_ring (666.060000) | ar_fullmesh (7.752820) &lt; ar_nhr (28.247160) &lt; ar_rhd (29.997520) &lt; ar_nhr_oneshot (39.926840) &lt; ar_ring (670.913960) | 10/10 | match |
| clos32l8s / 256KB | ar_fullmesh (14.799000) &lt; ar_nhr (43.810000) &lt; ar_rhd (65.734000) &lt; ar_nhr_oneshot (102.342000) &lt; ar_ring (696.660000) | ar_fullmesh (17.483200) &lt; ar_nhr (44.507680) &lt; ar_rhd (66.991840) &lt; ar_nhr_oneshot (104.086600) &lt; ar_ring (702.248480) | 10/10 | match |
| clos32l8s / 4MB | ar_fullmesh (194.690000) &lt; ar_nhr (343.844000) &lt; ar_rhd (778.722000) &lt; ar_ring (946.560000) &lt; ar_nhr_oneshot (1360.630000) | ar_fullmesh (205.355240) &lt; ar_nhr (353.071200) &lt; ar_rhd (803.185520) &lt; ar_ring (955.352760) &lt; ar_nhr_oneshot (1387.529800) | 10/10 | match |
| clos32l8s / 16MB | ar_fullmesh (768.790000) &lt; ar_nhr (1301.852000) &lt; ar_ring (1448.400000) &lt; ar_rhd (3059.180000) &lt; ar_nhr_oneshot (5387.158000) | ar_fullmesh (797.510240) &lt; ar_nhr (1338.932340) &lt; ar_ring (1475.868220) &lt; ar_rhd (3165.882440) &lt; ar_nhr_oneshot (5494.548040) | 10/10 | match |
| dragonfly256-custom / 64KB | ar_fullmesh (7.905000) &lt; ar_nhr (36.416000) &lt; ar_rhd (37.190000) &lt; ar_nhr_oneshot (40.418000) &lt; ar_ring (883.320000) | ar_fullmesh (12.658260) &lt; ar_nhr (36.977320) &lt; ar_rhd (37.669400) &lt; ar_nhr_oneshot (40.935720) &lt; ar_ring (889.855920) | 10/10 | match |
| dragonfly256-custom / 256KB | ar_fullmesh (22.590000) &lt; ar_nhr (69.109000) &lt; ar_rhd (97.162000) &lt; ar_nhr_oneshot (103.352000) &lt; ar_ring (922.080000) | ar_fullmesh (27.832120) &lt; ar_nhr (70.193560) &lt; ar_rhd (98.837640) &lt; ar_nhr_oneshot (105.097960) &lt; ar_ring (928.494560) | 10/10 | match |
| dragonfly256-custom / 4MB | ar_fullmesh (319.614000) &lt; ar_nhr (727.617000) &lt; ar_ring (1203.090000) &lt; ar_rhd (1288.698000) &lt; ar_nhr_oneshot (1361.640000) | ar_fullmesh (335.576000) &lt; ar_nhr (742.407320) &lt; ar_ring (1214.795360) &lt; ar_nhr_oneshot (1388.541160) &lt; ar_rhd (1388.847280) | 9/10 | mismatch |
| dragonfly256-custom / 16MB | ar_ring (2206.770000) &lt; ar_nhr (2840.044000) &lt; ar_nhr_oneshot (5388.168000)<br>无有效结果：ar_fullmesh、ar_rhd | ar_ring (2234.686160) &lt; ar_nhr (2962.225940) &lt; ar_nhr_oneshot (5495.559400)<br>无有效结果：ar_fullmesh、ar_rhd | 3/3 | 不完整（仅部分可比较） |

| 指标 | 1ns 结果 |
| --- | --- |
| 严格 pairwise agreement | 171/177 = 96.61% |
| Top-1（完整 block） | 17/17 = 100.00% |
| 完整排序一致 | 11/17 = 64.71% |

### 6.5 工程墙钟时间

本节统计 TEN wallclock 和 UB wallclock，单位统一为秒。TEN 数据来自 `ten_summary.json`，UB 数据来自对应实验的执行记录。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 最小 | 最大 |
| --- | --- | --- | --- | --- | --- | --- |
| TEN 1ns（全部） | 所选目录的全部有效 case | 93 | 773.347190 s | 8.315561 s | 0.009729 s | 101.803055 s |
| TEN 1ns（配对） | 仅与 UB 完成 case 配对 | 93 | 773.347190 s | 8.315561 s | 0.009729 s | 101.803055 s |
| UB wallclock | 93 个完成 case | 93 | 5219.331602 s | 56.121845 s | 0.924458 s | 611.029342 s |

按相同 93 个完成 case 配对，UB/TEN = `6.75x`。全部 TEN 与配对 TEN 的统计范围分别列出，不能混用分母。

本实验的 endpoint selection seed 和 endpoint injection seed 按结果目录中的实际运行参数记录，TEN wallclock 已计入上述汇总。

## 七、A7 两 Pod、144-Rank 排序验证实验

### 7.1 实验目的

本实验把同一组五种 AllReduce 算法放到 `a7_l1_in_rack(2).py` 对应的两 Pod A7 拓扑上，检验新版 HASH-aware TEN 是否能在具有大量等价平面和并行物理链路的拓扑上复现 UB 的相对算法排序。目标仍是比较 TEN 预测完成时间与 UB 模拟完成时间的相对顺序，不要求两者绝对数值相等；同时单独记录工具进程 wallclock，不能把它混入排序指标。

本实验只有一个拓扑和四个 payload，因此比较单位为一个 payload block。每个 block 包含 5 种算法和 `C(5,2)=10` 个无序算法对，四个 block 共 40 个 pair。这里的分母不是 200；第六章之所以有 200 个理论 pair，是因为该实验有 5 个拓扑 × 4 个 payload = 20 个 block。

### 7.2 实验设置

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
| TEN 参数 | 1ns、capacity_slots=1、MTU fragment 流水化、聚合出口队列、ready-aware/work-conserving 调度、`ub_hash_per_flow`、HASH、`UseShortestPaths=true`、`UsePacketSpray=false`、RTP、priority=7、中间缓冲无限、phase-DAG critical path |
| TEN 端点选择 | RHD / 16MB 的 endpoint selection seed=5，其余19个 case 为0；全部 injection seed=0 |
| UB 运行 profile | 单线程 `mtp_threads=1`、`dependency_visibility_delay=0ns`、`RngRun=10`、串行执行、单 case timeout 2h |
| 主指标 | 同一 payload block 内的 pairwise ordering agreement |
| UB 排序指标 | `task_statistics.csv` 中 `max(taskCompletesTime(us))` |
| TEN 输出 | 本轮采用每个 case 的 `ten_summary.json` |
| TEN wallclock | 来自 `ten_summary.json` 的 `runtime.wallclock_ms` |

拓扑输入严格保持 A7 脚本的两 Pod 推导结果：每个 Pod 有 72 个 NPU，每个 NPU 分别连接 28 个平面的 L1；每个 L1 的 144 个端口中，72 个连接本 Pod 的 NPU，另外 72 个连接本平面的 L2。因为两 Pod 配置自动得到 `L2_PER_PLANE=1`，所以每个 L1 与该平面的唯一 L2 之间存在 72 条并行物理链路。

| 链路类型 | 数量 | 带宽 | propagation delay |
|---|---:|---:|---:|
| NPU-L1 | 144 × 28 = 4,032 | 448Gbps | 10ns |
| L1-L2 | 56 × 72 = 4,032 | 448Gbps | 150ns |
| 合计 | 8,064 | 448Gbps | 按链路类型取值 |

`node.csv` 将 NPU 端口数设为 28、L1/L2 端口数设为 144，节点 `allocationDelay=1ns`、`forwardDelay=0ns`。`routing_table.csv` 有 16,128 行；相同源宿地址的多行和范围规则会在 UB 与 TEN 的路由编译阶段形成多个等价候选端口。新版 TEN 使用与 UB 兼容的 per-flow HASH 路径选择，HASH key 包含源/宿地址、priority 和本地交换机 salt；当前仍关闭 packet spray，并对每个 flow 选择一条确定性物理路径。

UB 侧固定使用 CBFC、SP、HASH、`UseShortestPaths=true`、`EnableMultiPath=false`、`UsePacketSpray=false` 和 `EnableRetrans=false`。最终只启用 TaskTrace 作为行为证据；PacketTrace、PortTrace、QueueTrace、flow-control trace 和 congestion-control trace 均关闭，`UB_PARSE_TRACE_ENABLE=true` 仅用于解析 TaskTrace。

### 7.3 执行和结果范围

本次采用 `scratch/a7_l1_in_rack/ten-current-1ns-validation-20260909/1ns` 中的 20 个 case 级结果，均完成且 `time_step_ns=1`。

UB 可比较 case 为 20 个；完整 block 为 4/4。不完整 block 只比较已有完成时间的算法对，缺失结果不以 timeout 时长代替。

### 7.4 实验结果矩阵

TEN 数值为排序分数，按 ns/1000 展示；UB 为任务完成时间（us）。排序和 tie 判定使用原始精度，表内保留六位小数。完整 block 的 10/10 为 match，否则为 mismatch；不完整 block 不作完整排序结论。

| block | TEN 1ns 排序（分数换算为 us） | UB 实测排序（us） | matched pairs（1ns） | 状态 |
| --- | --- | --- | --- | --- |
| 64KB | ar_fullmesh (1.572000) &lt; ar_rhd (13.360000) &lt; ar_nhr (14.870000) &lt; ar_nhr_oneshot (26.568000) &lt; ar_ring (194.766000) | ar_fullmesh (1.631362) &lt; ar_rhd (13.642707) &lt; ar_nhr (15.164196) &lt; ar_nhr_oneshot (27.079187) &lt; ar_ring (199.069957) | 10/10 | match |
| 256KB | ar_fullmesh (2.432000) &lt; ar_nhr (22.769000) &lt; ar_rhd (31.098000) &lt; ar_nhr_oneshot (82.736000) &lt; ar_ring (223.652000) | ar_fullmesh (2.460490) &lt; ar_nhr (23.224151) &lt; ar_rhd (31.747376) &lt; ar_nhr_oneshot (84.375971) &lt; ar_ring (227.835763) | 10/10 | match |
| 4MB | ar_fullmesh (16.080000) &lt; ar_nhr (166.170000) &lt; ar_rhd (348.392000) &lt; ar_ring (396.110000) &lt; ar_nhr_oneshot (1206.216000) | ar_fullmesh (19.286812) &lt; ar_nhr (168.838842) &lt; ar_rhd (389.692715) &lt; ar_ring (403.378222) &lt; ar_nhr_oneshot (1230.311651) | 10/10 | match |
| 16MB | ar_fullmesh (63.331000) &lt; ar_nhr (621.276000) &lt; ar_ring (842.842000) &lt; ar_rhd (1501.197000) &lt; ar_nhr_oneshot (4801.328000) | ar_fullmesh (73.522146) &lt; ar_nhr (638.291609) &lt; ar_ring (859.339302) &lt; ar_rhd (1535.562630) &lt; ar_nhr_oneshot (4897.305827) | 10/10 | match |

| 指标 | 1ns 结果 |
| --- | --- |
| 严格 pairwise agreement | 40/40 = 100.00% |
| Top-1（完整 block） | 4/4 = 100.00% |
| 完整排序一致 | 4/4 = 100.00% |

### 7.5 工程墙钟时间

本节统计 TEN wallclock 和 UB wallclock，单位统一为秒。TEN 数据来自 `ten_summary.json`，UB 数据来自对应实验的执行记录。

| 执行对象 | 计时范围 | 记录数 | 总墙钟时间 | 平均 | 最小 | 最大 |
| --- | --- | --- | --- | --- | --- | --- |
| TEN 1ns（全部） | 所选目录的全部有效 case | 20 | 72.423231 s | 3.621162 s | 0.012882 s | 42.186441 s |
| TEN 1ns（配对） | 仅与 UB 完成 case 配对 | 20 | 72.423231 s | 3.621162 s | 0.012882 s | 42.186441 s |
| UB wallclock | 20 个完成 case | 20 | 498.553233 s | 24.927662 s | 1.167539 s | 151.464582 s |

按相同 20 个完成 case 配对，UB/TEN = `6.88x`。全部 TEN 与配对 TEN 的统计范围分别列出，不能混用分母。本汇总包含替换后的 RHD / 16MB seed=5 记录，其 TEN wallclock 为 0.738537 s；不包含 seed sweep 的其他运行。

### 7.6 A7 当前结论

四个 payload 均为 10/10，Top-1 和完整排序均为 4/4。本次指定结果中已没有原报告的两个局部翻转，因此删除旧翻转结论；这不代表其他参数或随机种子下也必然完全匹配。

## 八、TEN/UB 数值比例参考（1ns）

本章保留原报告的逐算法数值比例视图，并按所选 1ns 结果更新。比例定义为 `(TEN total_time_ns / 1000) / UB taskCompletesTime(us) × 100%`。它仅是历史诊断用的数值比例，不是排序准确率、校准时间预测精度或理论下界证明；排序评价采用第五至第七章的 pairwise 指标。缺失 UB 完成时间记为 `—`。

### 8.1 32-rank

| block | ar_fullmesh | ar_ring | ar_nhr | ar_nhr_oneshot | ar_rhd | 低于90%的算法 |
| --- | --- | --- | --- | --- | --- | --- |
| fullmesh32 / 64KB | 94.00% | 93.15% | 97.56% | 98.05% | 96.87% | — |
| fullmesh32 / 256KB | 97.16% | 96.85% | 97.96% | 98.04% | 96.80% | — |
| fullmesh32 / 1MB | 96.75% | 97.70% | 97.99% | 98.04% | 96.66% | — |
| fullmesh32 / 4MB | 96.69% | 97.97% | 98.00% | 98.04% | 96.55% | — |
| ring32 / 64KB | 91.27% | 93.15% | 97.02% | 97.93% | 91.66% | — |
| ring32 / 256KB | 95.26% | 96.85% | 98.15% | 98.04% | 97.22% | — |
| ring32 / 1MB | 96.19% | 97.70% | 97.65% | 98.05% | 96.90% | — |
| ring32 / 4MB | — | 97.97% | 98.05% | 98.04% | — | — |
| ndfm4x8 / 64KB | 88.26% | 94.40% | 86.84% | 98.05% | 96.87% | ar_fullmesh、ar_nhr |
| ndfm4x8 / 256KB | 92.38% | 97.96% | 85.30% | 98.04% | 96.80% | ar_nhr |
| ndfm4x8 / 1MB | 95.76% | 95.87% | 97.69% | 98.04% | 96.66% | — |
| ndfm4x8 / 4MB | 96.62% | 97.25% | 97.75% | 98.04% | 96.55% | — |
| clos8l4s / 64KB | 96.45% | 99.19% | 98.98% | 98.70% | 98.88% | — |
| clos8l4s / 256KB | 95.53% | 99.17% | 98.37% | 98.32% | 98.19% | — |
| clos8l4s / 1MB | 96.27% | 98.56% | 97.67% | 98.12% | 97.32% | — |
| clos8l4s / 4MB | 96.47% | 97.70% | 97.32% | 98.06% | 96.87% | — |
| dragonfly32 / 64KB | 94.48% | 99.22% | 99.42% | 98.86% | 98.87% | — |
| dragonfly32 / 256KB | 96.16% | 99.21% | 98.64% | 98.43% | 99.02% | — |
| dragonfly32 / 1MB | 93.58% | 98.76% | 98.13% | 98.16% | 97.81% | — |
| dragonfly32 / 4MB | 93.94% | 97.93% | 97.86% | 98.07% | 97.19% | — |

98 个可比较 case 中，数值比例低于90%的有 3 个，高于100%的有 0 个。

### 8.2 256-rank

| block | ar_fullmesh | ar_ring | ar_nhr | ar_nhr_oneshot | ar_rhd | 低于90%的算法 |
| --- | --- | --- | --- | --- | --- | --- |
| fullmesh256 / 64KB | 86.32% | 84.59% | 97.01% | 98.05% | 96.38% | ar_fullmesh、ar_ring |
| fullmesh256 / 256KB | 90.15% | 88.94% | 97.85% | 98.04% | 96.74% | ar_ring |
| fullmesh256 / 4MB | 96.99% | 97.48% | 98.03% | 98.04% | 96.56% | — |
| fullmesh256 / 16MB | 96.77% | 97.96% | 98.03% | 98.04% | 96.50% | — |
| ring256 / 64KB | 50.26% | 84.59% | 95.19% | 97.73% | 96.07% | ar_fullmesh、ar_ring |
| ring256 / 256KB | 79.75% | 88.94% | 96.89% | 97.92% | 99.54% | ar_fullmesh、ar_ring |
| ring256 / 4MB | — | 97.48% | 97.81% | 98.05% | — | — |
| ring256 / 16MB | — | 97.96% | — | 98.05% | — | — |
| ndfm16x16 / 64KB | 58.65% | 90.17% | 97.30% | 98.05% | 96.38% | ar_fullmesh |
| ndfm16x16 / 256KB | 82.36% | 92.74% | 97.92% | 98.04% | 96.74% | ar_fullmesh |
| ndfm16x16 / 4MB | 90.93% | 97.70% | 97.83% | 98.04% | 96.56% | — |
| ndfm16x16 / 16MB | 93.31% | 98.02% | 97.93% | 98.04% | 96.50% | — |
| clos32l8s / 64KB | 72.75% | 99.28% | 99.01% | 98.71% | 98.81% | ar_fullmesh |
| clos32l8s / 256KB | 84.65% | 99.20% | 98.43% | 98.32% | 98.12% | ar_fullmesh |
| clos32l8s / 4MB | 94.81% | 99.08% | 97.39% | 98.06% | 96.95% | — |
| clos32l8s / 16MB | 96.40% | 98.14% | 97.23% | 98.05% | 96.63% | — |
| dragonfly256-custom / 64KB | 62.45% | 99.27% | 98.48% | 98.74% | 98.73% | ar_fullmesh |
| dragonfly256-custom / 256KB | 81.17% | 99.31% | 98.45% | 98.34% | 98.30% | ar_fullmesh |
| dragonfly256-custom / 4MB | 95.24% | 99.04% | 98.01% | 98.06% | 92.79% | — |
| dragonfly256-custom / 16MB | — | 98.75% | 95.88% | 98.05% | — | — |

93 个可比较 case 中，数值比例低于90%的有 13 个，高于100%的有 0 个；256-rank 的 pairwise agreement 为171/177。

### 8.3 A7 / 144-rank

| block | ar_fullmesh | ar_ring | ar_nhr | ar_nhr_oneshot | ar_rhd | 低于90%的算法 |
| --- | --- | --- | --- | --- | --- | --- |
| 64KB | 96.36% | 97.84% | 98.06% | 98.11% | 97.93% | — |
| 256KB | 98.84% | 98.16% | 98.04% | 98.06% | 97.95% | — |
| 4MB | 83.37% | 98.20% | 98.42% | 98.04% | 89.40% | ar_fullmesh、ar_rhd |
| 16MB | 86.14% | 98.08% | 97.33% | 98.04% | 97.76% | ar_fullmesh |

20 个可比较 case 中，数值比例低于90%的有 3 个，高于100%的有 0 个。

#### 8.3.1 低比例 case 与分析口径

低于90%的是三个 case，涉及 FullMesh 和 RHD 两种算法，而不是三个不同算法。这里比较的是 TEN/UB 完成时间数值比例，不是排序准确率；本组算法排序仍为40/40一致。

| case | TEN（us） | UB（us） | UB − TEN（us） | TEN/UB |
| --- | --- | --- | --- | --- |
| FullMesh / 4MB | 16.080000 | 19.286812 | 3.206812 | 83.37% |
| FullMesh / 16MB | 63.331000 | 73.522146 | 10.191146 | 86.14% |
| RHD / 4MB | 348.392000 | 389.692715 | 41.300715 | 89.40% |

本次分析读取现有 UB `output/task_statistics.csv`，并用当前 TEN 代码在内存中复算以上三个 case，提取阶段起止时间；复算总时间与现有 `ten_summary.json` 一致。三个 case 均使用1ns、endpoint selection seed=0、injection seed=0。UB 阶段耗时取该阶段最大任务完成时间减最小任务开始时间；TEN 阶段耗时取 `finish_layer − start_layer` 再按1ns换算。诊断未覆盖原始结果文件。

#### 8.3.2 已确认的路径选择与调度差异

同样使用 HASH，不代表 TEN 与 UB 走相同的物理路径。TEN 的 `RoutePolicy.build_route_key()` 使用 case ID、action/flow ID、源宿节点、priority 和 endpoint selection seed 的稳定 hash 选择端点；UB 的 `TpConnectionManager::ReconstructTPs()` 在单路径模式下使用随机数选择候选 TP。因此，即使交换机 HASH 算法兼容，也不能保证两者选中相同的源宿端口和最终路径。A7 有28个平面及大量并行链路，不同选择会改变流之间的链路共享关系与最慢任务耗时。TEN 选择键还包含 case ID，故不同 payload 的 case 不一定保持相同的路径分配。

代码依据：`ten_theory_bound_ranker.py` 中的 `build_route_key()`，以及 `src/unified-bus/model/ub-tp-connection-manager.cc` 中的 `ReconstructTPs()`。这是已确认的实现差异，但现有结果未记录逐流 UB 物理路径，不能据此指定某条链路为已证实的瓶颈。

调度模型也不相同：TEN 按 action/flow 组织物理出口队列并轮转，中间缓冲无限；UB 按入口队列/VOQ 调度，同时检查队列限制、出口队列空间与流控限制。相同出口上的流在两个模型中不一定获得相同的服务顺序与带宽份额。代码依据：TEN 的 `ready_pattern()`、`_service_link()`，以及 `src/unified-bus/model/ub-switch-allocator.cc` 中的 `UbSwitchAllocator::FindNextEligibleIngressQueue()`、`UbRoundRobinAllocator::AllocateNextPacket()`。

#### 8.3.3 FullMesh：大量并发流放大差异，主要差距集中在 AllGather

144-rank FullMesh 每阶段有 `144 × 143 = 20,592` 个传输任务。每个 rank 面向143个对端，而物理端口只有28个，因此结果对端口分配、共享链路和队列调度较敏感。阶段复核如下：

| case / 阶段 | TEN（us） | UB（us） | UB − TEN（us） |
| --- | --- | --- | --- |
| FullMesh / 4MB / ReduceScatter | 8.040000 | 9.139388 | 1.099388 |
| FullMesh / 4MB / AllGather | 8.040000 | 10.147424 | 2.107424 |
| FullMesh / 16MB / ReduceScatter | 31.658000 | 34.567920 | 2.909920 |
| FullMesh / 16MB / AllGather | 31.673000 | 38.954226 | 7.281226 |

TEN 两阶段几乎等长，UB 的 AllGather 明显更慢；两个 case 的大部分差距均出现在 AllGather。这不支持仅用统一的报头比例或固定启动延迟解释全部差距。结合上述代码差异，实际路径分配与调度造成的尾部完成时间差异，是优先验证的解释。CBFC 等待也可能参与，但没有队列与 credit trace 时，不能断言其为主因。

#### 8.3.4 RHD / 4MB：主要差距集中在首个核心通信阶段

144不是2的幂，RHD 包含 FoldIn、128个活跃 rank 的核心通信与 FoldOut，共16个阶段。关键阶段对比如下，阶段从0编号：

| 阶段 | TEN（us） | UB（us） | UB − TEN（us） |
| --- | --- | --- | --- |
| 0：FoldIn | 75.014000 | 76.516766 | 1.502766 |
| 1：首个核心通信阶段 | 38.313000 | 77.865060 | 39.552060 |
| 11 | 10.226000 | 5.651072 | -4.574928 |
| 15：FoldOut | 75.014000 | 76.516766 | 1.502766 |

第1阶段的差距为39.552060 us，相当于总净差距41.300715 us的约95.77%。这是阶段差额的算术比较，不是某一种机制的因果贡献率；第11阶段存在反向差额，说明阶段间差异会部分抵消。

UB 第1阶段最慢任务为 `118 → 54`，传输2MiB，开始时间76.516766 us，完成时间154.381826 us，耗时77.865060 us。448Gbps下，2MiB的单链路纯串行化时间约37.449 us：TEN 阶段耗时接近一次传输，而 UB 接近两倍。这与关键流承受更多共享链路竞争或发送等待的解释相符，但仍不足以证明具体发生了两流竞争或定位具体端口。

第11阶段反而是 TEN 更慢，说明该 case 不是每个阶段都按同一比例低估。应优先对齐第1阶段的实际端点、路径及关键流服务过程，而不是给整个 RHD 统一乘一个修正系数。

#### 8.3.5 报头与控制报文形成基础差距，但不是完整解释

TEN 的 `_service_link()` 按分片 payload 字节计算串行化时间；UB 的 `UbTransportChannel::GenDataPacket()`（位于 `src/unified-bus/model/protocol/ub-transport.cc`）加入各层报头，再由 `UbPort`（位于 `src/unified-bus/model/ub-port.cc`）按完整 packet 大小计算链路占用。4096B满分片相对几十字节报头的量级，能解释常见的约几个百分点基础差距，但不能单独解释 RHD 第1阶段接近翻倍及 FullMesh 两阶段明显不对称的结果。

TEN 的 `_ack_return_delay_ns()` 已包含26B理想 transaction ACK 返回延迟，不能再将差距解释为“完全没有 ACK”。该模型仍未复现 ACK 排队、控制报文链路竞争及完整 transaction/transport 交互，这些因素可能进一步影响完成时间。

当前证据已定位主要差距所在阶段，并确认路径选择、调度单位、缓冲和报文占用方面的实现差异；尚不能将全部差距唯一归因于某条链路、某个队列或 CBFC 等待。现有 case 的 packet、queue 和 flow-control trace 均关闭。下一步若要确认因果，应优先采集 RHD / 4MB 第1阶段，以及 FullMesh 两个 case 的 AllGather 阶段的实际路径与队列证据，而不是仅凭比例认定根因。

### 8.4 解释边界

本轮结果已包含 26 B 理想 transaction ACK 返回延迟；原报告将完成边界描述为“仅最后一片正向数据到达”、并据此解释旧数值比例的内容不再适用。理想 ACK 仍不进入队列、不占用竞争链路，不复现 transport ACK、credit 和完整 packet/transaction 行为。剩余差异的具体原因需要对应 trace 证据，不能仅由时间比例推断。

## 九、三个实验的统一分析

### 9.1 相对排序能力

| 实验 | 结果范围 | 严格 pairwise agreement（1ns） | Top-1（完整 block） | 完整排序 |
| --- | --- | --- | --- | --- |
| 32-rank | 100 个 TEN 结果；98 个 UB 完成 | 187/193 = 96.89% | 19/19 = 100.00% | 14/19 = 73.68% |
| 256-rank | 93 个 TEN 结果；93 个 UB 完成 | 171/177 = 96.61% | 17/17 = 100.00% | 11/17 = 64.71% |
| A7 / 144-rank | 20 个 TEN 结果；20 个 UB 完成 | 40/40 = 100.00% | 4/4 = 100.00% | 4/4 = 100.00% |

三个实验独立统计，不合并分母。Top-1 只在五算法全部有有效结果的 block 上评价；精确 tie 仅在 TEN 与 UB 同时 tie 时算一致，不按 UB 次序打破模型 tie。

### 9.2 当前 mismatch 分布

| 实验 | block | 算法对 | 差异类型 |
| --- | --- | --- | --- |
| 32-rank | fullmesh32 / 64KB | ar_nhr / ar_rhd | TEN tie / UB 严格次序 |
| 32-rank | fullmesh32 / 256KB | ar_nhr / ar_rhd | TEN tie / UB 严格次序 |
| 32-rank | fullmesh32 / 1MB | ar_nhr / ar_rhd | TEN tie / UB 严格次序 |
| 32-rank | fullmesh32 / 4MB | ar_nhr / ar_rhd | TEN tie / UB 严格次序 |
| 32-rank | fullmesh32 / 4MB | ar_rhd / ar_ring | 严格次序翻转 |
| 32-rank | ndfm4x8 / 1MB | ar_nhr / ar_ring | 严格次序翻转 |
| 256-rank | fullmesh256 / 64KB | ar_nhr / ar_rhd | TEN tie / UB 严格次序 |
| 256-rank | fullmesh256 / 256KB | ar_nhr / ar_rhd | TEN tie / UB 严格次序 |
| 256-rank | fullmesh256 / 4MB | ar_nhr / ar_rhd | TEN tie / UB 严格次序 |
| 256-rank | fullmesh256 / 16MB | ar_nhr / ar_rhd | TEN tie / UB 严格次序 |
| 256-rank | ring256 / 64KB | ar_fullmesh / ar_rhd | 严格次序翻转 |
| 256-rank | dragonfly256-custom / 4MB | ar_nhr_oneshot / ar_rhd | 严格次序翻转 |

32-rank 有 6 个 mismatch（4 个 tie、2 个翻转），256-rank 有 6 个 mismatch（4 个 tie、2 个翻转）；A7 无 mismatch。FullMesh 的 NHR/RHD tie 在两个规模各出现四次。此分布是结果证据，不是反向 ACK 或共享端口竞争的因果证明。

### 9.3 模型与证据边界

三个结果集均采用 model v3、26 B 理想 transaction ACK 和 4096 B MTU；三个实验均使用现有的 TEN ranker 脚本生成结果。固定路径上的分片流水、出口调度和 phase 依赖仍参与评分；理想 ACK 尾延迟不等于完整的 ACK 排队与链路竞争。

UB 的 packet allocator、有限队列、CBFC credit、transport ACK 和完整 completion 路径仍可能影响相近算法次序。当前排名可以证明观测顺序，不能单独定位某个队列、端口或控制报文为唯一根因。custom Dragonfly-like 结果不推广为 canonical Dragonfly 的一般结论。

### 9.4 时间步长与工程成本

本轮只使用用户指定目录的 1ns 结果，不沿用旧版本的时间步长稳定性结论。TEN wallclock 和 UB wallclock 统计见各实验第5小节。比值反映当前运行记录的工具成本，不是网络通信加速比。

## 十、综合结论与后续工作

当前三个独立实验的 1ns pairwise 一致率分别为 96.89%、96.61% 和 100.00%；完整 block 的 Top-1 均为100%，完整排序一致率分别为73.68%、64.71%和100%。TEN 可用于当前固定配置下的算法筛选，但 Top-1 的本轮成功不构成其他配置上的保证。

后续可对表9.2中的 tie 和翻转补充多次 UB 运行及 packet/queue/ACK 证据；任何模型修改都应重新评价同一候选矩阵，并保留不可比较 case。不得依据 UB 排名反向拟合参数以制造匹配。



