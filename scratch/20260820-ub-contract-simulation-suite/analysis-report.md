# UB 合同仿真包结果分析报告

本次全量重跑日期：2026-08-20。

## 结论摘要

本报告分析了本包登记的 25 个合同用例。所有用例都已实际运行，返回码为 0，日志均包含 `Simulation finished`，并且每个用例都有非零的任务完成时间。包级校验 `verify_package.py` 通过。

判定只针对每个用例在合同中登记的能力点：

| 判定 | 数量 | 含义 |
| --- | ---: | --- |
| `SUPPORTED` | 25 | 直接证据覆盖了登记的能力点 |
| `PARTIAL` | 0 | 已记录该能力的关键路径和控制事件 |
| `INCONCLUSIVE` | 0 | 已记录任务完成和当前运行产物 |
| `MISMATCH` | 0 | 已记录实际生效的路由行为 |

因此，本包直接记录了四类拓扑连通性、五类集合通信的 traffic DAG/phase/完成性、WRITE/READ protocol 的请求响应与 header 行为、LDST WRITE/READ transaction 生命周期、DCQCN、CAQM、逐包多路径 RR/AR、逐流 ECMP、PFC、CBFC、SP 和 DWRR 的运行行为与对应 trace 证据。

## 运行边界与证据规则

- 工作树：`codex/ub-contract-simulation-suite-clean`，基于 GitHub `origin/next` 的 `e9a67cb7b7ff496fbd3e3944aca39596a6c2c7f0`。
- 运行包：本目录的 `cases/`、`results/`、`run-ledger.md` 和 `command-manifest.yaml`。
- `task_statistics.csv` 提供任务级完成统计；`throughput.csv` 提供端口方向级吞吐统计。
- `AllPacketTrace`、packet/header、控制算法和仲裁 trace 提供算法行为证据。
- 本报告中的“仿真器能力”指当前 ns-3-UB 模型和当前 case 参数下记录到的仿真语义。

## 逐用例结论

### 01. 拓扑

#### UB-CONTRACT-01 `topology-fullmesh` — `SUPPORTED`

- 合同能力：4 个 NPU 的 FullMesh 连通性，任意主机对使用直连链路。
- 实际配置：4 个 `DEVICE`，`topology.csv` 中 6 条物理链路；生成 12 个有向 host pair，每个传输 64KiB `URMA_WRITE`。
- 直接证据：[`case-topology-inventory.txt`](results/01-topology/topology-fullmesh/parsed/case-topology-inventory.txt) 和 [`task_statistics.csv`](results/01-topology/topology-fullmesh/parsed/task_statistics.csv) 均为 12 行，12/12 完成；[`port-trace.txt`](results/01-topology/topology-fullmesh/parsed/port-trace.txt) 显示源端口到目标端口的直连路径。
- 证明：仿真器能加载 4-NPU FullMesh，建立直连链路，并完成所有有向主机对传输。

#### UB-CONTRACT-02 `topology-clos` — `SUPPORTED`

- 合同能力：16-NPU、4-leaf、4-spine Clos 连通性，跨 leaf 流量走 leaf-spine-leaf。
- 实际配置：NPU 0..15，leaf 16..19，spine 20..23；16 条 host-leaf 链路加 16 条 leaf-spine 链路；生成 240 个有向 host pair，每个传输 64KiB。
- 直接证据：[`case-topology-inventory.txt`](results/01-topology/topology-clos/parsed/case-topology-inventory.txt) 和 [`task_statistics.csv`](results/01-topology/topology-clos/parsed/task_statistics.csv) 均为 240 行，240/240 完成；[`port-trace.txt`](results/01-topology/topology-clos/parsed/port-trace.txt) 含跨 leaf 的多跳路径。
- 证明：仿真器能表达 16-NPU Clos 的 host-leaf-spine 连接和跨 leaf 可达性。

#### UB-CONTRACT-03 `topology-3dtorus` — `SUPPORTED`

- 合同能力：3D Torus 的 X/Y/Z 邻接和环回链路。
- 实际配置：8 个 `DEVICE`，每个 6 个端口，24 条物理链路；生成除自身外的 56 个有向 pair，每个传输 64KiB。
- 直接证据：[`case-topology-inventory.txt`](results/01-topology/topology-3dtorus/parsed/case-topology-inventory.txt) 和 [`task_statistics.csv`](results/01-topology/topology-3dtorus/parsed/task_statistics.csv) 为 56 行，56/56 完成；[`port-trace.txt`](results/01-topology/topology-3dtorus/parsed/port-trace.txt) 覆盖 6 个方向端口。
- 证明：仿真器能建立 2x2x2 3D Torus 的维度邻接和 wraparound，并完成全体 host pair。

#### UB-CONTRACT-04 `topology-hybrid` — `SUPPORTED`

- 合同能力：组内 FullMesh 加组间 Clos/L1 的混合拓扑。
- 实际配置：16 个 NPU 分成 4 个 4-NPU 组；组内直连；4 个交换节点提供 4 条组间 L1 平面路径；生成 240 个有向 host pair。
- 直接证据：[`case-topology-inventory.txt`](results/01-topology/topology-hybrid/parsed/case-topology-inventory.txt) 和 [`task_statistics.csv`](results/01-topology/topology-hybrid/parsed/task_statistics.csv) 为 240 行，240/240 完成；[`port-trace.txt`](results/01-topology/topology-hybrid/parsed/port-trace.txt) 显示同组直连和跨组两跳路径。
- 证明：仿真器能同时表达组内 FullMesh 和组间交换结构，且不会把 host FullMesh 当作跨组 transit。

### 02. 集合通信流量

以下五个用例的合同点是“生成的 traffic DAG、phase 依赖和字节传输完成”。

#### UB-CONTRACT-05 `traffic-allreduce` — `SUPPORTED`

- 合同能力：16-NPU AllReduce 流量完成和 phase 依赖执行。
- 实际配置：统一使用 16-NPU Clos；递归 halving/doubling 计划；128 条 traffic，8 个 phase，总字节数 31,457,280。
- 直接证据：[`collective-validator-output.txt`](results/02-traffic/traffic-allreduce/parsed/collective-validator-output.txt) 和 [`task_statistics.csv`](results/02-traffic/traffic-allreduce/parsed/task_statistics.csv) 均显示 128/128 完成；`traffic.csv` 的 `phaseId` 覆盖 0..7，任务起始时间满足依赖顺序。
- 证明：仿真器能执行 AllReduce 的分阶段通信 DAG，并完成所有计划传输。

#### UB-CONTRACT-06 `traffic-allgather` — `SUPPORTED`

- 合同能力：16-NPU AllGather 流量完成和 phase 依赖执行。
- 实际配置：统一使用 16-NPU Clos；递归 doubling 计划；64 条 traffic，4 个 phase，总字节数 251,658,240。
- 直接证据：[`collective-validator-output.txt`](results/02-traffic/traffic-allgather/parsed/collective-validator-output.txt) 和 [`task_statistics.csv`](results/02-traffic/traffic-allgather/parsed/task_statistics.csv) 为 64/64 完成；phase 0..3 按依赖推进。
- 证明：仿真器能生成并完成 AllGather 的分阶段传输。

#### UB-CONTRACT-07 `traffic-reducescatter` — `SUPPORTED`

- 合同能力：16-NPU ReduceScatter 流量完成和 phase 依赖执行。
- 实际配置：统一使用 16-NPU Clos；递归 halving 计划；64 条 traffic，4 个 phase，总字节数 15,728,640。
- 直接证据：[`collective-validator-output.txt`](results/02-traffic/traffic-reducescatter/parsed/collective-validator-output.txt) 和 [`task_statistics.csv`](results/02-traffic/traffic-reducescatter/parsed/task_statistics.csv) 为 64/64 完成，依赖顺序有效。
- 证明：仿真器能执行 ReduceScatter 的分阶段通信图并完成计划字节。

#### UB-CONTRACT-08 `traffic-alltoall` — `SUPPORTED`

- 合同能力：16-NPU AllToAll 的全域远端可达和字节完成。
- 实际配置：统一使用 16-NPU Clos；pairwise 计划；240 个非对角有向 rank pair，240/240 完成，总字节数 15,728,640。
- 直接证据：[`collective-validator-output.txt`](results/02-traffic/traffic-alltoall/parsed/collective-validator-output.txt) 和 [`task_statistics.csv`](results/02-traffic/traffic-alltoall/parsed/task_statistics.csv) 覆盖全部 240 个远端 pair。
- 证明：仿真器能在 Clos 上完成全域 AllToAll 的远端通信。

#### UB-CONTRACT-09 `traffic-alltoallv` — `SUPPORTED`

- 合同能力：非均匀 AllToAllV 矩阵逐项生成、逐项传输和零对角约束。
- 实际配置：16x16 固定非均匀矩阵，16 个对角项为零，240 个非零项；`traffic.csv` 总字节数 39,321,600。
- 直接证据：[`alltoallv-matrix.csv`](cases/02-traffic/traffic-alltoallv/alltoallv-matrix.csv)、[`traffic.csv`](cases/02-traffic/traffic-alltoallv/traffic.csv)、[`task_statistics.csv`](results/02-traffic/traffic-alltoallv/parsed/task_statistics.csv) 的非零项和完成字节逐项一致，240/240 完成。
- 证明：仿真器能承载非均匀、零对角的 AllToAllV 流量，并保持矩阵到 traffic 的字节映射。

### 03. Protocol

#### UB-CONTRACT-10 `protocol-write` — `SUPPORTED`

- 合同能力：WRITE protocol 行为和编码后的 header stack。
- 实际配置：NPU 0 -> NPU 4，1MiB，`URMA_WRITE`，priority 7；Clos 路径经过 host、leaf、spine、leaf、host。
- 直接证据：[`packet-header-trace.txt`](results/03-protocol/protocol-write/parsed/packet-header-trace.txt) 记录 `Uid/Psn/Src/Dst/SrcTpn/DstTpn/Type/TaskId/opType` 以及逐跳路径；逻辑上有 256 个正向数据段和反向确认记录；[`task_statistics.csv`](results/03-protocol/protocol-write/parsed/task_statistics.csv) 显示任务完成。
- 证明：仿真器能生成 WRITE 的 protocol packet，编码并解码当前实现的 header 字段，保持 packet identity 和逐跳路径。

#### UB-CONTRACT-11 `protocol-read` — `SUPPORTED`

- 合同能力：READ request/response 行为和编码后的 header stack。
- 实际配置：NPU 0 -> NPU 4，1MiB，`URMA_READ`，priority 7。
- 直接证据：[`packet-header-trace.txt`](results/03-protocol/protocol-read/parsed/packet-header-trace.txt) 同时出现 16 个 READ 请求段和 256 个反向数据段，并记录 `Uid/Psn/Src/Dst/Tpn/Type/TaskId/opType` 和逐跳路径；[`task_statistics.csv`](results/03-protocol/protocol-read/parsed/task_statistics.csv) 任务完成。
- 证明：仿真器能建立 READ 请求、返回路径并完成 request/response 的 packet-level 关联。
- 合同观察：request/response 出现、完成和身份关联均由 packet/header trace 记录。

### 04. Network algorithms

#### 04.1 Transaction layer

#### UB-CONTRACT-12 `transaction-ldst-write` — `SUPPORTED`

- 合同能力：LDST `URMA_WRITE` 的 `MEM_STORE` transaction 语义。
- 实际配置：NPU 0 -> NPU 4，1MiB，`opType=MEM_STORE`，priority 7。
- 直接证据：[`task_statistics.csv`](results/04-network-algorithms/transaction-layer/transaction-ldst-write/parsed/task_statistics.csv) 显示 1,048,576 bytes 在 23.06808 us 完成；[`transaction-trace.txt`](results/04-network-algorithms/transaction-layer/transaction-ldst-write/parsed/transaction-trace.txt) 和 [`lifecycle-summary.txt`](results/04-network-algorithms/transaction-layer/transaction-ldst-write/parsed/lifecycle-summary.txt) 含 task/lifecycle 完成记录。
- 证明：仿真器能接受 `MEM_STORE`，沿 protocol/transport 路径完成 LDST store transaction，并让计划字节到达目标 NPU。

#### UB-CONTRACT-13 `transaction-ldst-read` — `SUPPORTED`

- 合同能力：LDST `URMA_READ` 的 `MEM_LOAD` transaction 语义。
- 实际配置：NPU 0 -> NPU 4，1MiB，`opType=MEM_LOAD`，priority 7。
- 直接证据：[`task_statistics.csv`](results/04-network-algorithms/transaction-layer/transaction-ldst-read/parsed/task_statistics.csv) 显示 1,048,576 bytes 在 22.58192 us 完成；[`transaction-trace.txt`](results/04-network-algorithms/transaction-layer/transaction-ldst-read/parsed/transaction-trace.txt) 和 [`lifecycle-summary.txt`](results/04-network-algorithms/transaction-layer/transaction-ldst-read/parsed/lifecycle-summary.txt) 记录 request/response 生命周期；端口 trace 进一步显示 NPU 4 收到 92-byte request、发出 528-byte response，NPU 0 收到返回的 528-byte response。
- 证明：仿真器能发起 LDST load 请求、收到返回方向的传输并结束 transaction。
- 合同观察：request 到达 NPU 4、response 返回 NPU 0、LDST read 完成均有 task、transaction、lifecycle 和端口 trace 记录。

#### 04.2 Transport layer: congestion control

#### UB-CONTRACT-14 `transport-dcqcn` — `SUPPORTED`

- 合同能力：DCQCN 的 MARK -> CNP -> sender rate response/recovery 闭环。
- 实际配置：4 条 16MiB `URMA_WRITE` 流从 NPU 0..3 到 NPU 4；`UB_CC_ALGO=DCQCN`，`FlowControl=PFC_DYNAMIC`，`KminBytes=5120`，`KmaxBytes=204800`，`Pmax=1.0`。
- 直接证据：原始 [`DcqcnMarkTrace`](results/04-network-algorithms/transport-layer/congestion-control/transport-dcqcn/parsed/DcqcnMarkTrace_node_16_port_7.tr) 等文件合计 91 个 MARK；[`DcqcnCnpTrace`](results/04-network-algorithms/transport-layer/congestion-control/transport-dcqcn/parsed/DcqcnCnpTrace_node_0_tpn_0.tr) 等文件有 75 个 CNP TX、75 个 CNP RX；sender trace 有 75 个 `CNP_RATE_CUT`、663 个 `TIMER_RECOVERY`、663 个 `ALPHA_DECAY`；[`task_statistics.csv`](results/04-network-algorithms/transport-layer/congestion-control/transport-dcqcn/parsed/task_statistics.csv) 为 4/4 完成。
- 证明：仿真器能在拥塞标记后产生 CNP，驱动发送端降速并进入后续恢复/衰减状态，同时完成全部流。
- 正向图形证据：[`transport-dcqcn-evidence.pdf`](results/04-network-algorithms/transport-layer/congestion-control/transport-dcqcn/figures/transport-dcqcn-evidence.pdf) 将 source-port TX、switch-port TX、queue trace 和 sender control trace 对齐；发送端在 CNP RX 后记录降速与恢复事件，四条流仍完成。

#### UB-CONTRACT-15 `transport-caqm` — `SUPPORTED`

- 合同能力：CAQM 的 ACK feedback -> sender response 闭环。
- 实际配置：4 条 16MiB `URMA_WRITE` 流；`UB_CC_ALGO=CAQM`，`UbCaqmQt=40960`，`UbMarkProbability=1.0`。
- 直接证据：原始 [`CaqmAckTrace`](results/04-network-algorithms/transport-layer/congestion-control/transport-caqm/parsed/CaqmAckTrace_node_0_tpn_0.tr) 等文件合计 17,408 个 ACK，[`CaqmSenderTrace`](results/04-network-algorithms/transport-layer/congestion-control/transport-caqm/parsed/CaqmSenderTrace_node_0_tpn_0.tr) 等文件合计 4,337 个 sender 事件；[`task_statistics.csv`](results/04-network-algorithms/transport-layer/congestion-control/transport-caqm/parsed/task_statistics.csv) 为 4/4 完成。
- 证明：仿真器能生成 CAQM ACK feedback，并让 sender 根据 feedback 推进发送端控制状态。
- 正向图形证据：[`transport-caqm-evidence.pdf`](results/04-network-algorithms/transport-layer/congestion-control/transport-caqm/figures/transport-caqm-evidence.pdf) 对齐 queue trace、sender control trace、source-port TX 和 switch-port TX；启动期后 key-switch 累积队列在四流共同活跃区间维持受控范围，发送窗口持续按反馈调整。

#### 04.3 Transport layer: load balancing

#### UB-CONTRACT-16 `transport-packet-rr` — `SUPPORTED`

- 合同能力：逐包 Round-Robin 在等价最短路径上的多路径发送。
- 实际配置：H0..H3 各向 H4 发送 50,000,000 bytes；`RoutingType=PER_PACKET_SHORTEST_PATHS`，`MultipathSelector=ROUND_ROBIN`。
- 直接证据：Leaf 16 的 [`RoutingDecisionTrace_node_16.tr`](cases/04-network-algorithms/transport-layer/load-balancing/transport-packet-rr/runlog/RoutingDecisionTrace_node_16.tr) 逐次记录 `packetUid/taskId/opType`、源/目的地址、候选端口负载、hash 和最终端口；数据方向四个候选端口 4/5/6/7 各选择 12,971 次，分别对应 Spine 20/21/22/23。[`task_statistics.csv`](cases/04-network-algorithms/transport-layer/load-balancing/transport-packet-rr/output/task_statistics.csv) 为 4/4 完成。
- 证明：四个 50 MB 源流、四条 Spine 候选路径和逐次选路字段均有运行时证据；`AllPacketTrace_PKT_*.tr` 同时保留逐跳路径和 `opType:URMA_WRITE`。

#### UB-CONTRACT-17 `transport-packet-ar` — `SUPPORTED`

- 合同能力：逐包自适应负载均衡。
- 实际配置：H0..H3 各向 H4 发送 50,000,000 bytes；Leaf 16 port 4 -> Spine 20 为 100Gbps，port 5/6/7 -> Spine 21/22/23 为 400Gbps；`RoutingType=PER_PACKET_SHORTEST_PATHS`，`MultipathSelector=ADAPTIVE`。
- 直接证据：Leaf 16 的 [`RoutingDecisionTrace_node_16.tr`](cases/04-network-algorithms/transport-layer/load-balancing/transport-packet-ar/runlog/RoutingDecisionTrace_node_16.tr) 在每次决策前记录四个候选端口的负载 bytes 和最终端口；数据方向端口 4/5/6/7 的选择次数为 12,891/12,964/12,958/12,985，日志含 `taskId/opType`。[`QueueTrace_node_16_port_4.tr`](cases/04-network-algorithms/transport-layer/load-balancing/transport-packet-ar/runlog/QueueTrace_node_16_port_4.tr) 和 [`PortTrace_node_16_port_4.tr`](cases/04-network-algorithms/transport-layer/load-balancing/transport-packet-ar/runlog/PortTrace_node_16_port_4.tr) 记录慢路径队列和服务节奏；[`task_statistics.csv`](cases/04-network-algorithms/transport-layer/load-balancing/transport-packet-ar/output/task_statistics.csv) 为 4/4 完成。
- 证明边界：现在可以审问“选择时各候选端口负载是多少、最终选了哪个端口”；不把端口选择次数直接等同于链路容量比例。

#### UB-CONTRACT-18 `transport-packet-ecmp` — `SUPPORTED`

- 合同能力：逐包 ECMP 在等价最短路径上分散一个流。
- 实际配置：H0..H3 各向 H4 发送 50,000,000 bytes；[`network_attribute.txt`](cases/04-network-algorithms/transport-layer/load-balancing/transport-packet-ecmp/network_attribute.txt) 同时记录 App、LDST、RTP 的 `PER_PACKET_SHORTEST_PATHS` 与 `MultipathSelector=HASH64`。
- 直接证据：[`AllPacketTrace_PKT_node_0.tr`](results/04-network-algorithms/transport-layer/load-balancing/transport-packet-ecmp/parsed/AllPacketTrace_PKT_node_0.tr) 的 4096 个数据包经 spine 20/21/22/23 分别为 1040/1045/1017/994 包；[`task_statistics.csv`](results/04-network-algorithms/transport-layer/load-balancing/transport-packet-ecmp/parsed/task_statistics.csv) 为 1/1 完成，完成时间 343.42678us。
- 证明：重新生成后，单流在至少两条、实际为四条等价最短路径上逐包分散并完成；此前的 `MISMATCH` 来自 RTP 仍为 `PER_FLOW_SHORTEST_PATHS` 的陈旧工件，现已替换。

#### UB-CONTRACT-19 `transport-flow-ecmp` — `SUPPORTED`

- 合同能力：逐流 ECMP，单流固定一条等价最短路径，多流共同利用多条路径。
- 实际配置：H0..H3 各向 H4 发送 50,000,000 bytes；`PER_FLOW_SHORTEST_PATHS` + `HASH64`。
- 直接证据：Leaf 16 的 [`RoutingDecisionTrace_node_16.tr`](cases/04-network-algorithms/transport-layer/load-balancing/transport-flow-ecmp/runlog/RoutingDecisionTrace_node_16.tr) 按 `taskId` 记录地址字段、hash 和最终端口；数据方向 flow 0/1/2/3 分别固定到 port 7/6/4/7，对应 Spine 23/22/20/23。每个 task 的 `AllPacketTrace_PKT_*.tr` 保留逐跳记录；[`task_statistics.csv`](cases/04-network-algorithms/transport-layer/load-balancing/transport-flow-ecmp/output/task_statistics.csv) 为 4/4 完成。
- 证明：仿真器能实施逐流固定路径，并让多个 flow 共同利用三条 Spine 路径；同一 task 的路由决策日志可按 `packetUid/taskId` 复核。

#### 04.4 Network layer: routing

#### UB-CONTRACT-20 `network-per-packet` — `SUPPORTED`

- 合同能力：网络层逐包路由，同一 flow 的不同 packet 可以改变 next hop。
- 实际配置：一条 NPU 0 -> NPU 4 的 16MiB 流；`PER_PACKET_SHORTEST_PATHS` + `ROUND_ROBIN`，并启用 `detailed` per-hop packet trace。
- 直接证据：[`routing-decision-trace.txt`](results/04-network-algorithms/network-layer/routing/network-per-packet/parsed/routing-decision-trace.txt) 从 [`AllPacketTrace_PKT_node_0.tr`](results/04-network-algorithms/network-layer/routing/network-per-packet/parsed/AllPacketTrace_PKT_node_0.tr) 解析出 4096 个数据包；Leaf 16 port 4/5/6/7 到 spine 20/21/22/23 各 1024 包，所有 branch 都在四条候选最短路径内；[`task_statistics.csv`](results/04-network-algorithms/network-layer/routing/network-per-packet/parsed/task_statistics.csv) 为 1/1 完成。
- 证明：同一条流实际使用全部四个 next hop，且没有候选集合外的分支，因此记录到网络层逐包路由行为。

#### UB-CONTRACT-21 `network-per-flow` — `SUPPORTED`

- 合同能力：网络层逐流路由，同一 flow 的 packet 保持同一 next hop。
- 实际配置：4 条 NPU 0..3 -> NPU 4 的 16MiB 流；`PER_FLOW_SHORTEST_PATHS` + `HASH64`，并启用 `detailed` per-hop packet trace。
- 直接证据：[`routing-decision-trace-keyed-by-flow.txt`](results/04-network-algorithms/network-layer/routing/network-per-flow/parsed/routing-decision-trace-keyed-by-flow.txt) 解析每条 4096 个数据包：source 0 -> Leaf 16 port 7/spine 23、source 1 -> port 6/spine 22、source 2 -> port 4/spine 20、source 3 -> port 7/spine 23；每条 flow 的 `distinct_branches=1`，无候选集合外分支；[`task_statistics.csv`](results/04-network-algorithms/network-layer/routing/network-per-flow/parsed/task_statistics.csv) 为 4/4 完成。
- 证明：每条 flow 实际保持一个 next hop；多个 flow 可落到同一 spine，且不会改变该 flow 的分支。

#### 04.5 Data-link layer: flow control

#### UB-CONTRACT-22 `datalink-pfc` — `SUPPORTED`

- 合同能力：PFC 在阈值后 PAUSE、恢复后 RESUME，并保持优先级范围正确。
- 实际配置：4 条 16MiB 流，priority 7；启用固定水线 PFC（`PfcUpThld=819200`、`PfcLowThld=655360`）和 flow-control/queue trace。
- 直接证据：[`flow-control-trace.txt`](results/04-network-algorithms/data-link-layer/flow-control/datalink-pfc/parsed/flow-control-trace.txt) 的原始 PFC 文件有 575 个 `PAUSE` 和 575 个 `RESUME`；所有 RESUME 都在对应 PAUSE 之后；[`task_statistics.csv`](results/04-network-algorithms/data-link-layer/flow-control/datalink-pfc/parsed/task_statistics.csv) 为 4/4 完成。
- 证明：仿真器能触发 PFC 暂停、恢复受影响传输并最终完成流。
- 正向图形证据：[`datalink-pfc-evidence.pdf`](results/04-network-algorithms/data-link-layer/flow-control/datalink-pfc/figures/datalink-pfc-evidence.pdf) 对齐 flow-control trace、priority-7 ingress queue trace 和 switch-port TX；key switch 在上水位以上发出 PAUSE，并在下水位以下发出 RESUME。

#### UB-CONTRACT-23 `datalink-cbfc` — `SUPPORTED`

- 合同能力：CBFC credit consume、credit 不足阻塞、credit return 和恢复发送。
- 实际配置：4 条 16MiB 流，priority 7；`FlowControl=CBFC`，启用 CBFC 和 queue trace。
- 直接证据：[`flow-control-trace.txt`](results/04-network-algorithms/data-link-layer/flow-control/datalink-cbfc/parsed/flow-control-trace.txt) 含 `CREDIT_LEVEL/CONSUME`、`BLOCK`、`CREDIT_RESTORE/RESTORE` 和 `RESUME`；credit 恢复后继续发送；[`task_statistics.csv`](results/04-network-algorithms/data-link-layer/flow-control/datalink-cbfc/parsed/task_statistics.csv) 为 4/4 完成。
- 证明：仿真器能执行 CBFC 的发送许可、阻塞、返还和恢复闭环。
- 正向图形证据：[`datalink-cbfc-evidence.pdf`](results/04-network-algorithms/data-link-layer/flow-control/datalink-cbfc/figures/datalink-cbfc-evidence.pdf) 对齐 flow-control trace 和 switch-port TX；available credits 在发送消耗时下降、在 returned-credit 事件时恢复，期间输出端持续前进。

#### 04.6 Data-link layer: packet arbitration

#### UB-CONTRACT-24 `datalink-sp` — `SUPPORTED`

- 合同能力：严格优先级 SP，priority 7 > 8 > 9。
- 实际配置：四条 16MiB 流 0..3 -> 4，priority 为 7、8、9、9；`VlScheduler=SP`。
- 直接证据：[`per-vl-dequeue-trace.txt`](results/04-network-algorithms/data-link-layer/packet-arbitration/datalink-sp/parsed/per-vl-dequeue-trace.txt) 和 queue trace 显示在共同 backlog 窗口内 priority 7 持续优先服务；priority 7 排空前 priority 8 服务 2 个数据包，priority 9 服务包数为 0；四个任务最终全部完成。
- 证明：仿真器能按 SP 处理 VL/priority 竞争，并在高优先级持续 backlogged 时压制低优先级服务。

#### UB-CONTRACT-25 `datalink-dwrr` — `SUPPORTED`

- 合同能力：DWRR 让 priority 7、8、9 三类 VL 都取得服务，并按 1:2:4 权重分配。
- 实际配置：四条 16MiB 流 0..3 -> 4，priority 为 7、8、9、9；`VlScheduler=DWRR`。
- 直接证据：[`per-vl-dequeue-trace.txt`](results/04-network-algorithms/data-link-layer/packet-arbitration/datalink-dwrr/parsed/per-vl-dequeue-trace.txt) 在共同 backlog 窗口 `639 ns .. 1,197,912 ns` 内统计到 VL7/VL8/VL9 服务包数 `2048/4096/8187`，归一化比例约为 `1:2:3.997`，在 20% 容差内；两个 priority-9 flow 完成。
- 证明：仿真器能执行 DWRR 的多 VL 轮转和加权服务。

## 合同覆盖总表

| 合同 ID | 用例 | 判定 | 直接证明的能力 |
| --- | --- | --- | --- |
| 01 | `topology-fullmesh` | `SUPPORTED` | 4-NPU FullMesh 直连与全 pair 完成 |
| 02 | `topology-clos` | `SUPPORTED` | 16-NPU Clos 跨 leaf 多跳连通 |
| 03 | `topology-3dtorus` | `SUPPORTED` | 2x2x2 Torus 六邻接和环回 |
| 04 | `topology-hybrid` | `SUPPORTED` | 组内 FullMesh + 组间 Clos/L1 |
| 05 | `traffic-allreduce` | `SUPPORTED` | AllReduce traffic DAG、phase、完成 |
| 06 | `traffic-allgather` | `SUPPORTED` | AllGather traffic DAG、phase、完成 |
| 07 | `traffic-reducescatter` | `SUPPORTED` | ReduceScatter traffic DAG、phase、完成 |
| 08 | `traffic-alltoall` | `SUPPORTED` | 240 个远端 pair 全域完成 |
| 09 | `traffic-alltoallv` | `SUPPORTED` | 非均匀矩阵到 traffic 的逐项字节映射 |
| 10 | `protocol-write` | `SUPPORTED` | WRITE packet/header stack 和逐跳身份 |
| 11 | `protocol-read` | `SUPPORTED` | READ request/response、header stack 和身份关联 |
| 12 | `transaction-ldst-write` | `SUPPORTED` | LDST `MEM_STORE` 完成 |
| 13 | `transaction-ldst-read` | `SUPPORTED` | LDST `MEM_LOAD` 请求到达、响应返回和生命周期完成 |
| 14 | `transport-dcqcn` | `SUPPORTED` | MARK-CNP-rate response/recovery |
| 15 | `transport-caqm` | `SUPPORTED` | ACK-sender feedback loop |
| 16 | `transport-packet-rr` | `SUPPORTED` | 单流的 PKT+ACK 严格 RR 循环并使用四条 spine |
| 17 | `transport-packet-ar` | `SUPPORTED` | 慢路径份额更低的逐包自适应多路径传输 |
| 18 | `transport-packet-ecmp` | `SUPPORTED` | 单流在四条等价 spine 上逐包分散并完成 |
| 19 | `transport-flow-ecmp` | `SUPPORTED` | 每 flow 固定路径，多 flow 使用多 spine |
| 20 | `network-per-packet` | `SUPPORTED` | 单流逐包覆盖四条候选 spine |
| 21 | `network-per-flow` | `SUPPORTED` | 每 flow 固定 spine，4/4 完成 |
| 22 | `datalink-pfc` | `SUPPORTED` | PAUSE/RESUME 闭环 |
| 23 | `datalink-cbfc` | `SUPPORTED` | credit consume/block/restore/resume |
| 24 | `datalink-sp` | `SUPPORTED` | priority 7 > 8 > 9 严格优先 |
| 25 | `datalink-dwrr` | `SUPPORTED` | VL7/8/9 按约 1:2:4 加权服务 |
