# TEN 计算 AllReduce 模型预测耗时设计方案

## 1. 文档目的

本文档定义在 OpenUSim 项目中，根据已准备好的 AllReduce case，使用隐式稀疏时间状态的粗粒度时间扩展网络
（Time-Expanded Network，TEN）预测通信完成时间的第一版设计，并给出后续精度升级边界。

该模型直接使用 `traffic.csv` 中已经生成的算法阶段、点到点通信关系和消息大小，结合：

- `node.csv` 中的节点、端口和类型信息；
- `topology.csv` 中的物理链路、带宽与传播时延；
- `routing_table.csv` 中的实际候选出端口；
- `network_attribute.txt` 中与路由和调度有关的配置；
- `transport_channel.csv` 中的显式 TP 端口、TPN、priority 和 metric；
- `traffic.csv` 中的 phase 依赖、优先级与启动延迟；

构造一份离散、可执行的网络调度。TEN 同时维护任务的传输完成时间和依赖可见时间：

- `transport_complete_ns` 对应 ns-3 的 `WQE Completes`，用于与 `task_statistics.csv` 的
  `taskCompletesTime(us)` 比较；
- `completion_visible_ns` 等于 `transport_complete_ns + visibility_delay_ns`，用于 phase 完成判断和后继任务解锁。

visibility delay 会通过后继 phase 的启动时间进入整体耗时，但最后一个 phase 之后的 visibility delay 不计入
`task_statistics.csv` 的统计边界。

本文档只设计 TEN 模型，不再额外计算独立的拓扑聚合下界。

### 1.1 第一版强制契约

第一版只实现以下能力：

```text
输入：traffic.csv phase DAG、topology.csv 有向链路、固定路径或 RTP Packet Spray 关闭时的 HASH 路径
路径：每个 AlgorithmMessage 只绑定一个 TP 端点连接，并使用一条确定的正向路径和一条确定的 ACK 路径
配置：ns3::UbApp::TransportMode=RTP、ns3::UbApp::EnableMultiPath=false
      ns3::UbTransportChannel::UsePacketSpray=false、ns3::UbRoutingProcess::RoutingAlgorithm=HASH
调度：4 KiB 默认可配置 TenSegment、每个有向输出链路独立 ub-sp-rr
完成：一个固定 79 Bytes 的 RTP aggregate final ACK、visibility 用于后续 phase 解锁
输出：ten_theory_summary.json、ten_task_stats.csv、ten_link_stats.csv
```

第一版是确定性的粗粒度模型，不复现 UB packet 级协议和交换机实现。CTP、精确数据 wire size、逐 TA ACK、完整边记录、
关键路径重建和 packet 级交错都属于后续精度升级能力。

## 2. 输出语义

模型的核心输出定义为：

$$
T_{\text{TEN}}
=
\max_m T_{\text{transport-complete}}(m)
-
\min_m T_{\text{start}}(m)
$$

其中，`m` 是 `traffic.csv` 中的一条任务，也就是一条算法级点到点消息；`T_start` 对应任务真正交给
`UbApp` 的启动时刻，`T_transport-complete` 对应 ns-3 写出 `WQE Completes` trace 的时刻。

同时保留依赖调度器内部的完全可见耗时：

$$
T_{\text{TEN-visible}}
=
\max_m T_{\text{visible}}(m)
-
\min_m T_{\text{start}}(m)
$$

`T_TEN` 是与 `task_statistics.csv` 比较的主要结果；`T_TEN-visible` 是内部调度和诊断结果。

为了计算主结果并定位误差，模型同时保留三个任务时间点：

```text
payload_complete_ns       # 全部正向 payload 到达目的端，仅用于诊断
transport_complete_ns     # transaction ACK 返回源端，用于对外验证
completion_visible_ns     # 加入 visibility delay 后，用于 phase DAG
```

三者的关系为：

$$
T_{\text{payload}}(m)
\le
T_{\text{transport-complete}}(m)
\le
T_{\text{visible}}(m)
$$

`T_TEN` 的严格语义是：

> 在给定消息 DAG、路由、链路容量、传播时延、分段粒度和仲裁策略后，TEN
> 离散调度器生成的一份模型预测完成时间。

因此，`T_TEN` 是抽象模型中的可行调度时间，不应命名为严格数学下界。即使加入 ACK 和 visibility，
它仍可能因为聚合 ACK、粗粒度分段或忽略拥塞控制等机制而低于或高于 ns-3 仿真时间。

建议稳定字段名为：

```text
ten_modeled_completion_time_ns
```

不要复用当前公式模型中的：

```text
theory_completion_time_lower_bound_ns
```

## 3. 与现有公式模型的关系

当前 `.codex/skills/openusim-theory-validate/scripts/theory_validate.py` 是标量
alpha-beta 公式模型，只读取算法、rank 数、每 rank 数据量、标量启动时延和标量带宽。它有意忽略：

- 路由和跳数；
- phase DAG；
- 多路径选择；
- 物理链路竞争；
- 端口和队列调度；
- 节点转发时延；
- transaction ACK、协议 wire size 和 dependency visibility。

TEN 是另一种模型，不能静默改变上述脚本和既有 JSON 字段的语义。当前实现将两个入口并列保存在
`openusim-theory-validate` 下，依靠不同脚本、模型标识、输出文件和时间字段隔离语义：

```text
.codex/skills/openusim-theory-validate/scripts/theory_validate.py
.codex/skills/openusim-theory-validate/scripts/ten_validate.py
```

`theory_validate.py` 的 alpha-beta 产物契约保持不变；`ten_validate.py` 使用 `sparse-event-ten`、
`ten_theory_summary.json`、`ten_task_stats.csv` 和 `ten_link_stats.csv`。TEN 的实现测试位于
`tests/openusim_skills/test_ten_validate.py`。

## 4. 输入文件

### 4.1 `traffic.csv`

每一行表示一条算法级点到点消息，而不是一个网络包。主要字段为：

| 字段 | TEN 中的含义 |
|---|---|
| `taskId` | 算法消息唯一标识 |
| `sourceNode` / `sourceNodeId` | 源节点，兼容仓库中的两种现有表头 |
| `destNode` / `destNodeId` | 目的节点，兼容仓库中的两种现有表头 |
| `dataSize(Byte)` | 该阶段实际发送的 payload 大小 |
| `opType` | 操作类型，第一版支持 `URMA_WRITE` |
| `priority` | 调度优先级，数值越小优先级越高 |
| `delay` | phase 解锁后的任务启动延迟 |
| `phaseId` | 所属算法阶段 |
| `dependOnPhases` | 当前 phase 依赖的前序 phase 集合 |

Ring、RHD、NHR 等算法的消息划分已经由 `traffic.csv` 表达。例如 RHD 的
`S/2、S/4、...` 直接表现为不同 phase 的不同 `dataSize(Byte)`。TEN 不再从 AllReduce
公式重新推导这些大小。

`traffic.csv` 只给出源、目的节点，不给出 TP 的源端口和目的端口。TEN 必须在调度前根据
`routing_table.csv`、`topology.csv` 和运行配置解析端点连接，不能把任一端口默认为 `0`。

### 4.2 `topology.csv`

表头为：

```text
nodeId1,portId1,nodeId2,portId2,bandwidth,delay
```

一行物理全双工链路应展开为两个独立的有向资源：

```text
(nodeId1, portId1) -> (nodeId2, portId2)
(nodeId2, portId2) -> (nodeId1, portId1)
```

两个方向分别维护可用时间和等待队列。一个方向上的拥塞不能自动占用反方向带宽。

### 4.3 `node.csv`

TEN 第一版使用以下字段：

- `nodeId`，支持 `a..b` 范围；
- `nodeType`；
- `portNum`；

`forwardDelay` 和 `allocationDelay` 第一版只读取，不进入时间计算。节点处理流水和精确交换机
分配时延在精度验证证明必要后加入。

### 4.4 `routing_table.csv`

表头为：

```text
nodeId,dstNodeId,dstPortId,outPorts,metrics
```

需要支持：

- `nodeId`、`dstNodeId`、`dstPortId` 的压缩范围；
- 一条路由记录中的多个 `outPorts`；
- 与每个出端口对应的 `metrics`；
- 精确记录优先于范围记录；
- 逐跳检查路由是否能够到达目的节点；
- 检测路由环路和无出端口情况。

路由查找键是 `(nodeId, dstNodeId, dstPortId)`。其中 `dstPortId` 表示最终目的节点的接口端口，不是当前跳的入端口；选定后，
在全部中间节点的逐跳查询中保持不变。例如 FullMesh case 中节点 `1 -> 2` 使用
`(nodeId=1, dstNodeId=2, dstPortId=1)`，因此不能使用 `dstPortId=0` 的全局默认值。

可以复用 `scratch/ns-3-ub-tools/case_topology_loader.py` 中已有的节点、链路和压缩路由解析逻辑。

### 4.5 `network_attribute.txt`

该文件是 ns-3 ConfigStore RawText 输入，当前 case 生成器会写出两类合法记录：

```text
default <qualified ns-3 attribute> "<value>"
global  <GlobalValue name>         "<value>"
```

解析器必须同时接受并分别保存 `default` 与 `global`，不能因为 V1 当前不消费某条合法 `global` 记录就拒绝整个 case。
`default` 使用完全限定的 ns-3 属性名作为键，`global` 使用 GlobalValue 名称作为键；两类记录属于不同作用域，不能相互覆盖。

不同 ns-3 类型还可以定义同名属性。解析器必须保留完全限定属性名，不能只保存最后一段属性名，也不能通过
`key.endswith("UsePacketSpray")` 判断当前 RTP 数据路径是否启用了 Packet Spray。第一版至少解析或确认：

| 完全限定属性名 | 当前作用 | TEN V1 行为 |
|---|---|---|
| `ns3::UbApp::TransportMode` | URMA transport 选择 | 只接受 `RTP` |
| `ns3::UbApp::EnableMultiPath` | 为同一任务创建并绑定多个 TP | 只接受 `false` |
| `ns3::UbTransportChannel::UsePacketSpray` | RTP packet 是否逐 packet 改变 HASH salt | 只接受 `false` |
| `ns3::UbRoutingProcess::RoutingAlgorithm` | 交换机逐跳候选端口选择 | 只接受 `HASH` |
| `ns3::UbApp::UseShortestPaths` | TP 端点连接候选过滤 | 读取并用于端点解析 |
| `ns3::UbTransportChannel::UseShortestPaths` | RTP packet 的逐跳最短路标志 | 读取并用于路由解析 |

`ns3::UbApp::EnableMultiPath=true` 会让 `UbApp` 将多个 TPN 传给 `JettyBindTp()`，已经超出“每个
`AlgorithmMessage` 一个 `EndpointConnection`”的第一版模型，因此必须在端点候选解析前返回
`unsupported-app-multipath`，不能等到后面表现为 `AmbiguousEndpointRouteError`。

对 RTP case，Packet Spray 的判定字段必须是
`ns3::UbTransportChannel::UsePacketSpray`。以下同名或近似属性不参与 RTP V1 的拒绝判断：

- `ns3::UbLdstApi::UsePacketSpray`，属于 LDST API 路径；
- `ns3::UbFault::UbFaultUsePacketSpray`，属于 fault 流量；
- `ns3::UbApp::UsePacketSpray`，当前源码只传给 CTP service，而 V1 已拒绝 CTP。

这些属性即使为 `true`，只要 RTP transport channel 的 Packet Spray 为 `false`，就不能误拒当前 URMA/RTP case。当前实现
只按完全限定属性名读取有效路径配置，不再把这些作用域外的同名属性写入精简后的 summary。

有效配置的解析优先级为：运行命令显式覆盖、`network_attribute.txt` 中同一作用域内按出现顺序的最后一次赋值、当前模型版本
记录的 ns-3 默认值。`default` 中的同名键只能覆盖 `default`，`global` 中的同名键只能覆盖 `global`。
`EnableMultiPath` 和 RTP Packet Spray 的当前源码默认值均为 `false`；解析器内部保留最终值和来源，用于错误诊断，但 V2
summary 只保留会直接标识模型运行方式的核心字段。

当前实现已建模交换机输出侧的 `SP/RR` 调度。CBFC/PFC、有限 buffer、丢包、重传和拥塞控制仍不进入第一版时间模型；这些
边界由本文统一说明，不在每个 case 的 V2 summary 中重复展开。

### 4.6 运行参数与协议配置

`traffic.csv` 不包含 transport 类型、运行模式和 dependency visibility delay。TEN 必须从已记录的运行命令、case 配置或
等价的结构化运行元数据获得：

- `transport_mode`：从有效的 `ns3::UbApp::TransportMode` 获得，第一版只支持 `RTP`，其他值返回
  `unsupported-transport-mode`；
- `runtime_mode`：用于判断 visibility delay 是否可以按 ns-3 规则自动推导；
- `dependency_visibility_delay`：显式配置时优先。

visibility delay 的实际解析优先级为：

1. 显式 `--dependency-visibility-delay=<Time>`；
2. `experiment-spec.md` 中唯一的 `dependency_visibility_delay`；
3. 若任务没有 phase 依赖，使用 `0 ns`；
4. `runtime_mode=mtp` 时取全部正传播时延链路的最小值；`runtime_mode=mpi` 时取跨 `systemId` 链路传播时延的最小值；
5. 若存在 phase 依赖但仍无法得到该值，返回 `unresolved-dependency-visibility-delay`。

不能在存在依赖时因为输入缺失而静默使用 `0 ns`。解析器内部保留最终数值、来源和运行模式；V2 summary 只输出最终的：

```text
visibility_delay_ns
```

对应实现依据为 `src/unified-bus/examples/ub-case-runner.cc` 中的 `ConfigureTrafficDependencyVisibility()`，以及
`src/unified-bus/model/ub-traffic-gen.cc` 中的 `ResolveCompletionVisibleDelayLocked()`。显式覆盖优先于自动推导。

## 5. 消息分层与完成语义

TEN 必须区分算法级消息和网络级分段。

### 5.1 AlgorithmMessage

`traffic.csv` 的一行是一个 `AlgorithmMessage`。它保留 AllReduce 算法的真实阶段语义，不能因为网络分段而改变
`phaseId` 或 `dependOnPhases`。

### 5.2 TenSegment

一个算法消息可以进一步划分为多个 `TenSegment`：

$$
S_m = \sum_{k=0}^{K_m-1} s_{m,k}
$$

给定网络分段大小 `Q`：

$$
K_m=\left\lceil\frac{S_m}{Q}\right\rceil
$$

最后一个 segment 可以小于 `Q`。如果配置 `segment_size = none`，则整条算法消息作为一个 segment。

分段只决定正向数据传输的调度粒度。全部数据 segment 到达仅表示 payload 完成：

$$
T_{\text{payload}}(m)
=
\max_k T_{\text{data-arrival}}(m,k)
$$

它不再直接表示任务完成。对于 `URMA_WRITE`，后续还必须调度 transaction ACK 返回源端并加入 visibility delay。

### 5.3 为什么需要网络分段

网络分段用于表示：

- 多跳链路之间的流水传输；
- 多条消息在共享链路上的交错调度；
- 大消息不会必然以一个不可抢占单元长期独占链路；
- 离散时间片对流体共享的近似。

例如，`1 GB` 消息经过两条串联的 `100 GB/s` 链路，忽略传播和节点时延：

- 不切分并采用整消息存储转发，耗时为 `20 ms`；
- 切成 `K` 段后，流水完成时间为：

$$
T_K=10\left(1+\frac{1}{K}\right)\text{ ms}
$$

当 `K` 增大时趋近 `10 ms`。因此分段大小是模型参数，不是 AllReduce 算法参数。

当前实现默认使用 `4 KiB`，并允许通过 `--segment-size` 配置或使用 `none` 关闭分段。阶段 C 使用
`128 KiB、64 KiB、4 KiB、2 KiB` 等粒度执行
收敛测试；只有误差证据表明需要时，后续版本才引入实际 packet/MTU 粒度。

### 5.4 第一版 transaction ACK

第一版固定使用 `rtp-aggregate-final-ack`：最后一个数据 segment 到达后生成一个反向 ACK，ACK 返回源端时产生
`TRANSPORT_COMPLETE`。第一版没有 `ack_mode` 分支，也不解析逐 TA ACK 状态。

`aggregate-final-ack` 是 TEN 为降低事件数量引入的模型对象，不是 UB 协议中独立存在的“聚合 ACK 报文”。它保留完成
确认的反向传播、排队和链路占用，但不表示全部 TAACK 形成的反向控制流量。

UB 的 RTP WQE 完成条件由 `src/unified-bus/model/protocol/ub-function.cc` 中的 `UbJetty::IsWqeCompleted()` 判断；只有
发送未确认序号越过该 WQE 的最后一个 TA 分段，WQE 才完成。聚合模式是对这一完成边界的近似，不改变该事实。

TEN 的网络调度 segment 大小 `Q` 与 UB 的 TA/MTU 分段不是同一个概念，第一版不尝试建立两者的映射。

### 5.5 第一版粗粒度 wire size

RTP 的 transaction ACK 在 `UbWqeSegment` 中使用 `1 Byte` 非零 carrier，使现有 TP 调度器实际发送一个响应包。
该数值不是链路报文大小，也不是可配置的 RTP ACK 参数。第一版将当前 RTP ACK 的总 packet 大小固定为 `79 Bytes`：

```text
carrier                         1 Byte
UbMAExtTah                     16 Bytes
UbTransactionHeader            8 Bytes
UbTransportHeader             16 Bytes
UDP                             8 Bytes
IPv4                           20 Bytes
UbIpBasedNetworkHeader         6 Bytes
UbDatalinkPacketHeader         4 Bytes
---------------------------------------
RTP transaction ACK           79 Bytes
```

```text
data_wire_size_model = payload-only
data_segment_wire_bytes = data_segment_payload_bytes
ack_wire_size_model = fixed-rtp-79B
ack_wire_bytes = 79
```

第一版不按 `UB_MTU_BYTE` 拆包，不计算数据 packet header。链路串行化对数据使用 segment payload bytes，对 ACK 使用固定
`79 Bytes`。这是一项显式粗粒度假设，不得标记为 `ub-encoded` 或“精确 wire size”。

代码依据分别为：`src/unified-bus/model/protocol/ub-transaction.cc` 中的 `response->SetSize(1)`、
`src/unified-bus/model/protocol/ub-transport.cc` 中的 `GenDataPacket()`、
`src/unified-bus/model/ub-port.cc` 中基于 `packet->GetSize()` 的发送时间。

### 5.6 后续协议精度升级

以下能力不属于第一版：

- 按 `UB_MTU_BYTE` 拆包和逐 packet 数据 header 计费；
- `per-ta-ack` 及 TA ACK 窗口完成条件；
- CTP、CTP `24 Bytes` TAACK 和 `ExperimentTaAckPacketBytes` 填充；
- packet 级 ACK、CNP 和其他控制流量。

这些能力只有在阶段 C 的误差分类表明对应机制是主要误差来源时才进入实现。

## 6. 核心数据结构

下面的数据结构是逻辑定义，具体实现可以使用 Python `dataclass`、字典、堆和双端队列。

### 6.1 `LinkResource`

```text
LinkResource
  link_id
  src_node_id
  src_port_id
  dst_node_id
  dst_port_id
  bandwidth_bytes_per_second
  propagation_delay_ns
  next_available_ns
  waiting_requests
  transmitted_bytes
  busy_time_ns
  data_transmitted_bytes
  ack_transmitted_bytes
  data_busy_time_ns
  ack_busy_time_ns
  first_use_ns
  last_use_ns
  max_queue_depth
```

一个 `LinkResource` 代表一个有向发送资源。多条输入链路汇聚到一条 `100 GB/s` 输出链路时，该输出资源的物理带宽
仍然是 `100 GB/s`，而不是预先改成 `50 GB/s`。两个流各自得到约 `50 GB/s`，是调度后形成的长期有效速率。

### 6.2 `AlgorithmMessage`

```text
AlgorithmMessage
  task_id
  source_node_id
  source_port_id             # 端点解析后填充
  destination_node_id
  destination_port_id        # 端点解析后填充
  payload_bytes
  op_type
  priority
  delay_ns
  phase_id
  dependency_phase_ids
  forward_route_link_ids
  reverse_route_link_ids
  data_segment_ids
  ack_segment_id
  start_ns
  payload_complete_ns
  ack_ready_ns
  transport_complete_ns
  visibility_delay_ns
  completion_visible_ns
  remaining_data_segment_count
  state
```

### 6.3 `EndpointConnection` 与 `RouteFlow`

```text
EndpointConnection
  source_node_id
  source_port_id
  destination_node_id
  destination_port_id
  metric

RouteFlow
  task_id
  source_node_id
  source_port_id
  destination_node_id
  destination_port_id
  priority
  direction                  # FORWARD / REVERSE
```

`EndpointConnection` 表示 TP 使用的一对端点接口；`RouteFlow` 表示一次正向数据或反向 ACK 的路由查询输入。
`destination_port_id` 在整条逐跳路径上保持不变。`source_port_id` 既用于构造与 UB 一致的端点身份和 HASH 输入，也表示 TP
注册的源输出端口，因此强制决定该 flow 的第一跳；离开源端点后，中间节点的输出端口才由路由选择器决定。

### 6.4 `TenSegment`

```text
TenSegment
  segment_id
  task_id
  segment_index
  segment_kind              # DATA / TRANSACTION_ACK
  direction                 # FORWARD / REVERSE
  payload_bytes
  wire_bytes
  route_link_ids
  next_hop_index
  ready_ns
  source_release_ns
  destination_arrival_ns
  state
```

`payload_bytes` 是该调度 segment 承载的算法数据，`wire_bytes` 是链路用于计算串行化和占用的字节数。第一版数据 segment
取 `wire_bytes = payload_bytes`，ACK segment 固定取 `wire_bytes = 79`。第一版没有 packet header 展开。

### 6.5 `PhaseState`

```text
PhaseState
  phase_id
  dependency_phase_ids
  successor_phase_ids
  task_ids
  remaining_task_count
  unlock_ns
  completion_visible_ns
  state
```

### 6.6 `HopRequest`

```text
HopRequest
  segment_id
  link_id
  hop_index
  ready_ns
  priority
  enqueue_sequence
```

### 6.7 隐式稀疏时间状态

第一版不按每个纳秒建立矩阵，也不持久化完整 `TenEdge`。时间展开由事件队列中的 `(timestamp_ns, event_type, object_id)` 和
`LinkResource.next_available_ns` 隐式表示。每次调度直接累计 task/link 统计；不保存 predecessor，不重建关键路径和甘特图。

完整 `WAIT / TRANSMIT / PROCESS / DEPENDENCY` 边记录属于后续诊断能力。

### 6.8 固定 RTP 粗粒度常量

```text
data_wire_size_model = payload-only
ACK_WIRE_BYTES = 79
ACK_GENERATION_DELAY_NS = 0
```

当前实现没有单独的 `CoarseRtpProfile` 对象。固定 ACK 大小和生成延迟由模块级常量定义；V2 summary 输出
`ack_model` 和 `ack_wire_bytes`，生成延迟 `0 ns` 属于该模型标签定义的一部分。

### 6.9 任务内 ACK 状态

```text
AlgorithmMessage
  ack_segment_id
  ack_ready_ns
  transport_complete_ns
```

当前实现没有独立的 `AckState`。每个任务最多生成一个聚合 ACK；ACK segment 最终到达时直接生成
`TRANSPORT_COMPLETE`。

## 7. 路由解析

### 7.1 先解析端点连接

`traffic.csv` 没有端口和 TPN 字段，不能直接开始逐跳查询。当前成功计算路径先读取 `transport_channel.csv`，再对每个任务按
`(source_node, destination_node, priority)` 查找唯一的 `TransportConnection`：

1. 根据任务方向确定 `source_port_id/source_tpn` 与 `destination_port_id/destination_tpn`；
2. 零匹配返回 `MissingExplicitTransportError`；
3. 多匹配返回 `AmbiguousExplicitTransportError`，不按 metric 或行号静默选一个；
4. 强制使用 `source_port_id` 对应的物理有向链路作为第一跳；
5. 使用固定 `destination_port_id` 恢复中间路径，并验证最后一跳进入该端口。

代码仍保留无 `transport_channel.csv` 时从路由表枚举 endpoint 的分支，但当前固定 `ub-sp-rr` 在此前需要注册本地 TPN 槽，因此
公开的 `calculate_ten()` 会对缺失 transport channel 的 case 返回 `SpRrConfigurationError`。第一版不允许通过“选择端口
`0`”“选择最小端口号”或随机选择来消除歧义。

正向端点连接确定后，反向聚合 ACK 使用交换后的同一对端点：

```text
DATA: (source_node, source_port) -> (destination_node, destination_port)
ACK:  (destination_node, destination_port) -> (source_node, source_port)
```

交换端点不等于倒置链路序列。DATA 第一跳固定使用 `source_port`，ACK 第一跳固定使用交换后的原
`destination_port`；两者离开各自源端点后的中间路径仍须独立解析。

### 7.2 固定单路径

源端点不调用 `select_intermediate_out_port()`。TP 已经注册到 `source_port_id`，因此第一跳直接映射
`(source_node_id, source_port_id)` 对应的有向 `LinkResource`。从第一跳到达的节点开始，才按路由表逐跳解析到目的节点。

这一约束与当前 ns-3-ub 实现一致：`TpConnectionManager::ReserveNewTpConnections()` 将选定的源端口保存为
`Connection.port1`，`UbController::CreateTp()` 再以该 `sport` 调用 `RegisterTpWithAllocator()`；因此 TP 从端点发送时已经绑定到
这个本地输出端口。ACK 方向则由接收端使用交换后的端点连接创建本地 TP，并通过它自己的 `m_sport` 触发发送，所以 ACK 第一跳
必须固定使用正向连接的 `destination_port_id`。只有报文到达后续转发节点时，`UbSwitch::ForwardDataPacket()` 才执行逐跳路由选择。
对应实现分别位于 `src/unified-bus/model/ub-tp-connection-manager.cc`、`src/unified-bus/model/ub-controller.cc`、
`src/unified-bus/model/protocol/ub-transport.cc` 和 `src/unified-bus/model/ub-switch.cc`。

每条任务必须分别解析：

```text
source -> destination    正向数据路径
destination -> source    反向 transaction ACK 路径
```

反向路径不能通过倒置正向 `route_link_ids` 得到，因为路由表、可用端口和 HASH 结果都可能不对称。正向和反向路径分别查询
自己的最终 `destination_port_id`，并在各自全部中间跳上保持该值不变。每次中间节点查询还必须携带上一条链路到达的
`incoming_port_id`。

### 7.3 HASH 多路径

当 `RoutingAlgorithm = HASH` 且存在多个候选出端口时，必须复现
`src/unified-bus/model/protocol/ub-routing-process.cc` 中当前构建版本的哈希输入、候选端口顺序和取模规则。

HASH 只用于中间转发节点，不得重新选择 TP 已绑定的源端口。中间节点的 `incoming_port_id` 必须等于上一条
`LinkResource.dst_port_id`；候选过滤应与 `GetShortestCandidates()` / `GetNonShortestCandidates()` 一致，先排除入端口，再执行
HASH。

不能假设 ECMP 候选端口一定均匀分流。同步 AllReduce 流可能因为哈希键相似而集中到同一端口。

如果精确哈希还需要 transport port、entity、priority 或其他 flow key，而 case 输入不足以恢复这些字段，应停止并报告
`unresolved-hash-input`，不能自动使用随机或轮询路径代替。

### 7.4 多 TP、Packet Spray 与自适应路由

第一版不支持 `ns3::UbApp::EnableMultiPath=true`、
`ns3::UbTransportChannel::UsePacketSpray=true` 或
`ns3::UbRoutingProcess::RoutingAlgorithm=ADAPTIVE`。三者分别改变任务绑定的 TP 数量、路径选择粒度和候选端口选择规则，必须使用
不同错误码报告，不能统一降级成固定路径。

后续支持 Packet Spray 时，路由可以从“每个消息一条路径”扩展为“每个 segment 逐跳选择路径”；支持多 TP 时还需增加任务到
多个 `EndpointConnection` 的绑定和选择状态。两项能力都必须与模拟器算法一致。

## 8. 时间模型

对大小为 `w` Byte、带宽为 `B` Byte/s 的一次有向链路传输：

$$
T_{\text{serialize}}
=
\frac{w}{B}
$$

实现时统一换算为整数纳秒，并使用向上取整，避免产生物理上过快的传输：

$$
T_{\text{serialize,ns}}
=
\left\lceil\frac{10^9w}{B}\right\rceil
$$

一个 segment 在某跳上的调度时间为：

$$
t_{\text{start}}
=
\max(t_{\text{ready}},t_{\text{link-free}})
$$

$$
t_{\text{tx-end}}
=
t_{\text{start}}+T_{\text{serialize}}
$$

$$
t_{\text{arrival}}
=
t_{\text{tx-end}}+T_{\text{propagation}}
$$

如果下一节点不是最终目的节点：

$$
t_{\text{next-ready}}
=
t_{\text{arrival}}
$$

第一版忽略 `forwardDelay` 和 `allocationDelay`。后续版本加入节点处理模型时，再在 `t_next-ready` 中增加这两项。

链路在 `t_tx-end` 时释放，而不是等到 `t_arrival` 才释放。传播中的数据不再占用发送端串行化资源。

如果 segment 在链路前等待，应记录：

$$
T_{\text{queue}}
=
t_{\text{start}}-t_{\text{ready}}
$$

### 8.1 数据、ACK 与可见完成时间

对任务 `m`，正向 payload 完成时间为：

$$
T_{\text{payload}}(m)
=
\max_k T_{\text{data-arrival}}(m,k)
$$

聚合 ACK 在 payload 完成后生成：

$$
T_{\text{ack-ready}}(m)
=
T_{\text{payload}}(m)
+D_{\text{ack-generation}}
$$

第一版没有可校验的独立 ACK 生成处理参数，因此取 `D_ack-generation = 0`；该固定假设由
`ack_model = rtp-aggregate-final-ack` 和本文共同定义，不单独写入 V2 summary。ACK
使用反向路由和普通 `LinkResource` 调度，因此它会与同方向数据和其他 ACK 竞争。ACK 到达源节点时：

$$
T_{\text{transport-complete}}(m)
=
T_{\text{ack-arrival}}(m)
$$

最后加入 dependency visibility delay：

$$
T_{\text{visible}}(m)
=
T_{\text{transport-complete}}(m)
+D_{\text{visibility}}
$$

### 8.2 第一版 wire size 规则

对数据 segment：

$$
w_{\text{data-wire}}=w_{\text{payload}}
$$

对唯一的 RTP 聚合 ACK：

$$
w_{\text{ack-wire}}=79\text{ Bytes}
$$

第一版不展开 `4 KiB` packet，也不逐包增加数据 header。V2 summary 通过
`data_wire_size_model = payload-only` 表达这一边界，不再输出独立的 `data_protocol_headers_modeled` 字段。精确
`ub-encoded` 计费和 packet 级交错属于后续升级，不能与第一版使用相同模型标签。

## 9. phase DAG

初始化时对全部 `phaseId` 构造有向无环图，并执行：

- 依赖 phase 存在性检查；
- 自依赖检查；
- 环路检查；
- 同一 phase 内 `dependOnPhases` 一致性检查；
- 空 phase 和零字节任务处理检查。

根 phase 在模型起点解锁。任务实际可用时间为：

$$
t_{\text{task-ready}}
=
t_{\text{phase-unlock}}+t_{\text{delay}}
$$

phase 完成时间为：

$$
T_{\text{phase}}
=
\max_{m\in\text{phase}}T_{\text{visible}}(m)
$$

只有当一个 phase 的全部任务完成均已可见，并且所有前驱 phase 都完成后，后继 phase 才能解锁。这样 Ring、RHD、NHR 和 FullMesh 的阶段关系均由
`traffic.csv` 统一驱动，TEN 内核不需要针对五种算法写五套公式。

多个互不依赖的通信域会自然并发运行，整个 case 的完成时间取最晚完成域，而不是把各域时间相加。

## 10. 链路仲裁与带宽共享

TEN 使用离散链路占用模拟带宽共享，而不是直接把链路容量平均除给流。

当前实现固定使用 `ub-sp-rr`，对应每个有向输出链路上的严格优先级加同优先级轮询：

1. 每个 priority 下维护按 `ingress_queue_slot` 划分的 FIFO 子队列；
2. `priority` 数值更小的非空优先级先服务；
3. 同一 priority 内从 RR cursor 开始扫描所有槽，选择第一个非空槽；
4. 从该槽弹出一个 segment 后，cursor 移到下一槽；
5. 每次只服务一个 TEN segment，串行化结束后重新仲裁；
6. 物理入端口槽编号为 `0..portNum-1`，本地 TP 槽按 `transport_channel.csv` 行顺序追加。

首跳 DATA 使用任务的 `source_tpn` 对应本地 TP 槽，首跳 ACK 使用 `destination_tpn` 对应本地 TP 槽；中间跳使用上一条链路的
`dst_port_id` 作为当前交换机的物理 ingress 槽。每个 priority 第一次服务时，cursor 初始化为：

```text
(src_node_id + src_port_id) % ingress_queue_slot_count
```

因此当前公开计算路径要求存在 `transport_channel.csv`，以便确定本地 TP 槽及其注册顺序；缺失时返回
`sp-rr-configuration-error`。优先级只影响仲裁，不改变物理带宽或路由。

对于共享同一条 `100 GB/s` 输出链路的多条流，合计发送速率不会超过 `100 GB/s`。模型通过 segment 级 SP/RR 决定服务
顺序，不静态地把带宽平均分配给流。

## 11. 基于离散事件的 TEN 调度流程

### 11.1 事件类型

```text
SEGMENT_ARRIVE = 0
PAYLOAD_COMPLETE = 1
ACK_READY = 2
TRANSPORT_COMPLETE = 3
TASK_VISIBLE = 4
PHASE_COMPLETE = 5
PHASE_UNLOCK = 6
SEGMENT_READY = 7
LINK_AVAILABLE = 8
```

事件队列使用按 `(timestamp_ns, event_order, sequence)` 排序的最小堆。

同一时间戳先统一处理状态变化，再执行链路仲裁。当前 `EventType(IntEnum)` 的固定顺序为：

1. `SEGMENT_ARRIVE`；
2. `PAYLOAD_COMPLETE`；
3. `ACK_READY`；
4. `TRANSPORT_COMPLETE`；
5. `TASK_VISIBLE`；
6. `PHASE_COMPLETE`；
7. `PHASE_UNLOCK`；
8. `SEGMENT_READY`；
9. `LINK_AVAILABLE`；
10. 对所有受影响链路统一仲裁。

这样可以避免 Python 容器遍历顺序改变同时到达任务的结果。

### 11.2 主流程伪代码

```text
case = load_case_files()
configuration = validate_path_configuration()
visibility = resolve_dependency_visibility_delay()
links = build_directed_link_resources()
configure_ub_sp_rr_links()
phases = build_phase_dag()
resolve_all_task_routes()
segments = split_tasks_into_segments()

for each root phase:
    push PHASE_UNLOCK at 0 ns

while event_queue is not empty:
    t = event_queue.min_timestamp
    affected_links = empty set

    while queue head timestamp == t:
        event = pop event ordered by (timestamp, EventType, sequence)
        dispatch event handler
        collect links affected by SEGMENT_READY or LINK_AVAILABLE

    for each affected link in stable link_id order:
        if link is free and has ready requests:
            request = link.dequeue_request(ub-sp-rr)
            start = max(t, request.ready_ns, link.next_available_ns)
            tx_end = start + serialization_time(request.segment, link)
            arrival = tx_end + link.propagation_delay

            accumulate task waiting and transmission counters
            update link aggregate counters and next_available_ns

            push LINK_AVAILABLE at tx_end
            push SEGMENT_ARRIVE at arrival

T_TEN = latest_transport_complete - earliest_task_start
T_TEN_visible = latest_task_visible - earliest_task_start
summary = build_summary()
write_output_artifacts()
```

### 11.3 到达处理

当 `SEGMENT_ARRIVE` 发生时：

- 如果是 `DATA` 且已到达最终目的节点，记录 `destination_arrival_ns`；
- 否则增加 `next_hop_index`；
- 在同一到达时刻生成下一跳 `SEGMENT_READY`；
- 如果任务的全部 `DATA` segment 到达，生成 `PAYLOAD_COMPLETE`；
- `PAYLOAD_COMPLETE` 生成反向 transaction ACK，并在 `ACK_READY` 后进入链路队列；
- 如果 ACK 到达源节点，生成 `TRANSPORT_COMPLETE`；
- `TRANSPORT_COMPLETE` 在 `visibility_delay_ns` 后生成 `TASK_VISIBLE`；
- 只有 phase 中全部任务均 `TASK_VISIBLE`，才生成 `PHASE_COMPLETE`。

### 11.4 当前代码调用链

当前单文件实现位于 `.codex/skills/openusim-theory-validate/scripts/ten_validate.py`。入口、输入解析、模型构造、调度和产物输出
的实际调用关系为：

```text
main()
  +-- run()
        +-- parse_args()
        +-- calculate_ten()
        |     +-- load_case_files()
        |     |     +-- load_nodes()
        |     |     +-- load_physical_links()
        |     |     +-- load_route_table()
        |     |     +-- load_tasks()
        |     |     +-- load_network_attributes()
        |     |     +-- load_transport_channels()        # 文件存在时
        |     |     +-- read experiment-spec.md          # 文件存在时
        |     +-- validate_path_configuration()
        |     +-- resolve_dependency_visibility_delay()
        |     +-- build_directed_link_resources()
        |     +-- configure_ub_sp_rr_links()
        |     +-- build_phase_dag()
        |     +-- resolve_all_task_routes()
        |     +-- split_tasks_into_segments()
        |     +-- TenScheduler(...).run()
        |     +-- build_summary()
        +-- write_output_artifacts()
              +-- write_json()
              +-- write_task_stats()
              +-- write_link_stats()
```

`calculate_ten()` 的当前实现流程可以概括为：

```python
def calculate_ten(case_dir, *, segment_size_bytes=4096,
                  dependency_visibility_delay_ns=None,
                  runtime_mode="auto",
                  arbitration_policy="ub-sp-rr"):
    case = load_case_files(case_dir)
    configuration = validate_path_configuration(case.network_attributes)
    visibility = resolve_dependency_visibility_delay(
        case, dependency_visibility_delay_ns, runtime_mode
    )
    links = build_directed_link_resources(case)
    configure_ub_sp_rr_links(case, links)
    phases = build_phase_dag(case.tasks)
    resolve_all_task_routes(case, links, configuration)
    segments = split_tasks_into_segments(case.tasks, segment_size_bytes)

    result = TenScheduler(
        links=links.by_id,
        tasks=case.tasks,
        phases=phases,
        segments=segments,
        visibility_delay_ns=visibility.delay_ns,
        arbitration_policy=arbitration_policy,
    ).run()

    summary = build_summary(
        case, configuration, visibility,
        segment_size_bytes, arbitration_policy, result
    )
    return summary, result
```

当前协议轮廓由固定常量和成功前的配置校验共同限定：

```text
DEFAULT_SEGMENT_SIZE_BYTES = 4 * 1024
ACK_WIRE_BYTES = 79
ACK_GENERATION_DELAY_NS = 0
DEFAULT_ARBITRATION = ub-sp-rr
```

CLI 不允许切换 ACK 模型或仲裁策略；`calculate_ten()` 保留 `arbitration_policy` 参数只用于内部调用和测试，并且当前唯一合法值
是 `ub-sp-rr`。

### 11.5 输入加载与单位归一化

`load_case_files()` 只负责解析，不执行调度：

```python
def load_case_files(case_dir: Path) -> TenCase:
    nodes = load_nodes(case_dir / "node.csv")
    transport_path = case_dir / "transport_channel.csv"
    spec_path = case_dir / "experiment-spec.md"
    return TenCase(
        case_dir=case_dir,
        nodes=nodes,
        physical_links=load_physical_links(case_dir / "topology.csv", nodes),
        route_table=load_route_table(case_dir / "routing_table.csv"),
        tasks=load_tasks(case_dir / "traffic.csv", nodes),
        network_attributes=load_network_attributes(case_dir / "network_attribute.txt"),
        transport_channels=(
            load_transport_channels(transport_path, nodes)
            if transport_path.is_file() else None
        ),
        experiment_spec_text=(
            spec_path.read_text(encoding="utf-8", errors="ignore")
            if spec_path.is_file() else ""
        ),
    )
```

`load_network_attributes()` 必须保留记录类型、完整键、原始值和行号，并在各自作用域内按文件顺序让后一次赋值覆盖前一次
赋值：

```python
@dataclass(frozen=True)
class NetworkAttributeRecord:
    kind: str
    name: str
    raw_value: str
    line_number: int


@dataclass
class NetworkAttributes:
    path: Path
    defaults_by_qualified_name: dict[str, str]
    globals_by_name: dict[str, str]
    records: list[NetworkAttributeRecord]
    default_line_numbers: dict[str, int]
    global_line_numbers: dict[str, int]


def load_network_attributes(path: Path) -> NetworkAttributes:
    defaults = {}
    globals_ = {}
    default_lines = {}
    global_lines = {}
    records = []

    for line_number, line in enumerate(
        path.read_text(encoding="utf-8-sig").splitlines(),
        start=1,
    ):
        tokens = shlex.split(line, comments=True)
        if not tokens:
            continue

        if len(tokens) != 3:
            raise TenInputError(
                path,
                line_number,
                "expected: <default|global> <name> <value>",
            )

        kind, name, raw_value = tokens

        if kind == "default":
            if not name.startswith("ns3::"):
                raise TenInputError(
                    path,
                    line_number,
                    "default attribute must use a qualified ns3 name",
                )
            defaults[name] = raw_value
            default_lines[name] = line_number
        elif kind == "global":
            globals_[name] = raw_value
            global_lines[name] = line_number
        else:
            raise TenInputError(
                path,
                line_number,
                f"unsupported network attribute directive: {kind}",
            )

        records.append(
            NetworkAttributeRecord(
                kind=kind,
                name=name,
                raw_value=raw_value,
                line_number=line_number,
            )
        )

    return NetworkAttributes(
        path=path,
        defaults_by_qualified_name=defaults,
        globals_by_name=globals_,
        records=records,
        default_line_numbers=default_lines,
        global_line_numbers=global_lines,
    )
```

当前实现只通过以下接口消费 path 校验所需的 `default` 属性，并在返回值或错误中保留来源：

```text
get_default(qualified_name)
get_default_bool(qualified_name)
get_default_enum(qualified_name)
```

禁止提供模糊的 `get_bool()` / `get_enum()`，也禁止建立仅以 `UsePacketSpray` 等短名为键的字典。合法但 V1 暂未消费的
`global` 记录保留在 `globals_by_name` 和 `records` 中，可供协议配置判断或后续诊断使用；它们不展开写入 V2 summary。

所有外部单位都应在解析阶段归一化：

```text
带宽 -> Byte/s
时间 -> ns
数据量 -> Byte
节点、端口、task、phase -> int
依赖列表 -> tuple[int, ...]
```

任务表头在解析时统一：

```python
def normalize_task_endpoints(
    row: dict[str, str], path: Path, line_number: int
) -> tuple[int, int]:
    source = row.get("sourceNodeId")
    if source in (None, ""):
        source = row.get("sourceNode")
    destination = row.get("destNodeId")
    if destination in (None, ""):
        destination = row.get("destNode")

    if source in (None, "") or destination in (None, ""):
        raise TenInputError(
            path, line_number, "missing source/destination node column"
        )

    try:
        return int(source), int(destination)
    except ValueError as error:
        raise TenInputError(
            path, line_number, "source/destination nodes must be integers"
        ) from error
```

当前没有独立的 `validate_case()` 总入口。节点、链路、路由、任务和 transport channel 的结构约束由各 `load_*()` 函数在解析时
检查；路径能力边界集中由 `validate_path_configuration()` 检查；SP/RR 的本地 TP 槽约束由
`configure_ub_sp_rr_links()` 检查。实际校验顺序为：

```text
load_case_files
  -> validate_path_configuration
  -> resolve_dependency_visibility_delay
  -> build_directed_link_resources
  -> configure_ub_sp_rr_links
  -> build_phase_dag
  -> resolve_all_task_routes
```

transport 和路径校验由一个 `validate_path_configuration()` 完成。它读取完全限定属性名并返回包含最终值和来源的
`PathConfiguration`：

```text
TransportMode                         必须为 RTP
EnableMultiPath                       必须为 false
UbTransportChannel::UsePacketSpray    必须为 false
RoutingAlgorithm                      必须为 HASH
UbTransportChannel::UseShortestPaths  必须为 true
UbApp::UseShortestPaths               允许 true/false，用于无显式 TP 时的端点候选过滤
```

该函数只消费 `defaults_by_qualified_name` 中所需的 qualified default 属性，有意不读取任何 `global`，也不读取
`UbLdstApi`、`UbFault` 或 `UbApp` 上的 Packet Spray 同名属性。配置失败信息必须包含完整属性名、实际值和来源，便于判断是
case 文件、运行命令还是源码默认值导致的结果。

输入错误必须包含文件名、CSV 行号和具体字段，不能在调度过程中才表现为普通 `KeyError`。

### 11.6 构造有向链路资源

`topology.csv` 的每一行展开为两个 `LinkResource`：

```python
def build_directed_link_resources(case: TenCase) -> LinkIndexes:
    by_id = {}
    by_output_port = {}
    next_link_id = 0
    for physical in case.physical_links:
        for src_node, src_port, dst_node, dst_port in (
            (physical.node1, physical.port1, physical.node2, physical.port2),
            (physical.node2, physical.port2, physical.node1, physical.port1),
        ):
            key = (src_node, src_port)
            if key in by_output_port:
                raise TenInputError(
                    case.case_dir / "topology.csv",
                    physical.row_number,
                    f"duplicate directed output port {key}",
                )
            resource = LinkResource(
                link_id=next_link_id,
                src_node_id=src_node,
                src_port_id=src_port,
                dst_node_id=dst_node,
                dst_port_id=dst_port,
                bandwidth_bytes_per_second=(
                    physical.bandwidth_bytes_per_second
                ),
                propagation_delay_ns=physical.propagation_delay_ns,
                rr_voq_slot_count=case.nodes[src_node].port_count,
            )
            by_id[next_link_id] = resource
            by_output_port[key] = resource
            next_link_id += 1
    return LinkIndexes(by_id=by_id, by_output_port=by_output_port)
```

当前实现返回 `LinkIndexes`，只建立以下两个索引，避免路由和调度过程中扫描全部链路：

```text
(src_node, src_port) -> LinkResource
link_id -> LinkResource
```

每个 `LinkResource` 的 `rr_voq_slot_count` 初始化为源节点 `portNum`。随后
`configure_ub_sp_rr_links()` 按 `transport_channel.csv` 行顺序，将连接两端的本地 TPN 注册到对应输出链路的追加槽中。
若文件缺失、TPN 重复或端口不是物理输出端口，计算在调度前失败。

每个有向资源独立维护 `next_available_ns`、SP/RR 子队列和 cursor，所以相反方向可以同时传输。

### 11.7 构造 phase DAG

首先按 `phaseId` 聚合任务：

```python
def build_phase_dag(
    tasks: dict[int, AlgorithmMessage],
) -> dict[int, PhaseState]:
    task_ids_by_phase = {}
    dependencies_by_phase = {}
    for task in tasks.values():
        task_ids_by_phase.setdefault(task.phase_id, []).append(task.task_id)
        previous = dependencies_by_phase.setdefault(
            task.phase_id, task.dependency_phase_ids
        )
        if previous != task.dependency_phase_ids:
            raise TenError("phase has inconsistent dependencies")

    # 当前函数随后内联校验缺失依赖、构造 successors，
    # 并使用 Kahn 拓扑排序确认所有 phase 均可访问。
    successors = {phase_id: [] for phase_id in task_ids_by_phase}
    # ...内联校验与拓扑排序，失败时抛出 invalid-phase-dag...

    return {
        phase_id: PhaseState(
            phase_id=phase_id,
            task_ids=tuple(sorted(task_ids_by_phase[phase_id])),
            dependency_phase_ids=dependencies_by_phase[phase_id],
            successor_phase_ids=tuple(sorted(successors[phase_id])),
            remaining_dependency_count=len(dependencies_by_phase[phase_id]),
            remaining_task_count=len(task_ids_by_phase[phase_id]),
        )
        for phase_id in task_ids_by_phase
    }
```

根 phase 的判定为：

```python
root_phases = [
    phase
    for phase in phases.values()
    if phase.remaining_dependency_count == 0
]
```

对于多个相互独立的通信域，会存在多个根 phase。它们在相同模型起点解锁，由网络资源竞争自然决定是否能够真正并行。

### 11.8 为每条任务恢复确定路径

先定义携带完整端点的 flow。这里的端口是 TP 端点身份，不是每一跳动态变化的端口：

```python
@dataclass(frozen=True)
class RouteFlow:
    task_id: int
    source_node_id: int
    source_port_id: int
    destination_node_id: int
    destination_port_id: int
    priority: int
    direction: Direction
```

当前 `resolve_route()` 固定使用源端 TP 端口作为第一跳，只在中间节点执行精确 HASH：

```python
def resolve_route(
    flow: RouteFlow,
    route_table: RouteTable,
    links: LinkIndexes,
) -> tuple[int, ...]:
    # TP 已经绑定到 source_port_id，端点第一跳不执行 HASH。
    first_link = links.by_output_port.get(
        (flow.source_node_id, flow.source_port_id)
    )
    if first_link is None:
        raise InvalidRoutePortError(
            flow.source_node_id,
            flow.source_port_id,
        )

    route_link_ids = [first_link.link_id]
    visited_nodes = {flow.source_node_id}
    current_node = first_link.dst_node_id
    incoming_port_id = first_link.dst_port_id

    while current_node != flow.destination_node_id:
        if current_node in visited_nodes:
            raise RouteLoopError(flow.task_id, current_node)
        visited_nodes.add(current_node)

        candidates = route_table.lookup(
            current_node,
            flow.destination_node_id,
            flow.destination_port_id,
        )
        out_port = select_intermediate_out_port(
            flow,
            current_node,
            incoming_port_id,
            candidates,
        )
        link = links.by_output_port.get((current_node, out_port))
        if link is None:
            raise InvalidRoutePortError(current_node, out_port)

        route_link_ids.append(link.link_id)
        current_node = link.dst_node_id
        incoming_port_id = link.dst_port_id

    last_link = links.by_id[route_link_ids[-1]]
    if last_link.dst_port_id != flow.destination_port_id:
        raise InvalidRoutePortError(
            flow.destination_node_id,
            flow.destination_port_id,
        )

    return tuple(route_link_ids)
```

端点解析分为两条路径。若存在 `transport_channel.csv`，`build_explicit_endpoint()` 必须按
`(sourceNodeId, destNodeId, priority)` 找到唯一连接，并把两端 port 和 TPN 写入任务；零匹配返回
`missing-explicit-transport`，多匹配返回 `ambiguous-explicit-transport`。仅在没有该文件时，才从路由表构造候选：

```python
def build_endpoint_candidates(
    task: AlgorithmMessage,
    case: TenCase,
    app_use_shortest_paths: bool,
) -> list[EndpointConnection]:
    candidates = []

    for destination_port_id in range(case.nodes[task.destination_node_id].port_count):
        source_entries = case.route_table.lookup(
            task.source_node_id,
            task.destination_node_id,
            destination_port_id,
        )
        minimum = min((entry.metric for entry in source_entries), default=None)
        shortest = [entry for entry in source_entries if entry.metric == minimum]
        other = [entry for entry in source_entries if entry.metric != minimum]
        selected = shortest if app_use_shortest_paths or not other else other
        for entry in selected:
            candidates.append(
                EndpointConnection(
                    source_node_id=task.source_node_id,
                    source_port_id=entry.out_port,
                    destination_node_id=task.destination_node_id,
                    destination_port_id=destination_port_id,
                    metric=entry.metric,
                )
            )

    unique = {}
    for endpoint in candidates:
        key = (
            endpoint.source_node_id,
            endpoint.source_port_id,
            endpoint.destination_node_id,
            endpoint.destination_port_id,
        )
        previous = unique.get(key)
        if previous is None or endpoint.metric < previous.metric:
            unique[key] = endpoint
    return list(unique.values())
```

`resolve_task_routes()` 负责过滤候选、恢复正向路径和构造反向 ACK flow：

```python
def resolve_task_routes(
    task: AlgorithmMessage,
    case: TenCase,
    links: LinkIndexes,
    configuration: PathConfiguration,
) -> None:
    resolved = []

    endpoints = (
        [build_explicit_endpoint(task, case)]
        if case.transport_channels is not None
        else build_endpoint_candidates(
            task, case, configuration.app_use_shortest_paths
        )
    )
    for endpoint in endpoints:
        flow = RouteFlow(
            task_id=task.task_id,
            source_node_id=endpoint.source_node_id,
            source_port_id=endpoint.source_port_id,
            destination_node_id=endpoint.destination_node_id,
            destination_port_id=endpoint.destination_port_id,
            priority=task.priority,
            direction=Direction.FORWARD,
        )
        try:
            route = resolve_route(flow, case.route_table, links)
        except RouteNotFoundError:
            continue
        resolved.append(ResolvedEndpointRoute(endpoint, route))

    deduplicated = {}
    for item in resolved:
        key = (
            item.endpoint.source_node_id,
            item.endpoint.source_port_id,
            item.endpoint.destination_node_id,
            item.endpoint.destination_port_id,
            item.route_link_ids,
        )
        deduplicated[key] = item
    resolved = list(deduplicated.values())
    if not resolved:
        raise RouteNotFoundError(task.task_id, task.source_node_id)
    if len(resolved) != 1:
        raise AmbiguousEndpointRouteError(task.task_id, resolved)

    forward = resolved[0]
    task.source_port_id = forward.endpoint.source_port_id
    task.destination_port_id = forward.endpoint.destination_port_id
    task.source_tpn = forward.endpoint.source_tpn
    task.destination_tpn = forward.endpoint.destination_tpn
    task.forward_route_link_ids = forward.route_link_ids

    ack_flow = RouteFlow(
        task_id=task.task_id,
        source_node_id=task.destination_node_id,
        source_port_id=task.destination_port_id,
        destination_node_id=task.source_node_id,
        destination_port_id=task.source_port_id,
        priority=task.priority,
        direction=Direction.REVERSE,
    )
    task.reverse_route_link_ids = resolve_route(
        ack_flow,
        case.route_table,
        links,
    )
```

`resolve_route()` 使用 `(source_node_id, source_port_id)` 唯一确定第一条链路，并使用 `link_by_id` 验证最终到达的节点和端口。
实际实现可以把这些索引封装进 `LinkIndexes`，但不能重新 HASH 第一跳，也不能省略最终端口检查。

FullMesh case 的节点 `1 -> 2` 应解析为：

```text
forward endpoint = (node 1, port 1) -> (node 2, port 1)
forward first hop = force (node 1, port 1) -> (node 2, port 1)
ACK endpoint = (node 2, port 1) -> (node 1, port 1)
ACK first hop = force (node 2, port 1) -> (node 1, port 1)
```

对每条任务按 `task_id` 顺序调用一次 `resolve_task_routes()`。直接相连时，DATA 和 ACK 都不会执行 HASH。存在中间节点时，
`select_intermediate_out_port()` 先保留最小 metric、排除实际 `incoming_port_id`，只有仍存在多个端口时才使用与 ns-3 对齐的
Murmur3 flow hash 取模。DATA 和 ACK 分别构造 flow key，反向 flow 使用交换后的端点端口。

`ns3::UbApp::UseShortestPaths` 只影响无显式 `transport_channel.csv` 时的端点候选；
`ns3::UbTransportChannel::UseShortestPaths` 当前必须为 `true`。实现没有 `RouteSelector` 策略对象，也不提供随机或 RR 路由替代
HASH。当前固定 `ub-sp-rr` 计算路径又要求显式 transport channel，因此正常成功 case 直接使用 CSV 中唯一的 endpoint。

路径应在调度前全部解析完成。这样，路由错误不会在部分调度完成后才出现，也便于确定性复现和错误诊断。

### 11.9 生成网络 segment

分段函数不理解 Ring 或 RHD，只处理 `traffic.csv` 给出的确切消息大小：

```python
def split_tasks_into_segments(tasks, segment_size_bytes):
    segments = {}
    next_segment_id = 0
    for task_id in sorted(tasks):
        task = tasks[task_id]
        remaining = task.payload_bytes
        segment_index = 0
        while remaining > 0:
            payload = (
                remaining if segment_size_bytes is None
                else min(remaining, segment_size_bytes)
            )
            segment = TenSegment(
                segment_id=next_segment_id,
                task_id=task.task_id,
                segment_kind=SegmentKind.DATA,
                payload_bytes=payload,
                wire_bytes=payload,
                route_link_ids=task.forward_route_link_ids,
                segment_index=segment_index,
            )
            segments[next_segment_id] = segment
            task.data_segment_ids.append(next_segment_id)
            next_segment_id += 1
            segment_index += 1
            remaining -= payload
        task.remaining_data_segment_count = len(task.data_segment_ids)
    return segments
```

第一版不进行 UB packet 映射，因此数据 `wire_bytes` 直接等于该 `TenSegment` 的 payload bytes。

聚合 ACK 在 `handle_payload_complete()` 中创建，因为其 ready 时间取决于最后一个数据 segment 的到达：

```python
ack = TenSegment(
    segment_id=self._next_segment_id,
    task_id=task.task_id,
    segment_kind=SegmentKind.TRANSACTION_ACK,
    payload_bytes=0,
    wire_bytes=ACK_WIRE_BYTES,
    route_link_ids=task.reverse_route_link_ids,
    segment_index=0,
)
```

ACK 的 `payload_bytes=0` 表示它不承载算法数据，固定 `wire_bytes=79` 参与链路串行化。ns-3 中的 `1 Byte` carrier 只用于
解释 `79 Bytes` 的来源，不作为第一版数据字段。

使用单调递增的全局 `segment_id`，并按稳定的 `task_id、segment_index` 顺序创建，可以保证同一输入在多次运行中产生相同的
事件和入队顺序。

### 11.10 事件对象与队列初始化

`HopRequest` 除稳定标识外还携带已经解析出的 SP/RR ingress 槽：

```python
@dataclass(order=True)
class HopRequest:
    priority: int
    ready_ns: int
    enqueue_sequence: int
    segment_id: int = field(compare=False)
    link_id: int = field(compare=False)
    hop_index: int = field(compare=False)
    ingress_queue_slot: int | None = field(default=None, compare=False)
```

链路不再把请求放入一个全局 `heapq`。`enqueue_request()` 将其放入
`rr_waiting_requests[priority][ingress_queue_slot]` 的 `deque`，`dequeue_request()` 先按 priority 严格选择，再按 cursor 在
ingress 槽间轮询。同一槽内保持 FIFO。

事件对象只把排序字段放入比较键：

```python
@dataclass(order=True)
class Event:
    timestamp_ns: int
    event_order: int
    sequence: int
    event_type: EventType = field(compare=False)
    object_id: int = field(compare=False)
```

`EventType` 本身是 `IntEnum`，其整数值就是同时间戳的处理优先级：

```python
class EventType(IntEnum):
    SEGMENT_ARRIVE = 0
    PAYLOAD_COMPLETE = 1
    ACK_READY = 2
    TRANSPORT_COMPLETE = 3
    TASK_VISIBLE = 4
    PHASE_COMPLETE = 5
    PHASE_UNLOCK = 6
    SEGMENT_READY = 7
    LINK_AVAILABLE = 8
```

调度器使用统一的事件插入函数：

```python
def push_event(self, timestamp_ns: int, event_type: EventType, object_id: int) -> None:
    heapq.heappush(
        self.event_queue,
        Event(
            timestamp_ns,
            int(event_type),
            self._event_sequence,
            event_type,
            object_id,
        ),
    )
    self._event_sequence += 1
```

初始化时只解锁根 phase：

```python
def initialize_event_queue(self) -> None:
    for phase in self.phases.values():
        if phase.remaining_dependency_count == 0:
            self.push_event(0, EventType.PHASE_UNLOCK, phase.phase_id)
```

### 11.11 phase 解锁与 segment 入队

phase 解锁后，任务的 `delay` 从解锁时刻开始计算：

```python
def handle_phase_unlock(self, event: Event) -> None:
    phase = self.phases[event.object_id]
    if phase.unlocked:
        raise TenInvariantError(f"phase {phase.phase_id} unlocked twice")
    phase.unlocked = True
    phase.unlock_ns = event.timestamp_ns

    for task_id in phase.task_ids:
        task = self.tasks[task_id]
        task.start_ns = event.timestamp_ns + task.delay_ns

        for segment_id in task.data_segment_ids:
            segment = self.segments[segment_id]
            segment.source_release_ns = task.start_ns
            self.push_event(
                task.start_ns,
                EventType.SEGMENT_READY,
                segment.segment_id,
            )
```

当 segment ready 时，它只进入当前下一跳的队列：

```python
def handle_segment_ready(self, event: Event, affected_links: set[int]) -> None:
    segment = self.segments[event.object_id]
    link_id = segment.route_link_ids[segment.next_hop_index]
    task = self.tasks[segment.task_id]

    request = HopRequest(
        priority=task.priority,
        ready_ns=event.timestamp_ns,
        enqueue_sequence=self._enqueue_sequence,
        segment_id=segment.segment_id,
        link_id=link_id,
        hop_index=segment.next_hop_index,
        ingress_queue_slot=self.resolve_ingress_queue_slot(
            segment, task, self.links[link_id]
        ),
    )

    self._enqueue_sequence += 1
    self.links[link_id].enqueue_request(request, self.arbitration_policy)
    segment.ready_ns = event.timestamp_ns
    segment.state = SegmentState.QUEUED
    affected_links.add(link_id)
```

`DATA` 和 `TRANSACTION_ACK` 都走同一个 `handle_segment_ready()`。ACK 继承原任务 priority；因此它与同一有向链路上的
数据和其他 ACK 进入相同的 SP/RR 结构。首跳使用本地 TPN 槽，后续跳使用实际物理入端口槽。

一个 segment 在任何时刻只能位于一个链路队列或一个传输事件中，不能同时请求多跳链路。

### 11.12 链路仲裁和传输事件生成

链路仲裁按第 10 节的 SP/RR 规则选择一个请求：

```python
def arbitrate_link(self, link_id: int, current_time_ns: int) -> None:
    link = self.links[link_id]

    if link.next_available_ns > current_time_ns:
        return
    if not link.has_waiting_request(self.arbitration_policy):
        return

    request = link.dequeue_request(self.arbitration_policy)
    segment = self.segments[request.segment_id]

    start_ns = max(
        current_time_ns,
        request.ready_ns,
        link.next_available_ns,
    )
    serialization_ns = ceil_fraction(
        Fraction(segment.wire_bytes * 1_000_000_000, 1)
        / link.bandwidth_bytes_per_second
    )
    tx_end_ns = start_ns + serialization_ns
    arrival_ns = tx_end_ns + link.propagation_delay_ns

    queueing_ns = start_ns - request.ready_ns
    task = self.tasks[segment.task_id]
    if segment.segment_kind == SegmentKind.DATA:
        task.forward_queueing_ns += queueing_ns
        task.forward_serialization_ns += serialization_ns
        task.forward_propagation_ns += link.propagation_delay_ns
    else:
        task.reverse_ack_queueing_ns += queueing_ns
        task.reverse_ack_serialization_ns += serialization_ns
        task.reverse_ack_propagation_ns += link.propagation_delay_ns

    link.next_available_ns = tx_end_ns
    link.transmitted_bytes += segment.wire_bytes
    link.busy_time_ns += serialization_ns
    if segment.segment_kind == SegmentKind.DATA:
        link.data_transmitted_bytes += segment.wire_bytes
        link.data_busy_time_ns += serialization_ns
    else:
        link.ack_transmitted_bytes += segment.wire_bytes
        link.ack_busy_time_ns += serialization_ns
    segment.state = SegmentState.IN_FLIGHT

    self.in_flight_hop_by_segment[segment.segment_id] = request.hop_index
    self.push_event(tx_end_ns, EventType.LINK_AVAILABLE, link.link_id)
    self.push_event(arrival_ns, EventType.SEGMENT_ARRIVE, segment.segment_id)
```

向上取整使用：

```python
def ceil_fraction(value: Fraction) -> int:
    return -(-value.numerator // value.denominator)
```

因此非零 segment 的串行化时间至少为 `1 ns`，不会因为整数截断而出现零耗时传输。

`LINK_AVAILABLE` 只表示发送端串行化资源释放。当前实现直接在 `TenScheduler.run()` 的同时间戳事件批处理中记录受影响链路：

```python
elif event.event_type == EventType.LINK_AVAILABLE:
    affected_links.add(event.object_id)
```

它不表示 segment 已经到达下一节点。到达由独立的 `SEGMENT_ARRIVE` 事件控制。

### 11.13 到达、ACK、可见完成和 phase 完成

到达处理函数需要验证 segment 当前跳数，防止重复到达事件破坏状态：

```python
def handle_segment_arrive(self, event: Event) -> None:
    segment = self.segments[event.object_id]
    hop_index = self.in_flight_hop_by_segment.pop(segment.segment_id, None)

    if hop_index is None or hop_index != segment.next_hop_index:
        raise TenInvariantError(
            f"segment {segment.segment_id} hop index mismatch"
        )

    is_last_hop = hop_index == len(segment.route_link_ids) - 1
    if is_last_hop:
        segment.destination_arrival_ns = event.timestamp_ns
        segment.state = SegmentState.COMPLETED
        self.complete_segment(segment, event.timestamp_ns)
        return

    segment.next_hop_index += 1
    self.push_event(
        event.timestamp_ns,
        EventType.SEGMENT_READY,
        segment.segment_id,
    )
```

推荐使用剩余计数器，而不是每次扫描全部 segment。数据和 ACK 的最终到达采用不同状态转换：

```python
def complete_segment(self, segment: TenSegment, timestamp_ns: int) -> None:
    task = self.tasks[segment.task_id]
    if segment.segment_kind == SegmentKind.DATA:
        task.remaining_data_segment_count -= 1
        if task.remaining_data_segment_count == 0:
            self.push_event(
                timestamp_ns,
                EventType.PAYLOAD_COMPLETE,
                task.task_id,
            )
        return

    self.push_event(
        timestamp_ns,
        EventType.TRANSPORT_COMPLETE,
        task.task_id,
    )
```

聚合 ACK 和 visibility 的状态传播为：

```python
def handle_payload_complete(self, event: Event) -> None:
    task = self.tasks[event.object_id]
    task.payload_complete_ns = event.timestamp_ns

    ack = TenSegment(
        segment_id=self._next_segment_id,
        task_id=task.task_id,
        segment_kind=SegmentKind.TRANSACTION_ACK,
        payload_bytes=0,
        wire_bytes=ACK_WIRE_BYTES,
        route_link_ids=task.reverse_route_link_ids,
        segment_index=0,
    )
    self._next_segment_id += 1
    self.segments[ack.segment_id] = ack
    task.ack_segment_id = ack.segment_id
    task.ack_ready_ns = event.timestamp_ns + ACK_GENERATION_DELAY_NS
    ack.source_release_ns = task.ack_ready_ns

    self.push_event(task.ack_ready_ns, EventType.ACK_READY, ack.segment_id)
```

`ACK_READY` 没有独立 handler，而是在 `TenScheduler.run()` 中直接转成 `SEGMENT_READY`：

```python
elif event.event_type == EventType.ACK_READY:
    self.push_event(event.timestamp_ns, EventType.SEGMENT_READY, event.object_id)
```

随后 transport complete 和 visibility 继续由独立 handler 推进：

```python
def handle_transport_complete(self, event: Event) -> None:
    task = self.tasks[event.object_id]
    task.transport_complete_ns = event.timestamp_ns
    self.push_event(
        event.timestamp_ns + task.visibility_delay_ns,
        EventType.TASK_VISIBLE,
        task.task_id,
    )

def handle_task_visible(self, event: Event) -> None:
    task = self.tasks[event.object_id]
    task.completion_visible_ns = event.timestamp_ns
    phase = self.phases[task.phase_id]
    phase.remaining_task_count -= 1
    if phase.remaining_task_count == 0:
        self.push_event(event.timestamp_ns, EventType.PHASE_COMPLETE, phase.phase_id)
```

第一版只有上述聚合 ACK 路径，不包含 ACK 模式分支。

phase 完成后解锁所有满足条件的后继：

```python
def handle_phase_complete(self, event: Event) -> None:
    phase = self.phases[event.object_id]
    phase.completion_visible_ns = event.timestamp_ns
    phase.completed = True

    for successor_id in sorted(phase.successor_phase_ids):
        successor = self.phases[successor_id]
        successor.remaining_dependency_count -= 1

        if successor.remaining_dependency_count == 0:
            self.push_event(
                event.timestamp_ns,
                EventType.PHASE_UNLOCK,
                successor.phase_id,
            )
```

### 11.14 完整事件循环

完整循环应当持续取出同一时间戳的事件，直到该时间点不再产生新的状态事件，然后才对受影响链路统一仲裁：

```python
def run(self) -> TenSimulationResult:
    self.initialize_event_queue()

    while self.event_queue:
        current_time_ns = self.event_queue[0].timestamp_ns
        affected_links = set()

        while (
            self.event_queue
            and self.event_queue[0].timestamp_ns == current_time_ns
        ):
            event = heapq.heappop(self.event_queue)

            if event.event_type == EventType.SEGMENT_ARRIVE:
                self.handle_segment_arrive(event)
            elif event.event_type == EventType.PAYLOAD_COMPLETE:
                self.handle_payload_complete(event)
            elif event.event_type == EventType.ACK_READY:
                self.push_event(
                    event.timestamp_ns,
                    EventType.SEGMENT_READY,
                    event.object_id,
                )
            elif event.event_type == EventType.TRANSPORT_COMPLETE:
                self.handle_transport_complete(event)
            elif event.event_type == EventType.TASK_VISIBLE:
                self.handle_task_visible(event)
            elif event.event_type == EventType.PHASE_COMPLETE:
                self.handle_phase_complete(event)
            elif event.event_type == EventType.PHASE_UNLOCK:
                self.handle_phase_unlock(event)
            elif event.event_type == EventType.SEGMENT_READY:
                self.handle_segment_ready(event, affected_links)
            elif event.event_type == EventType.LINK_AVAILABLE:
                affected_links.add(event.object_id)
            else:
                raise TenInvariantError(f"unknown event type: {event.event_type}")

        for link_id in sorted(affected_links):
            self.arbitrate_link(link_id, current_time_ns)

    self.assert_all_work_completed()
    return self.build_result()
```

这里的内层 `while` 很重要。例如最后一个数据 segment 在时间 `t` 到达后，可能立即生成 ACK 并让它在同一个 `t` 进入
空闲反向链路；当 visibility delay 为零时，ACK 到达也可能在同一时间完成任务、完成 phase 并解锁下一 phase。若只提取一次
事件批次，就会错误地推迟这些零额外延迟的状态传播。

### 11.15 完成时间汇总

事件队列清空并确认所有任务完成后：

```python
def build_result(self) -> TenSimulationResult:
    model_start_ns = min(task.start_ns for task in self.tasks.values())
    model_transport_finish_ns = max(
        task.transport_complete_ns for task in self.tasks.values()
    )
    model_visible_finish_ns = max(
        task.completion_visible_ns for task in self.tasks.values()
    )

    return TenSimulationResult(
        model_start_ns=model_start_ns,
        model_transport_finish_ns=model_transport_finish_ns,
        model_visible_finish_ns=model_visible_finish_ns,
        ten_modeled_completion_time_ns=(
            model_transport_finish_ns - model_start_ns
        ),
        ten_visible_completion_time_ns=(
            model_visible_finish_ns - model_start_ns
        ),
        tasks=self.tasks,
        links=self.links,
    )
```

`TenSimulationResult` 内部保留 `model_start_ns`、`model_transport_finish_ns` 和 `model_visible_finish_ns`，因为 task delay 或多个根
phase 可能使绝对完成时刻与 makespan 具有不同含义。V2 summary 不再输出这三个绝对坐标，只输出两个相减后的 duration；需要
排查绝对时间时，从 `ten_task_stats.csv` 的任务时间列恢复。

### 11.16 两跳流水示例

假设：

```text
路径：host 0 -> switch 2 -> host 1
消息大小：128 KiB
segment 大小：64 KiB
每条链路带宽：100 GB/s
每跳传播时延：100 ns
```

一个 `64 KiB` segment 的串行化时间为：

$$
\left\lceil
\frac{65536\times10^9}{100\times10^9}
\right\rceil
=656\text{ ns}
$$

第一个 segment 的事件为：

```text
第一跳发送：      0 -> 656
第一跳到达：           756
第二跳发送：             756 -> 1412
最终到达：                      1512
```

第二个 segment 的事件为：

```text
第一跳发送：      656 -> 1312
第一跳到达：             1412
第二跳发送：             1412 -> 2068
最终到达：                       2168
```

因此：

$$
T_{\text{payload}}=2168\text{ ns}
$$

如果不分段，完整 `128 KiB` 必须先通过第一跳，再进入第二跳，按相同规则约为 `2822 ns`。这个例子说明代码中的
`SEGMENT_ARRIVE -> SEGMENT_READY` 如何形成多跳流水。

若使用 RTP `aggregate-final-ack`，反向路径仍为 `host 1 -> switch 2 -> host 0`，ACK wire size 为 `79 Bytes`。
在 `100 GB/s` 链路上，每跳串行化时间向上取整为 `1 ns`。忽略 ACK 生成时延，反向过程为：

```text
ACK 第一跳发送：  2168 -> 2169
ACK 第一跳到达：          2269
ACK 第二跳发送：          2269 -> 2270
ACK 到达源端：                    2370
```

因此：

$$
T_{\text{transport-complete}}=2370\text{ ns}
$$

如果 `D_visibility = 100 ns`：

$$
T_{\text{visible}}=2470\text{ ns}
$$

在该示例中：

- payload 完成时间为 `2168 ns`；
- transport/WQE 完成时间为 `2370 ns`；
- completion visible 时间为 `2470 ns`；
- 与 `task_statistics.csv` 比较的 `T_TEN` 使用 `2370 ns`；
- phase 依赖判断使用 `2470 ns`。

如果这是最后一个 phase，最后的 `100 ns` visibility delay 不计入 `T_TEN`；如果存在后继 phase，该延迟会通过后继
任务的启动时间间接进入最终 `T_TEN`。

### 11.17 实现不变量

调试模式和单元测试应持续检查：

```text
每个 segment 同一时刻只能处于一个状态
每个有向链路同一时刻最多传输一个 segment
segment 必须按 route_link_ids 顺序逐跳移动
segment 下一跳不能早于上一跳到达
正向 route_link_ids[0] 必须使用任务的 source_port_id
反向 route_link_ids[0] 必须使用任务的 destination_port_id
select_intermediate_out_port 不能用于端点第一跳，只能用于中间节点
中间节点的 incoming_port_id 必须等于上一条链路的 dst_port_id
每个 flow 的 destination_port_id 在全部逐跳路由查询中保持不变
正向路径最后一跳必须进入任务的 destination_port_id
反向 ACK 的端点端口必须与正向 DATA 端点端口互换
反向路径最后一跳必须进入任务的 source_port_id
PAYLOAD_COMPLETE 前全部 DATA segment 必须到达目的节点
aggregate-final-ack 每个任务只能生成一个 ACK segment
TRANSPORT_COMPLETE 前唯一聚合 ACK 必须到达源节点
TASK_VISIBLE 不能早于 TRANSPORT_COMPLETE + visibility delay
phase 完成前全部任务必须达到 TASK_VISIBLE
phase 解锁前全部依赖 phase 必须完成
所有 segment payload 之和必须等于原任务 payload
link.busy_time_ns 必须等于该链路全部调度传输时长之和
事件队列清空时不能存在 QUEUED 或 IN_FLIGHT segment
```

建议定义统一异常类型：

```text
TenInputError
TenUnsupportedConfigurationError
RouteNotFoundError
RouteLoopError
InvalidRoutePortError
AmbiguousEndpointRouteError
InvalidTransportChannelError
MissingExplicitTransportError
AmbiguousExplicitTransportError
SpRrConfigurationError
TenInvariantError
```

输入错误、能力边界和内部状态错误应使用不同退出码，便于实验组流程记录准确状态。

## 12. TEN 如何表示模型预测耗时

第一版使用隐式稀疏时间状态，而不是永久边集合。每个数据或 ACK segment 按以下事件状态推进：

```text
DEPENDENCY_READY -> QUEUED -> TRANSMITTING -> ARRIVED -> ...
PAYLOAD_COMPLETE -> ACK_READY -> QUEUED -> TRANSMITTING -> ACK_ARRIVAL
TRANSPORT_COMPLETE -> VISIBILITY -> TASK_VISIBLE
```

调度过程中直接累计：

- task 的排队、串行化、传播、ACK 和 visibility 时间；
- link 的发送字节、忙碌时间、利用率和最大队列深度；
- phase 解锁所需的内部可见时间。

TEN 保留两个结束时间坐标：

- 最晚 `TRANSPORT_COMPLETE` 是与 `task_statistics.csv` 对齐的模型结束时间；
- 最晚 `TASK_VISIBLE` 是依赖调度器内部的完全可见时间。

主要模型预测时间从最早任务启动点计算到最晚 `TRANSPORT_COMPLETE`。`TASK_VISIBLE` 只用于 phase 依赖推进和内部诊断。
完整边、predecessor、关键路径和甘特图均不属于第一版。

## 13. 输出产物

建议每个 case 写入自己的 `output/` 目录：

```text
output/
  ten_theory_summary.json
  ten_task_stats.csv
  ten_link_stats.csv
```

### 13.1 `ten_theory_summary.json`

当前 V2 summary 固定为 16 个核心字段：

```text
schema_version = 2
model = sparse-event-ten
case_path
segment_size_bytes
arbitration_policy
routing_algorithm
transport_channel_mode
data_wire_size_model = payload-only
ack_model = rtp-aggregate-final-ack
ack_wire_bytes
visibility_delay_ns
task_count
phase_count
ten_modeled_completion_time_ns
ten_visible_completion_time_ns
input_digest_sha256
```

`input_digest_sha256` 对必需 case 文件、可选 `transport_channel.csv` 和可选 `experiment-spec.md` 的逐文件 SHA-256 按固定文件
顺序进行规范化后再计算一个合并摘要。它用于判断 TEN 结果是否对应当前输入，不再在 summary 中展开每个文件的独立哈希。

配置来源、解析策略、绝对起止时刻、segment/link 数量、假设和未建模机制不再重复写入 summary。绝对任务时间和链路细节分别由
`ten_task_stats.csv`、`ten_link_stats.csv` 保留；固定模型边界由 schema 版本和本文定义。

### 13.2 `ten_task_stats.csv`

```text
taskId,phaseId,sourceNode,sourcePort,destNode,destPort,payloadBytes,dataSegmentCount,ackCount,
ackWireBytes,startNs,payloadCompleteNs,ackReadyNs,transportCompleteNs,
visibilityDelayNs,completionVisibleNs,forwardSerializationNs,forwardPropagationNs,
forwardQueueingNs,reverseAckSerializationNs,reverseAckPropagationNs,reverseAckQueueingNs
```

### 13.3 `ten_link_stats.csv`

```text
linkId,srcNode,srcPort,dstNode,dstPort,bandwidthBytesPerSecond,
transmittedBytes,dataTransmittedBytes,ackTransmittedBytes,busyTimeNs,
dataBusyTimeNs,ackBusyTimeNs,firstUseNs,lastUseNs,utilization,maxQueueDepth
```

phase 状态仍在调度器内部维护，但第一版不单独生成 phase CSV。完整 schedule、phase stats、Markdown report、关键路径和甘特图
属于后续诊断产物。

## 14. 命令行接口

第一版推荐默认组合为：

```text
result_completion_semantics = transport-complete
dependency_completion_semantics = task-completion-visible
transport_assumption = rtp
data_wire_size_model = payload-only
ack_model = rtp-aggregate-final-ack
ack_generation_delay_ns = 0
```

建议命令：

```bash
python .codex/skills/openusim-theory-validate/scripts/ten_validate.py \
  --case-dir <case_dir> \
  --mode pre \
  --segment-size 4KiB \
  --dependency-visibility-delay <Time> \
  --runtime-mode single
```

建议参数：

| 参数 | 含义 |
|---|---|
| `--case-dir` | 已准备好的 OpenUSim case |
| `--mode pre` | 仅计算 TEN，不运行 ns-3 |
| `--segment-size` | 网络调度粒度，支持 `none` 或 Byte 单位 |
| `--dependency-visibility-delay` | 显式覆盖；省略时依次检查 experiment spec、无依赖零延迟和 MTP/MPI 推导，否则失败 |
| `--runtime-mode` | `auto/single/mtp/mpi`，只用于 visibility delay 推导 |
| `--strict-routing` | 兼容参数；当前 V1 始终严格路由 |
| `--output-dir` | 默认 `<case_dir>/output` |

实验组不新增 `ten_validate_group.py`。由现有实验组流程按 matrix 顺序逐 case 调用同一个稳定入口。

RTP、payload-only 数据计费、单个 `79 Bytes` 聚合 ACK 和 `ub-sp-rr` 是第一版固定契约，不通过 CLI 切换。CLI 不接受
`--arbitration`；case transport 不是 RTP，或缺少 SP/RR 所需的显式 transport channel 时失败。

## 15. 第一版模型边界

第一版支持：

- `URMA_WRITE` 数据任务；
- `traffic.csv` phase 屏障语义；
- 每个任务只绑定一个 TP 端点连接；
- DATA 与 ACK 的第一跳分别固定使用其 TP 本地端口；
- 固定单路径；
- 输入完整时的 HASH 路由；
- 从路由表解析非零 TP 端点端口，并使用固定最终目的端口逐跳查询；
- 全双工链路的两个独立方向；
- 异构链路带宽和传播时延；
- 每个有向输出链路独立的 `ub-sp-rr` 仲裁；
- 默认 `4 KiB` 的可配置消息网络分段；
- payload-only 数据串行化；
- 一个固定 `79 Bytes`、参与反向路由和链路竞争的 RTP 聚合 transaction ACK；
- dependency visibility delay；
- `summary + task stats + link stats` 三类产物。

以下配置会改变第一版无法解释的协议或路径语义，因此必须失败：

- CTP；
- `ns3::UbApp::EnableMultiPath=true`；
- `ns3::UbTransportChannel::UsePacketSpray=true`；
- `ns3::UbRoutingProcess::RoutingAlgorithm=ADAPTIVE`；
- 无法确定复现的 HASH 输入；
- 过滤后仍存在多个、但无法精确复现选择规则的 TP 端点连接。

以下机制第一版有意近似或忽略。它们由本文统一定义，不再逐 case 写入 V2 summary：

- reduction 计算耗时；
- 数据 packet header 和 `4 KiB` packetization；
- 节点 `forwardDelay` 和 `allocationDelay`；
- packet-level TP ACK、CNP 和其他控制流量；
- 全部逐 TA ACK 流量；
- 有限 buffer、丢包和 HOL blocking；
- PFC/CBFC 的暂停与恢复；
- TEN segment 以下的 packet 级交换机流水和仲裁细节；
- 拥塞控制速率变化；
- 重传和超时；
- phase 内基于 block 完成度的跨 phase 流水；
- NIC 注入端和接收端除链路外的独立带宽上限；
- 完整时间边、关键路径和甘特图。

因此第一版只建模“完成确认所需的一个反向 transaction ACK”，不声称完整复现 UB 的可靠传输控制面。若用户要求模拟其中
某一项，应扩展模型或明确拒绝，不能依靠校准系数伪装成已建模机制。

## 16. 正确性测试

### 16.1 基础资源测试

1. 单消息、单链路：payload 时间等于正向串行化加传播，`TRANSPORT_COMPLETE` 还包含反向 ACK，`TASK_VISIBLE` 再增加
   visibility。
2. 两条消息共享单链路：总发送时间等于两条消息 wire bytes 之和除以链路带宽。
3. 两入一出：输出链路保持原始带宽，等待时间由队列产生。
4. 全双工：相反方向同时发送时互不占用对方资源。
5. 异构链路：每跳使用自己的带宽和时延。

### 16.2 多跳与分段测试

1. 整消息模式符合存储转发时间。
2. 多 segment 在两跳路径上形成流水。
3. 减小 segment 后结果按预期收敛。
4. 链路在 `tx_end` 而不是 `arrival` 时释放。
5. 同一 segment 的下一跳不能早于上一跳到达。

### 16.3 DAG 测试

1. 同 phase 消息可以并发。
2. 后续 phase 必须等待前驱 phase 全部任务达到 `TASK_VISIBLE`。
3. 多前驱 phase 采用 AND 依赖。
4. phase 环路和不存在的依赖必须失败。
5. 任务 `delay` 从 phase 解锁时间开始计算。

### 16.4 AllReduce 回归测试

1. Ring：验证 `2(N-1)` 个阶段及 `S/N` 附近的实际对齐后消息大小。
2. RHD 幂次 rank：验证 `S/2、S/4、...、S/N` 和反向 AllGather。
3. RHD 非幂次 rank：验证 FoldIn、RHD 核心和 FoldOut。
4. NHR：验证 `ceil(log2(N))` 两组阶段。
5. NHR Oneshot：验证每个树阶段发送完整 payload。
6. FullMesh：验证每个 phase 的多对多并发和两阶段依赖。

### 16.5 配置作用域与路由测试

1. 精确路由记录优先于范围记录。
2. 压缩范围展开正确。
3. FullMesh 节点 `1 -> 2` 必须解析为 `destination_port_id=1`，不能回退到端口 `0`。
4. `destination_port_id` 在所有中间节点的路由查询中保持不变，且最后一跳进入该端口。
5. ACK 使用交换后的端点端口并独立恢复反向路径；正反向路径不对称时不能直接倒置正向链路序列。
6. shortest metric 与完整路径过滤后仍有多个端点候选时，第一版必须报告 `AmbiguousEndpointRouteError`。
7. 中间节点的 HASH 结果与 C++ 实现对齐，源端点第一跳不得调用 HASH。
8. 候选端口顺序不被集合排序改变。
9. 无路由、端口不存在和环路必须失败。
10. `ns3::UbApp::EnableMultiPath=true` 必须在端点解析前失败为 `unsupported-app-multipath`。
11. `ns3::UbTransportChannel::UsePacketSpray=true` 必须失败为 `unsupported-rtp-packet-spray`。
12. `ns3::UbRoutingProcess::RoutingAlgorithm=ADAPTIVE` 必须失败为 `unsupported-routing-algorithm`。
13. RTP Packet Spray 为 `false` 时，`UbLdstApi::UsePacketSpray=true` 或
    `UbFault::UbFaultUsePacketSpray=true` 不能导致 URMA/RTP case 被拒绝。
14. RTP Packet Spray 为 `false` 且 transport 为 RTP 时，`UbApp::UsePacketSpray=true` 不能被当成 RTP Packet Spray；该属性只记录
    为当前模型的作用域外配置。
15. 同一作用域内的键重复出现时，必须使用文件中最后一次赋值；`default` 和 `global` 不能相互覆盖。
16. `UbApp::UseShortestPaths` 只控制 TP 端点候选过滤，`UbTransportChannel::UseShortestPaths` 只控制 RTP packet 的逐跳候选，
    二者不能相互覆盖。
17. `scratch/2nodes_single-tp` 中 RTP Packet Spray 为 `false`、LDST/Fault Packet Spray 为 `true`，配置作用域校验必须通过。
18. `scratch/2nodes_multiple-tp` 中 `ns3::UbApp::EnableMultiPath=true`，必须稳定返回
    `unsupported-app-multipath`。
19. 现有 `clos4l6s6hpl-ar-nhr-s64k/network_attribute.txt` 的 `95` 条 `default` 和 `21` 条 `global` 必须全部成功解析。
20. `global UB_CC_ALGO "CAQM"` 和其他合法但与路由无关的 GlobalValue 不得影响 V1 路由能力校验。
21. 空行和注释必须正常跳过；未知指令、字段数量错误或未使用 qualified ns-3 名称的 `default` 记录必须失败。
22. 即使源节点 HASH 会选出另一个候选端口，正向第一跳也必须使用已选 `EndpointConnection.source_port_id`。
23. ACK 第一跳必须使用交换后的端点本地端口，也就是正向 `destination_port_id`；不能在 ACK 源节点重新 HASH。
24. 源和目的直接相连时，DATA 与 ACK 的 `select_intermediate_out_port()` 调用次数都必须为零。
25. 中间节点调用 `select_intermediate_out_port()` 时必须传入上一条链路的 `dst_port_id`，并在 HASH 前排除该入端口。
26. 固定的端点源端口不存在对应有向物理链路时，必须报告 `InvalidRoutePortError`，不能回退到其他候选端口。

### 16.6 ACK、粗粒度大小与 visibility 测试

1. 数据 segment 的 `wire_bytes` 必须等于 `payload_bytes`，summary 的 `data_wire_size_model` 必须为 `payload-only`。
2. 每个任务只生成一个 `79 Bytes` RTP 聚合 ACK。
3. CTP、多 TP、RTP Packet Spray 和自适应路由必须使用各自的错误码显式失败。
4. 正向和反向路径不对称时，ACK 必须使用单独解析的反向路径。
5. ACK 必须与反向链路上的数据竞争，并计入 `ack_transmitted_bytes` 和 `ack_busy_time_ns`。
6. visibility delay 只增加 `transport_complete -> task_visible`，不能重复增加到每个 hop。
7. 多 phase 链中 visibility delay 会逐阶段影响后继解锁，而不是只在最终 makespan 加一次。
8. 存在依赖但 visibility delay 无法显式取得或按运行模式推导时必须失败。
9. TEN 的 `model_start_ns`/`model_transport_finish_ns` 必须与 `task_statistics.csv` 的 start/complete 口径做合成回归；
    `model_visible_finish_ns` 单独验证 phase 解锁语义，不能作为该对比的结束时间。

### 16.7 输出契约测试

1. 第一版只强制生成 `ten_theory_summary.json`、`ten_task_stats.csv` 和 `ten_link_stats.csv`。
2. 三个产物的任务数、数据/ACK 字节数和模型时间必须相互一致。
3. 第一版不得要求 `ten_schedule.csv`、`ten_phase_stats.csv`、Markdown report 或关键路径文件存在。
4. summary 的 `schema_version` 必须为 `2`，且字段集合与第 13.1 节列出的 16 个字段完全一致。
5. `input_digest_sha256` 必须为稳定的 64 位十六进制摘要；相同输入在不同目录产生相同摘要，任一参与文件变化后摘要变化。
6. 配置拒绝行为由路径配置和 transport channel 单元测试验证，不再通过冗余 summary 字段验证。

## 17. 性能与复杂度

设：

- 算法消息数为 `M`；
- 数据与 ACK segment 总数为 `K`；
- 平均路径跳数为 `H`；
- 事件堆大小为 `E`；
- 非空 priority 数量为 `P`，单 priority 的 SP/RR 槽数为 `V`。

核心事件数量约为：

$$
O(KH)
$$

时间复杂度约为：

$$
O(KH(\log E + P + V))
$$

显式按固定纳秒时间片展开 TEN 会产生大量空槽，因此第一版使用事件时间戳和隐式链路状态，不保存稀疏边。对于超大消息可以：

- 提高 segment 大小；
- 对连续、无竞争且属性相同的 segment 执行批量调度优化；
- 但不能改变结果的确定性和 phase 完成语义。

第一版内存主要由 task、segment、link、等待队列和未处理事件构成，不再包含与所有 hop 数量同阶的永久 `TenEdge` 集合。

## 18. 与 ns-3 的精度验证

TEN 与 ns-3 必须先使用相同的时间边界：

$$
T_{\text{sim}}
=
\max_m T_{\text{task-complete}}(m)
-
\min_m T_{\text{task-start}}(m)
$$

对应 `task_statistics.csv` 的
`max(taskCompletesTime(us)) - min(taskStartTime(us))`。TEN 使用：

$$
T_{\text{TEN}}
=
\max_m T_{\text{transport-complete}}(m)
-
\min_m T_{\text{start}}(m)
$$

也就是 `max(transport_complete_ns) - min(start_ns)`。`completion_visible_ns` 只用于依赖调度，不直接作为精度验证的
结束边界；`payload_complete_ns` 也不能与该仿真时间比较。中间 phase 的 visibility delay 会推迟后继任务启动，因而会
间接包含在最终 `T_TEN` 中；最后一个 phase 后面的 visibility delay 不计入该指标。

对同一个 case，定义：

$$
\text{attainment}
=
\frac{T_{\text{TEN}}}{T_{\text{sim}}}
$$

同时定义对预测偏快和偏慢都对称的精度：

$$
\text{accuracy}
=
\frac{\min(T_{\text{TEN}},T_{\text{sim}})}
{\max(T_{\text{TEN}},T_{\text{sim}})}
$$

目标条件为：

$$
\text{accuracy}\ge 90\%
$$

但 TEN 本身不能保证所有 case 都达到 90%。要把 90% 变成可验收目标，需要：

1. 用现有五种 AllReduce 算法覆盖匹配和不匹配拓扑；
2. 覆盖不同 rank 数、payload、链路速率和多路径场景；
3. 将数据集拆分为校准集和保留验证集；
4. 先固定路由、分段和仲裁语义，再比较时间；
5. 仅使用可解释的全局参数校准，不按每个 case 单独拟合；
6. 在保留验证集上统计达到 90% 的 case 比例；
7. 对失败 case 根据 `ten_task_stats.csv` 和 `ten_link_stats.csv` 判断缺失机制。

协议模型采用逐级升级，而不是预先实现全部细节：

1. 先验证 `payload-only + RTP aggregate-final-ack + visibility`；
2. 对精度低于 90% 的 case 检查 `reverseAckQueueingNs`、消息大小和并发 ACK 数量；
3. 小消息误差与 packet header 比例相关时，先加入精确数据 wire size；
4. 仅当证据表明反向 ACK 流量是主要缺口时，再加入 `per-ta-ack` A/B 对照；
5. 若升级没有显著改善，则继续调查端点资源、流控、拥塞控制或重传，不通过经验倍率拟合结果。

建议同时报告：

- 中位 accuracy；
- P10 accuracy；
- 达到 90% 的 case 比例；
- 按算法、拓扑、消息大小分类的 accuracy；
- `T_TEN > T_sim` 的异常 case；
- 未完成或发生丢包/重传的仿真 case。

## 19. 分阶段实施计划

### 阶段 A：确定性 TEN 内核

- 解析四类必需 case CSV、`network_attribute.txt` 和 `transport_channel.csv`；
- 分作用域解析 `network_attribute.txt` 的 `default/global`，并保留 qualified default 属性名；
- 在端点解析前拒绝多 TP、RTP Packet Spray 和自适应路由；
- 解析 TP 源/目的端口，禁止 `dstPortId=0` 默认值；
- 使用 TP 本地端口固定 DATA/ACK 第一跳，仅在中间节点执行 HASH；
- 固定单路径；
- phase DAG；
- 有向链路资源；
- 基于显式物理 ingress port 与本地 TPN slot 的 `ub-sp-rr`；
- 默认 `4 KiB` 的可配置 segment；
- payload-only 数据计费和固定 `79 Bytes` RTP ACK；
- 正反向路由解析；
- `aggregate-final-ack` 反向调度；
- dependency visibility delay 与 `TASK_VISIBLE` 完成语义；
- 生成 summary、task stats 和 link stats；
- 完成基础单元测试。

### 阶段 B：与现有 AllReduce case 对齐

- 覆盖五种算法；
- 覆盖非幂次 RHD；
- 对齐固定路径和 `ns3::UbTransportChannel::UsePacketSpray=false` 时的 HASH；
- 对齐 `sourceNode`/`sourceNodeId` 表头；
- 回归 FullMesh 等包含非零 `dstPortId` 的 case；
- 使用现有 case 做预期时间回归。

### 阶段 C：误差分类与分段收敛

- 在现有 AllReduce payload sweep 上批量计算；
- 对 `128 KiB、64 KiB、4 KiB、2 KiB` 等 segment 大小做收敛测试；
- 生成 TEN 与 ns-3 的 accuracy 统计；
- 按算法、拓扑、消息大小和竞争程度分类失败 case；
- 根据证据决定下一项精度升级。

### 阶段 D：精确数据 wire size 与 packetization

- 按 `UB_MTU_BYTE` 展开数据 packet；
- 逐 packet 计算协议 header；
- 对比 payload-only 与 `ub-encoded` 的增量收益；
- 仅在阶段 C 表明小消息协议开销是主要误差时实施。

### 阶段 E：CTP 与逐 TA ACK

- CTP 和 `24 Bytes` TAACK；
- `ExperimentTaAckPacketBytes` 填充；
- `per-ta-ack` 和 ACK 窗口完成条件；
- 仅在目标 case 或误差证据要求时实施。

### 阶段 F：交换机、控制面与完整诊断

- packet 级 SP+RR 和其他仲裁策略；
- packet-level TP ACK、CNP 和其他控制包；
- 一个任务绑定并选择多个 TP；
- packet spray；
- 自适应路由；
- 有限 buffer 与优先级/VL 调度；
- 流控、拥塞控制和重传；
- block 级跨 phase 流水；
- 完整 TenEdge、关键路径、甘特图和额外输出产物。

高级机制必须逐项加入，每项都要有独立测试和模型版本变化，不能通过一个统一经验倍率代替。

## 20. 验收标准

TEN 第一版完成应满足：

- 对合法 case 可确定性重复生成相同结果；
- 不依赖 AllReduce 算法公式重新推导消息大小；
- 合法的 `default/global` 配置记录都能成功解析，V1 路由校验只消费所需的 qualified default 属性；
- 只按完全限定属性名判断路径能力，不能因无关组件的同名 Packet Spray 配置误拒 RTP case；
- `EnableMultiPath=true`、RTP Packet Spray 和自适应路由必须在调度前使用不同错误码拒绝；
- 能从路由表恢复非零 TP 端点端口，正向和 ACK 路由均不依赖端口 `0` 假设；
- DATA 与 ACK 的第一跳使用各自 TP 绑定端口，中间节点 HASH 使用实际入端口；
- 能正确表现多跳流水、共享输出链路、全双工和 phase 屏障；
- 能正确表现聚合 transaction ACK 的反向传播、排队和链路占用；
- 任务的 `TRANSPORT_COMPLETE` 与 `task_statistics.csv` 的 `WQE Completes` 对齐；
- phase 完成和后继 phase 解锁使用 `TASK_VISIBLE`；
- 中间 visibility delay 必须反映到后继任务启动时间，最后一个 phase 后的 visibility delay 不得计入主要 `T_TEN`；
- 数据按 payload-only 计费，聚合 ACK 链路计费使用固定 `79 Bytes`；
- 能从三类产物区分正向数据、反向 ACK、visibility、串行化、传播和排队时间；
- CTP、多 TP、RTP Packet Spray 和自适应路由明确失败，其他未建模机制由本文和模型标签统一界定；
- 对无法精确处理的路由或网络机制明确失败；
- 不覆盖当前公式模型的输出；
- 单元测试覆盖第 16 节列出的核心行为；
- 在保留验证集上给出公开、可复现的 accuracy 统计；第一版不以达到 90% 作为实现完成门槛，而以结果决定后续升级。

## 21. 最终设计结论

OpenUSim 中的 TEN 计算应以 `traffic.csv` 作为 AllReduce 算法调度的事实来源，以实际拓扑和路由构造有向链路资源，再通过
可配置网络分段和离散事件调度表示流水、排队与链路竞争。

其核心关系是：

```text
traffic.csv 算法消息与 phase DAG
  + topology.csv 有向链路容量与传播时延
  + routing_table.csv 端点端口与确定路径
  + 完全限定的 ns-3 路径配置作用域
  + transport_channel.csv 的显式 TP 端点与 SP/RR 本地 TPN slot
  + 默认 4 KiB 的可配置 segment 粒度
  + payload-only 数据计费
  + 固定 79 Bytes RTP 反向聚合 transaction ACK
  + dependency visibility delay
  + 固定 ub-sp-rr 仲裁
  = 稀疏 TEN 调度
  -> 最晚 TRANSPORT_COMPLETE = ten_modeled_completion_time_ns 的结束边界
  -> 最晚 TASK_VISIBLE = ten_visible_completion_time_ns 的结束边界
```

该结果比当前标量 alpha-beta 公式更能反映“算法与拓扑不匹配”造成的多跳和竞争代价。它也用一个反向 transaction ACK
近似对齐 ns-3 的 `WQE Completes`，并用 completion visibility 表示 phase 依赖边界，但仍然是边界明确的模型预测值，
不是严格数学下界。

达到 90% 精度需要通过真实 case 验证、分段收敛和缺失机制补全来证明。第一版先采用
`payload-only + RTP aggregate-final-ack + visibility`，只输出 summary、task stats 和 link stats。精确 wire size、CTP、
`per-ta-ack`、packet 级仲裁和完整关键路径只在验证证据表明必要时逐项加入，不能用经验倍率伪装成已建模机制。
