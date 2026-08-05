# TEN 理论耗时计算方案与 5x5 精度实验汇报

> 汇报范围：当前 `ten_validate.py` 的 TEN 稀疏事件模型，以及
> `scratch/20260804-ten-n24-2m-vd10ns-5x5-accuracy` 的 25-case 验证结果。

## 汇报结论

本文采用粗粒度 TEN 方法估算 AllReduce 的通信完成时间。模型以已经生成的 OpenUSim case 为输入，保留实际的通信阶段和
任务依赖关系，并结合物理拓扑、确定路由与显式 TP 映射，将通信过程转换为有向链路上的离散事件调度。DATA 按 `4 KiB`
分段，并与聚合 ACK 共同参与链路排队、串行化、传播和 SP/RR 仲裁，最终计算从首个任务启动到最后一个任务完成传输确认的
整体耗时。相比只使用节点数、数据量、带宽和时延的解析公式，该方法能够进一步反映路径长度、链路共享和阶段依赖，同时保持
低于协议级仿真的计算复杂度。

在 `N=24`、每 rank `2 MiB`、dependency visibility delay 为 `10 ns` 的五种拓扑乘五种 AllReduce 算法实验中：

- 25/25 个 case 仿真成功、任务完整且结论有效；
- 中位精度为 **97.9278%**，P10 精度为 **96.6689%**；
- 25/25 个 case 的精度均达到 90%，严格 25-case 达标率为 **100%**；
- 没有出现 `T_TEN > T_sim` 异常；
- 最差 case 为 `NDFM 4x6 / ar_fullmesh`，精度仍为 **90.0391%**。

因此，在本实验固定的 RTP、HASH、单路径、显式 transport channel、无丢包/重传/流控等待等边界下，TEN 第一版已经能够作为
精度较高的通信完成时间参考模型。该结论不能直接外推到其他消息大小、visibility delay、拥塞控制、流控、重传或自适应路由设置。

---

## 第一部分：TEN 理论耗时计算方案

### 1. 方案定位

这里的 TEN 不是只使用 `N/S/alpha/beta` 的 AllReduce 解析公式，而是一个**拓扑感知、路由感知、竞争感知的粗粒度调度模型**。
它以已经生成的 `traffic.csv` 为算法事实来源，不再重新推导 Ring、NHR 或 RHD 的通信步骤。

TEN 的主要目标是：

1. 保留 AllReduce 的 phase 依赖和任务并发关系；
2. 恢复每条 DATA 和 ACK 的确定路径；
3. 建模共享输出链路上的串行化、传播、排队及 SP/RR 仲裁；
4. 区分 transport complete 与 dependency visible 两种完成语义；
5. 以较低计算成本给出接近 ns-3 仿真的模型预测耗时。

因此，本文所称“理论界”更准确地说是**在明确模型边界下的 TEN 预测耗时**。它不是对所有协议实现都成立的严格数学下界；是否表现为
下界需要通过单位、输入、完成边界和仿真结果共同验证。

### 2. 总体流程

```mermaid
flowchart LR
    A[读取 case 输入] --> B[校验 RTP / HASH / 单路径边界]
    B --> C[构造有向链路与 SP/RR 队列]
    C --> D[构造 phase DAG]
    D --> E[恢复 DATA 与 ACK 路径]
    E --> F[按 4 KiB 划分 DATA segment]
    F --> G[稀疏事件调度]
    G --> H[聚合 ACK 与 visibility 推进]
    H --> I[输出 T_TEN 与诊断统计]
```

当前代码中的核心调用顺序为：

```text
load_case_files
  -> validate_path_configuration
  -> resolve_dependency_visibility_delay
  -> build_directed_link_resources
  -> configure_ub_sp_rr_links
  -> build_phase_dag
  -> resolve_all_task_routes
  -> split_tasks_into_segments
  -> TenScheduler.run
  -> build_summary
  -> write_output_artifacts
```

### 3. 输入与输出

TEN 使用以下 case 输入：

| 输入 | 在 TEN 中的作用 |
|---|---|
| `node.csv` | 节点类型、端口数量和 system ID |
| `topology.csv` | 物理链路两端端口、带宽和传播时延 |
| `routing_table.csv` | 中间节点的候选输出端口、metric 和目的端口范围 |
| `traffic.csv` | 点到点任务、数据量、priority、phase 和依赖关系 |
| `network_attribute.txt` | RTP、多路径、Packet Spray、HASH 和 shortest-path 配置 |
| `transport_channel.csv` | 显式 TP 两端端口、TPN、priority 和 metric |
| `experiment-spec.md` | 可选的 runtime 与 visibility delay 元数据 |

需要特别区分：OpenUSim 仿真器可以使用 on-demand TP 而不提供 `transport_channel.csv`；但当前 TEN 的 `ub-sp-rr` 实现为了准确恢复
本地 TPN 队列槽及其注册顺序，要求成功计算路径包含显式 `transport_channel.csv`。

当前代码写出三类产物：

| 产物 | 用途 |
|---|---|
| `ten_theory_summary.json` | 16 个核心模型、配置和完成时间字段 |
| `ten_task_stats.csv` | 每个任务的 DATA、ACK、排队、串行化、传播和完成时间 |
| `ten_link_stats.csv` | 每条有向链路的字节、忙碌时间、利用率和最大队列深度 |

### 4. TEN 算法分解

#### 4.1 输入校验与单位归一化

所有时间统一转换为 `ns`，带宽统一为 `Byte/s`，数据量统一为 `Byte`。当前模型只接受以下路径配置：

- transport 为 `RTP`；
- `EnableMultiPath=false`；
- RTP `UsePacketSpray=false`；
- `RoutingAlgorithm=HASH`；
- transport `UseShortestPaths=true`；
- 仲裁策略固定为 `ub-sp-rr`。

CTP、多 TP 选择、RTP Packet Spray、自适应路由或无法唯一恢复的显式 TP 连接会在调度开始前失败，不会静默近似。

#### 4.2 构造有向链路资源

`topology.csv` 的每条无向物理链路被展开为两个相互独立的有向 `LinkResource`。每个方向分别维护：

- `next_available_ns`；
- 带宽和传播时延；
- SP/RR 等待队列及轮询 cursor；
- DATA 与 ACK 的发送字节和忙碌时间；
- 首次/最后使用时间及最大队列深度。

这种处理允许全双工链路的两个方向同时传输，同时保证同一有向链路在一个时刻最多串行化一个 segment。

#### 4.3 构造 phase DAG

TEN 按 `phaseId` 聚合 `traffic.csv` 中的任务，并把 `dependOnPhases` 转换为有向无环图。根 phase 在 `0 ns` 解锁；后继 phase
只有在全部前驱 phase 的任务都达到 `TASK_VISIBLE` 后才会解锁。任务的 `delay` 从所属 phase 的解锁时刻开始计算。

#### 4.4 显式端点与确定路由

每个任务使用 `(sourceNode, destNode, priority)` 在 `transport_channel.csv` 中查找唯一 TP 连接，从中得到源/目的物理端口与 TPN。

路由恢复规则如下：

1. DATA 第一跳固定使用源 TP 端口，不在源端重新 HASH；
2. 中间节点只保留最小 metric 的候选，并排除报文实际进入该节点的 ingress port；
3. 若仍有多个候选，使用与 ns-3 对齐的 Murmur3 flow HASH 确定输出端口；
4. 最后一跳必须到达任务绑定的目的端口；
5. ACK 交换源/目的端点后独立恢复反向路径，不能简单倒置 DATA 路径。

所有路径均在事件调度前完成解析，因此缺路由、环路、端口错误或端点歧义会被提前发现。

#### 4.5 DATA 分段与 wire size

每条任务按默认 `4 KiB` 划分为网络调度 segment；最后一个 segment 可以更小。当前粗粒度模型采用：

- DATA：`wire_bytes = payload_bytes`；
- 不展开 UB packet header，也不按仿真的 `TaSegmentBytes=64 KiB` 建模；
- TEN 的 `4 KiB` 是调度粒度，与仿真 TA 分段不是同一个参数。

分段使不同任务和多跳路径能够形成流水，而不是要求完整消息通过一跳后才能进入下一跳。

#### 4.6 SP/RR 链路仲裁

每条有向输出链路执行两级仲裁：

1. **SP**：priority 数值越小，优先级越高，始终先选择最高优先级的非空队列；
2. **RR**：在同一 priority 下，对不同 ingress queue slot 轮询，每次服务一个 TEN segment。

ingress queue slot 的身份按报文所处跳数确定：

- 第一跳 DATA 使用源 TPN 对应的本地 TP slot；
- 第一跳 ACK 使用目的 TPN 对应的本地 TP slot；
- 后续跳使用上一条链路到达当前节点的物理 `dstPortId`。

本地 TP slot 按 `transport_channel.csv` 行顺序追加；每个 priority 的初始 RR cursor 为
`(srcNodeId + srcPortId) % slotCount`，每发送一个 segment 后移动到下一个 slot。同一 slot 内保持 FIFO。

本实验所有任务均为 priority 7，因此不同 priority 之间没有实际竞争，精度主要检验同 priority 的 RR、路径与链路竞争建模。

#### 4.7 稀疏离散事件推进

“稀疏离散事件”描述的是 TEN 推进模型时间的方式。这里的“稀疏”不是指物理拓扑稀疏，而是指时间轴上只记录真正发生状态变化的
时刻。TEN 不会从 `0 ns` 开始逐纳秒扫描全部任务和链路；如果 `100 ns` 到 `182 ns` 之间没有任何事件，它会直接从
`100 ns` 跳到 `182 ns`。

这种方法保留了 segment 的排队、发送、传播和到达顺序，但计算量主要随任务数、segment 数和路径跳数增长，而不是随总仿真
时间的纳秒数增长。对于持续数百微秒、但只有有限任务和链路状态变化的 AllReduce case，可以显著减少空时间点计算。

##### 4.7.1 事件队列与状态推进

TEN 使用最小堆保存事件，每个事件的排序键为：

```text
(timestamp_ns, event_order, sequence)
```

- `timestamp_ns`：事件发生的模型时间；
- `event_order`：同一时刻不同事件类型的固定优先级；
- `sequence`：同类型、同时间事件的稳定插入顺序，避免容器遍历顺序改变结果。

一条 DATA segment 的典型状态推进过程为：

```text
PHASE_UNLOCK
  -> SEGMENT_READY
  -> QUEUED
  -> IN_FLIGHT
  -> SEGMENT_ARRIVE
  -> 下一跳 SEGMENT_READY，或者 PAYLOAD_COMPLETE
```

任务的全部 DATA segment 到达后，再进入 ACK 和可见完成过程：

```text
PAYLOAD_COMPLETE
  -> ACK_READY
  -> ACK 的 SEGMENT_READY / QUEUED / IN_FLIGHT / SEGMENT_ARRIVE
  -> TRANSPORT_COMPLETE
  -> TASK_VISIBLE
  -> PHASE_COMPLETE
```

其中 `SEGMENT_READY` 表示 segment 已具备进入当前下一跳输出队列的条件，不表示它已经开始发送；是否能立即发送还取决于
SP/RR 仲裁和链路是否空闲。

##### 4.7.2 同一时间戳的处理顺序

相同时间戳的全部状态变化先处理完，再对受影响链路统一仲裁。固定顺序为：

1. `SEGMENT_ARRIVE`；
2. `PAYLOAD_COMPLETE`；
3. `ACK_READY`；
4. `TRANSPORT_COMPLETE`；
5. `TASK_VISIBLE`；
6. `PHASE_COMPLETE`；
7. `PHASE_UNLOCK`；
8. `SEGMENT_READY`；
9. `LINK_AVAILABLE`；
10. 对受影响链路按稳定 `link_id` 顺序统一仲裁。

内层事件循环会持续处理新产生的同时间戳事件。例如 visibility delay 为 `0 ns` 时，某个 ACK 在时刻 `t` 到达后，可能在同一个
`t` 连续产生 `TRANSPORT_COMPLETE`、`TASK_VISIBLE`、`PHASE_COMPLETE` 和后继 `PHASE_UNLOCK`。TEN 会先完成这条零额外延迟
的状态传播，再进行该时刻的链路仲裁。

这一规则还有两个作用：

- 多个 segment 同时到达同一输出链路时，先让它们全部入队，再由 SP/RR 统一选择；
- 多条链路同一时刻释放时，按稳定 `link_id` 顺序处理，保证相同输入得到相同结果。

##### 4.7.3 链路发送时间公式

对 wire size 为 `W` Byte、链路带宽为 `B` Byte/s 的一次发送，先确定实际开始时间：

```text
start_ns = max(current_time_ns, ready_ns, link.next_available_ns)
```

三个时间约束分别表示：

| 时间 | 含义 |
|---|---|
| `current_time_ns` | 调度器当前处理的事件时刻，不能回到过去发送 |
| `ready_ns` | segment 到达当前输出链路队列的时刻 |
| `link.next_available_ns` | 上一个 segment 完成串行化、该有向链路重新空闲的时刻 |

只有三个条件都满足后才能开始发送，所以必须取最大值。由此得到当前跳的排队时间：

```text
queueing_ns = start_ns - ready_ns
```

随后计算链路把全部 segment bytes 推上链路所需的串行化时间：

```text
serialization_ns = ceil(W * 1e9 / B)
```

单位换算关系为：

```text
Byte * ns/s / (Byte/s) = ns
```

TEN 使用整数纳秒，因此采用向上取整。这样不会因为整数截断而低估链路占用时间，也能保证任意非空 segment 至少占用链路
`1 ns`。

最后得到链路释放时刻和下一节点到达时刻：

```text
tx_end_ns  = start_ns + serialization_ns
arrival_ns = tx_end_ns + propagation_delay_ns
```

##### 4.7.4 数值示例

以本实验的 `4 KiB` DATA segment 和 `400 Gbps` 链路为例：

```text
W = 4096 Byte
B = 400 Gbps = 50,000,000,000 Byte/s

serialization_ns
  = ceil(4096 * 1e9 / 50,000,000,000)
  = ceil(81.92)
  = 82 ns
```

假设该 segment 在 `100 ns` 进入队列，但链路要到 `150 ns` 才空闲，链路传播时延为 `10 ns`：

```text
start_ns    = max(150, 100, 150) = 150 ns
queueing_ns = 150 - 100           = 50 ns
tx_end_ns   = 150 + 82            = 232 ns
arrival_ns  = 232 + 10            = 242 ns
```

对应时间线为：

```text
100 ns          150 ns                  232 ns       242 ns
  |                |                       |            |
进入链路队列      开始串行化              链路释放      到达下一节点
  |<--排队50ns--->|<--串行化82ns--------->|<-传播10ns->|
```

##### 4.7.5 链路释放、到达与多跳流水

一次发送会生成两个不同事件：

- `LINK_AVAILABLE@tx_end_ns`：发送端完成串行化，该有向链路可以发送下一个 segment；
- `SEGMENT_ARRIVE@arrival_ns`：当前 segment 完成传播并到达下一节点，随后才能请求下一跳。

在上面的例子中，链路从 `232 ns` 起就能发送下一个 segment，但前一个 segment 到 `242 ns` 才到达下一节点。也就是说，前一个
segment 仍在传播时，后一 segment 已经可以占用当前链路。这正是 TEN 能够表现 segment 流水的原因。

如果把链路一直占用到 `arrival_ns`，就会把传播时间错误地当成发送端串行化资源占用时间，从而系统性高估共享链路耗时；如果在
`tx_end_ns` 就让 segment 进入下一跳，则会忽略传播时延并低估多跳耗时。

因此，稀疏离散事件推进并没有省略排队、串行化或传播过程，只是把连续时间计算转换为少量有明确语义的状态变化事件。在该
抽象层次内，事件队列最终得到每条任务的 `transport_complete_ns`，再由第 4.9 节的完成时间定义汇总为整体 `T_TEN`。

#### 4.8 聚合 ACK 与 visibility

一个任务的全部 DATA segment 到达目的节点后，TEN 生成一个固定 `79 Byte` 的 RTP 聚合 transaction ACK，ACK 生成延迟固定为
`0 ns`。ACK 按独立恢复的反向路径参与普通链路排队和 SP/RR 仲裁。

ACK 返回源节点时产生 `TRANSPORT_COMPLETE`；再经过 dependency visibility delay 后产生 `TASK_VISIBLE`。visibility delay 不会增加
到每一跳上，但会通过后继 phase 的解锁时间进入多 phase 总耗时。

#### 4.9 完成时间定义

主要 TEN 预测耗时定义为：

```text
T_TEN = max(task.transport_complete_ns) - min(task.start_ns)
```

内部还维护可见完成时间：

```text
T_TEN_visible = max(task.completion_visible_ns) - min(task.start_ns)
```

与 `task_statistics.csv` 比较时使用 `T_TEN`。最后一个 phase 之后的 visibility delay 不计入 `T_TEN`；中间 phase 的 visibility
delay 会推迟后继任务，因此会间接计入最终 `T_TEN`。

### 5. 当前模型边界

当前 TEN 已建模：

- `traffic.csv` phase DAG 与任务启动延迟；
- 确定的 DATA/ACK 正反向路径；
- 异构链路带宽和传播时延；
- 多跳流水和共享输出链路竞争；
- `ub-sp-rr` 仲裁；
- payload-only DATA 与单个 79 Byte 聚合 ACK；
- dependency visibility delay。

当前 TEN 未建模或有意近似：

- reduction 计算耗时；
- DATA packet header 和 `4 KiB` 以下 packetization；
- 节点 `forwardDelay`、`allocationDelay`；
- packet-level TP ACK、逐 TA ACK、CNP 等控制报文；
- 有限 buffer、丢包、HOL blocking、重传；
- PFC/CBFC 与拥塞控制等待；
- Packet Spray、多 TP 动态选择和自适应路由；
- 独立 NIC 注入/接收带宽上限。

这些边界决定了实验结论的适用范围，也解释了为什么 TEN 适合作为快速理论参考，而不能完全替代协议级 ns-3 仿真。

---

## 第二部分：N=24、2 MiB、VD=10 ns 的 5x5 精度实验

### 6. 实验目的

实验在固定规模和协议边界下，对五种拓扑与五种 AllReduce 算法做全因子交叉，回答以下问题：

1. TEN 预测的通信完成时间与 ns-3 仿真完成时间有多接近；
2. 精度是否能够在全部 25 个组合上达到 90%；
3. 精度在不同拓扑和算法之间是否稳定；
4. 是否存在任务不完整、输入不一致或 `T_TEN > T_sim` 异常。

该实验是 `absolute-sweep`，没有人为指定基线。拓扑和算法是矩阵内的两个变化因素；不能把某一行当作隐式 control，也不能从本组
数据单独推断消息大小或 visibility delay 的因果效应。

### 7. 实验设置

#### 7.1 固定参数

| 项目 | 设置 |
|---|---|
| 主机/rank 数 | `24` |
| 通信域 | 1 个通信域，`comm_domain_size=24` |
| rank mapping | `linear` |
| 每 rank AllReduce 输入 | `2 MiB = 2,097,152 Byte` |
| workload | `URMA_WRITE`，priority 7，phase delay 0 ns |
| 物理链路 | 400 Gbps，传播时延 10 ns |
| 节点处理延迟 | `forwardDelay=0 ns`，`allocationDelay=0 ns` |
| transport | RTP，precomputed `transport_channel.csv` |
| 路由 | shortest-path + HASH，关闭 multipath 和 Packet Spray |
| 仿真运行 | single thread，non-MPI，non-MTP，`RngRun=10` |
| flow control / CC | FlowControl=NONE，`UB_CC_ENABLED=false` |
| loss / recovery | 关闭 fault、loss injection 和 retransmission |
| 仿真 TA segment | 65,536 Byte |
| TEN segment | 4,096 Byte |
| TEN 仲裁 | `ub-sp-rr` |
| dependency visibility delay | TEN 与仿真均为 10 ns |

`2 MiB` 是每个 rank 的 AllReduce 输入总量，不代表 `traffic.csv` 中每条点到点任务都发送 2 MiB。具体任务大小由各算法的阶段和
数据切分方式决定。

#### 7.2 五种拓扑

| 拓扑 | 24-rank 实现 | 无向物理链路数 |
|---|---|---:|
| FullMesh 24 | 24 个 DEVICE 直接全互连 | 276 |
| Ring 24 | 24 个 DEVICE 构成一个环 | 24 |
| NDFM 4x6 | 四个 6 节点行 clique 加六个 4 节点列 clique | 96 |
| Clos 24-L4-S6 | 24 host、4 leaf、6 spine，6 host/leaf，1:1 非超卖 | 48 |
| Dragonfly `p2-a3-h1-g4` | 24 host、12 router，满足 `g=a*h+1` | 42 |

每种拓扑均预计算 276 条 host-pair transport channel 记录。五个 NDFM case 均通过严格路由校验，未出现
`ambiguous-endpoint-route`。

#### 7.3 五种 AllReduce 算法

| 算法 | 任务数 | 本实验中的通信结构 |
|---|---:|---|
| `ar_fullmesh` | 1104 | 全互连 ReduceScatter + AllGather |
| `ar_ring` | 1104 | `2*(N-1)` 个顺序阶段 |
| `ar_nhr` | 240 | `ceil(log2(N))` 级 ReduceScatter + AllGather |
| `ar_nhr_oneshot` | 46 | 二项树 full-buffer Reduce + Broadcast |
| `ar_rhd` | 144 | N=24 的非 2 次幂 recursive halving-doubling |

#### 7.4 指标定义

TEN 与仿真使用相同的任务级完成边界：

```text
T_TEN = ten_modeled_completion_time_ns
T_sim = 1000 * (max(taskCompletesTime(us)) - min(taskStartTime(us)))

attainment = T_TEN / T_sim
accuracy   = min(T_TEN, T_sim) / max(T_TEN, T_sim)
```

`accuracy` 是对称精度，范围为 `(0, 1]`。本实验 25 个 case 均满足 `T_TEN <= T_sim`，所以每一行都有
`attainment = accuracy`。

预注册目标为：

- 25/25 case 完整且可下结论；
- 中位 accuracy 不低于 95%；
- P10 accuracy 不低于 90%；
- 至少 23/25 case 的 accuracy 不低于 90%；
- 单独报告固定分母为 25 的严格达标率；
- 所有 `T_TEN > T_sim` 情况必须作为异常保留。

### 8. 实验完整性

本报告重新核对了 25 个 case 的原始归档，结果如下：

- 25/25 TEN 计算成功，25/25 ns-3 最终运行返回码为 0；
- `task_statistics.csv` 行数、完成任务数和 `traffic.csv` 任务数全部一致；
- 25 个 `T_TEN` 与各 case 的 `ten_theory_summary.json` 一致；
- 25 个 `T_sim` 均由原始任务起止时间重新计算并与分析 CSV 一致；
- 25 个 case 的 TEN 输入文件 SHA-256 均与归档 summary 一致；
- 所有 case 均使用 `segment_size_bytes=4096`、`visibility_delay_ns=10` 和 `ub-sp-rr`。

`fullmesh24-ar-ring` 的首次 canary 曾因 CRLF 配置解析失败，修正换行后最终重跑成功，最终日志干净且 1104/1104 个任务完整，
因此最终结果不是 inconclusive。

#### 8.1 Summary schema 版本说明

该实验生成于 summary 精简之前，25 个归档 `ten_theory_summary.json` 均为 schema v1、59 字段。当前
`ten_validate.py` 使用 schema v2，只保留 16 个核心字段。本文实验计算只依赖两版共有的
`ten_modeled_completion_time_ns`、segment、visibility、arbitration、任务数等字段，并已核对原始输入哈希和任务统计，因此归档
schema 差异不影响本报告的时间与精度结果。

### 9. 总体实验结果

| 指标 | 结果 | 目标 | 判断 |
|---|---:|---:|---|
| 完整且可下结论的 case | 25/25 | 25/25 | 通过 |
| 中位 accuracy | 97.9278% | >=95% | 通过 |
| P10 accuracy | 96.6689% | >=90% | 通过 |
| accuracy >=90% | 25/25 | >=23/25 | 通过 |
| 严格 25-case 达标率 | 100% | 单独报告 | 通过 |
| 全部 25 case 均 >=90% | 是 | 更强目标 | 通过 |
| `T_TEN > T_sim` 异常 | 0 | 必须披露 | 无异常 |
| inconclusive case | 0 | 不得隐藏 | 无 |

P10 使用预注册的 nearest-rank 定义：将 25 个有效 accuracy 升序排列，取
`ceil(0.10*25)=3`，即第三小的 accuracy。

### 10. 5x5 精度结果矩阵

表中数值为 `accuracy * 100%`。粗体标出低于 95% 的两个组合。

| topology | `ar_fullmesh` | `ar_ring` | `ar_nhr` | `ar_nhr_oneshot` | `ar_rhd` |
|---|---:|---:|---:|---:|---:|
| FullMesh 24 | 96.8614% | 98.1361% | 98.1379% | 98.1383% | 97.4430% |
| Ring 24 | 96.6689% | 98.1361% | 98.1664% | 98.1458% | 96.8163% |
| NDFM 4x6 | **90.0391%** | 98.1258% | 97.9278% | 98.1400% | 97.1923% |
| Clos 24-L4-S6 | **91.5516%** | 97.2100% | 97.1882% | 98.1437% | 97.2625% |
| Dragonfly `p2-a3-h1-g4` | 96.9403% | 98.2550% | 98.1794% | 98.1441% | 97.4409% |

### 11. 25 个 case 的时间与精度

为便于汇报，时间统一换算为 `us`；计算和比对仍使用原始 `ns` 精度。

| # | topology | algorithm | T_TEN (us) | T_sim (us) | accuracy |
|---:|---|---|---:|---:|---:|
| 1 | fullmesh24 | ar_fullmesh | 3.554 | 3.669 | 96.8614% |
| 2 | fullmesh24 | ar_ring | 82.008 | 83.566 | 98.1361% |
| 3 | fullmesh24 | ar_nhr | 80.826 | 82.360 | 98.1379% |
| 4 | fullmesh24 | ar_nhr_oneshot | 420.150 | 428.120 | 98.1383% |
| 5 | fullmesh24 | ar_rhd | 162.998 | 167.275 | 97.4430% |
| 6 | ring24 | ar_fullmesh | 273.582 | 283.009 | 96.6689% |
| 7 | ring24 | ar_ring | 82.008 | 83.566 | 98.1361% |
| 8 | ring24 | ar_nhr | 182.796 | 186.210 | 98.1664% |
| 9 | ring24 | ar_nhr_oneshot | 423.894 | 431.902 | 98.1458% |
| 10 | ring24 | ar_rhd | 531.438 | 548.914 | 96.8163% |
| 11 | ndfm4x6 | ar_fullmesh | 24.652 | 27.379 | 90.0391% |
| 12 | ndfm4x6 | ar_ring | 163.043 | 166.157 | 98.1258% |
| 13 | ndfm4x6 | ar_nhr | 161.378 | 164.793 | 97.9278% |
| 14 | ndfm4x6 | ar_nhr_oneshot | 420.982 | 428.961 | 98.1400% |
| 15 | ndfm4x6 | ar_rhd | 205.630 | 211.570 | 97.1923% |
| 16 | clos24-l4-s6 | ar_fullmesh | 82.280 | 89.873 | 91.5516% |
| 17 | clos24-l4-s6 | ar_ring | 96.452 | 99.220 | 97.2100% |
| 18 | clos24-l4-s6 | ar_nhr | 111.762 | 114.995 | 97.1882% |
| 19 | clos24-l4-s6 | ar_nhr_oneshot | 422.854 | 430.852 | 98.1437% |
| 20 | clos24-l4-s6 | ar_rhd | 270.662 | 278.280 | 97.2625% |
| 21 | df24-p2-a3-h1-g4 | ar_fullmesh | 128.594 | 132.653 | 96.9403% |
| 22 | df24-p2-a3-h1-g4 | ar_ring | 173.187 | 176.263 | 98.2550% |
| 23 | df24-p2-a3-h1-g4 | ar_nhr | 241.192 | 245.664 | 98.1794% |
| 24 | df24-p2-a3-h1-g4 | ar_nhr_oneshot | 423.062 | 431.062 | 98.1441% |
| 25 | df24-p2-a3-h1-g4 | ar_rhd | 281.320 | 288.708 | 97.4409% |

### 12. 分组结果

#### 12.1 按拓扑分组

| topology | median | mean | min | max | >=90% |
|---|---:|---:|---:|---:|---:|
| fullmesh24 | 98.1361% | 97.7433% | 96.8614% | 98.1383% | 5/5 |
| ring24 | 98.1361% | 97.5867% | 96.6689% | 98.1664% | 5/5 |
| ndfm4x6 | 97.9278% | 96.2850% | 90.0391% | 98.1400% | 5/5 |
| clos24-l4-s6 | 97.2100% | 96.2712% | 91.5516% | 98.1437% | 5/5 |
| df24-p2-a3-h1-g4 | 98.1441% | 97.7920% | 96.9403% | 98.2550% | 5/5 |

#### 12.2 按算法分组

| algorithm | median | mean | min | max | >=90% |
|---|---:|---:|---:|---:|---:|
| ar_fullmesh | 96.6689% | 94.4122% | 90.0391% | 96.9403% | 5/5 |
| ar_ring | 98.1361% | 97.9726% | 97.2100% | 98.2550% | 5/5 |
| ar_nhr | 98.1379% | 97.9199% | 97.1882% | 98.1794% | 5/5 |
| ar_nhr_oneshot | 98.1437% | 98.1424% | 98.1383% | 98.1458% | 5/5 |
| ar_rhd | 97.2625% | 97.2310% | 96.8163% | 97.4430% | 5/5 |

### 13. 结果解读

1. **总体精度稳定。** 25 个 case 的中位值接近 98%，P10 仍高于 96%，说明高精度不是由少数最好 case 拉高。
2. **所有预注册目标均通过。** 没有失败、跳过或 inconclusive 行被从统计中删除，严格固定分母达标率为 100%。
3. **TEN 在本组实验中始终更乐观。** 所有 `T_TEN` 都小于 `T_sim`，没有出现仿真快于 TEN 的时间边界异常。
4. **`ar_nhr_oneshot` 最稳定。** 五种拓扑上的精度范围仅为 98.1383% 到 98.1458%。
5. **`ar_fullmesh` 对拓扑变化最敏感。** 其平均精度为 94.4122%，最低点集中在 NDFM 4x6 和 Clos；这一现象是描述性结果，
   仅凭精度矩阵不能断言具体链路、端口或协议机制是根因。
6. **NDFM 已形成有效精度数据。** 使用显式 transport channel 后，五个 NDFM case 均未出现端点歧义，全部完整结束并通过
   90% 门槛。

### 14. 最终结论与汇报边界

本实验支持以下结论：在 24 ranks、2 MiB/rank、10 ns visibility delay、400 Gbps/10 ns 链路、RTP HASH 单路径和禁用流控/重传
等固定条件下，当前 TEN 粗粒度稀疏事件模型在五种拓扑乘五种 AllReduce 算法上达到 **100% 的 90% 精度达标率**，中位精度为
**97.9278%**。

本实验不支持以下外推：

- 不能证明 TEN 在任意规模、任意消息大小或任意 visibility delay 下都达到 90%；
- 不能分别归因数据量和 visibility delay 的影响；
- 不能用本矩阵证明拥塞控制、PFC/CBFC、有限 buffer、丢包或重传场景的精度；
- 不能仅从 `T_TEN/T_sim` 差值确定某条链路、端口或 phase 是误差根因；
- 不能把该模拟结果表述为真实硬件测量结果。

后续若需要提高最差组合的精度，应优先针对 `NDFM 4x6 / ar_fullmesh` 和 `Clos / ar_fullmesh` 使用现有 TEN task/link 统计与仿真
trace 做定向误差分解，而不是先引入统一校准系数。

## 数据来源

- 当前实现：[`ten_validate.py`](.codex/skills/openusim-theory-validate/scripts/ten_validate.py)
- 实验计划：[`experiment-plan.md`](scratch/20260804-ten-n24-2m-vd10ns-5x5-accuracy/experiment-plan.md)
- 实验矩阵：[`matrix.yaml`](scratch/20260804-ten-n24-2m-vd10ns-5x5-accuracy/matrix.yaml)
- 运行台账：[`run-ledger.md`](scratch/20260804-ten-n24-2m-vd10ns-5x5-accuracy/run-ledger.md)
- 25 行结果：[`ten-accuracy-results.csv`](scratch/20260804-ten-n24-2m-vd10ns-5x5-accuracy/analysis/ten-accuracy-results.csv)
- 聚合统计：[`ten-accuracy-summary.json`](scratch/20260804-ten-n24-2m-vd10ns-5x5-accuracy/analysis/ten-accuracy-summary.json)
- 原始证据：`scratch/20260804-ten-n24-2m-vd10ns-5x5-accuracy/cases/<case-id>/output/`
