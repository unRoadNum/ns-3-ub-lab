# UB 仿真中 FullMesh 性能优势及其配置依赖分析

更新日期：2026-09-11  
适用范围：本项目已完成的 32-rank 参数对比实验，以及 A7/144-rank/16MiB 多路径实验。本文不将这些结果直接推广为真实硬件性能，也不认为已完整解释原 256-rank 实验。

## 1. 核心结论

1. **FullMesh 的领先幅度由算法通信结构、拓扑资源和 UB 路径使用配置共同决定**。原始实验中“快得特别多”，不能全部归因于算法本身更高效。
2. **EnableMultiPath 和 PacketSpray 是已经被实验验证的重要影响因素**。A7 开启多路径后，NHR、NHR-OneShot、RHD 的耗时下降约 88%–96%；Clos 开启 PacketSpray 后，4MiB 下 NHR、RHD 与 FullMesh 的耗时差距缩小到约 10%。
3. **两个开关的解释力具有拓扑和数据量边界**。32-rank 全量实验中，部分拓扑完全不变，另一些 case 反而变慢，不能将“两个开关关闭”作为所有差距的统一根因。
4. **phase_delay 有可测影响，但已测 100ns 设置不足以解释数倍差距**。清零后 FullMesh 仍领先；真实通信阶段依赖不会因清零而消失。
5. **TA 分段与多 TP 调度存在交互，但没有证据证明默认 64KiB 严重压制 NHR、NHR-OneShot、RHD**。16/64/256KiB 对比中，这三种算法变化很小。
6. **剩余优势与高并发通信、多端口利用及阶段关键路径相符，但贡献尚未逐项量化**。每 TP 流水深度、发送窗口、拥塞控制和缓冲等仍是未独立验证的候选项。

## 2. 分析目标与证据口径

### 2.1 要解释的现象

本次排查的重点不是“FullMesh 是否可以最快”，而是：

- 为什么部分实验中 FullMesh 比其他算法快数倍甚至更多？
- 哪部分来自算法结构，哪部分来自 UB 配置和拓扑匹配？
- 调整配置后，其他算法是否真正追近 FullMesh？

### 2.2 时间与差距定义

- **通信完成时间 T**：取 `output/task_statistics.csv` 中最大的 `taskCompletesTime(us)`，要求任务完整完成。本实验任务从仿真时间零附近开始，以统一的完成时刻口径比较。
- **耗时变化百分比**：`100 × (T_treatment / T_control − 1)`。负数表示加速。
- **FullMesh 相对倍数 R**：`T_algorithm / T_fullmesh`。R 越接近 1，差距越小。
- **wall-clock**：电脑执行仿真的实际时间，不等于模拟网络通信时间。
- **耗时改善**和**相对差距缩小**必须分开：某算法变快不代表追近 FullMesh；FullMesh 自己变慢也会使差距缩小。

### 2.3 证据等级

1. 实验直接支持：配置变化、任务完成情况、通信耗时及排名。
2. 输入/代码支持：任务和阶段结构、TP 选择、分段方式、拓扑连接关系。
3. 机制假设：具体 HASH 碰撞、链路拥塞、端口利用率、队列阻塞等。仅靠 TaskTrace 不足以确认这些细节。

## 3. 实验范围与固定条件

### 3.1 32-rank 全量矩阵

| 维度 | 取值 |
|---|---|
| 拓扑 | FullMesh-32、Ring32、Ndfm4x8、Clos8l4s、Dragonfly32 |
| 每-rank 数据量 | 64KiB、256KiB、1MiB、4MiB |
| 算法 | ar_fullmesh、ar_ring、ar_nhr、ar_nhr_oneshot、ar_rhd |
| 原矩阵 | 100 个 case |
| 后续全量执行 | 98 个 case；2 个按用户要求跳过 |

跳过项保留在矩阵中：

- `ring32__ar_fullmesh__4MB`
- `ring32__ar_rhd__4MB`

它们在原实验中分别达到约 1800 秒 wall-clock 超时。Ring32/4MiB 只剩三种算法的有效结果，不能宣布五算法全体中的最优者。

### 3.2 后续单变量实验的公共设置

- 同组拓扑、路由、节点和流量 CSV 保持一致。
- `phase_delay=0ns`，`RngRun=10`，`dependency-visibility-delay=0ns`。
- 路径设置为 `UseShortestPaths=true`、`RoutingAlgorithm=HASH`。
- RTP/URMA_WRITE，按需 TP，CBFC，重传关闭；其他配置沿用对照。
- 分段实验以外，`TaSegmentBytes=65536`。
- 后续实验仅开 TaskTrace，保留 trace 总开关和解析开关。
- 使用 WSL 既有构建，串行执行。

历史 false 对照按用户要求复用，没有为全量比较重新运行。历史构建和共享库的完全一致性未逐一重建，因此跨日期比较保留这一限制。

## 4. phase_delay：有影响，但已测幅度不能解释巨大差距

Clos8l4s/32-rank/4MiB 的直接比较如下，时间单位为 μs：

| 算法 | 100ns phase_delay | 0ns phase_delay | 清零减少的时间 |
|---|---:|---:|---:|
| FullMesh | 215.58712 | 215.38644 | 0.20068 |
| Ring | 269.60696 | 263.47528 | 6.13168 |
| NHR | 286.25138 | 285.25138 | 1.00000 |
| NHR-OneShot | 867.94848 | 866.95344 | 0.99504 |
| RHD | 397.23190 | 396.24058 | 0.99132 |

解释：

1. 多阶段算法确实累计更多人为阶段等待，Ring 最明显。
2. 同时，清零后的算法排序和主要差距仍然存在。
3. 在这个已测 case 中，额外等待只解释小部分差异，不能作为数倍领先的主要解释。
4. 不应把阶段数乘固定时延当作所有 case 的精确预测；事件调度和关键路径会影响实际增量。

证据：[phase-delay 实验目录](scratch/20260909-clos8l4s-32rank-phase-delay-audit/)。

## 5. EnableMultiPath：部分场景的强影响因素

### 5.1 32-rank 全量结果

| 拓扑 | 变快 | 完全不变 | 变慢 |
|---|---:|---:|---:|
| FullMesh-32 | 0 | 20 | 0 |
| Clos8l4s | 0 | 20 | 0 |
| Dragonfly32 | 0 | 20 | 0 |
| Ndfm4x8 | 9 | 9 | 2 |
| Ring32 | 6 | 6 | 6 |
| 合计 | 15 | 75 | 8 |

同一个开关在不同拓扑中产生不同结果。因此可以确认敏感性，不能宣布普遍加速。

### 5.2 Ndfm4x8/4MiB 的代表结果

| 算法 | false，μs | true，μs | 耗时下降 |
|---|---:|---:|---:|
| FullMesh | 65.18368 | 43.50472 | 33.26% |
| Ring | 312.86876 | 167.83276 | 46.36% |
| NHR | 316.73722 | 166.40592 | 47.46% |
| NHR-OneShot | 855.84460 | 855.84460 | 0% |
| RHD | 168.55784 | 168.55784 | 0% |

这里 Ring、NHR 的改善比例更大，但 NHR 仍为 FullMesh 的约 3.83 倍。RHD 自己不变而 FullMesh 加速，因此 RHD/FullMesh 的相对差距反而扩大。这说明不能只观察单个算法是否加速。

### 5.3 A7/144-rank/16MiB：原高耗时中存在很大的配置因素

| 算法 | false，μs | true，μs | 耗时下降 |
|---|---:|---:|---:|
| FullMesh | 73.522146 | 无有效完成结果 | 不可计算 |
| Ring | 859.339302 | 596.578419 | 30.58% |
| NHR | 638.291609 | 79.234594 | 87.59% |
| NHR-OneShot | 4897.305827 | 198.968432 | 95.94% |
| RHD | 1535.562630 | 133.153158 | 91.33% |

解释与限制：

1. 多路径开启后，三种算法发生数量级显著的改善。原高耗时不能全部归为算法固有成本。
2. FullMesh=true 在初始化、仿真时间 0μs 附近失败；台账记录 WSL OOM、进程约 7GiB RSS。它不是一个测得的“通信很慢”结果。
3. 不得拿 NHR=true 的 79.23μs 与 FullMesh=false 的 73.52μs 当作同条件算法排名。
4. 此实验强力支持“单路径设置限制了其他算法”，但无法量化 A7 五种算法全部开启多路径后的完整差距。

证据：[32-rank multipath 汇总](scratch/20260910-32rank-multipath-audit/comparison-summary.json)、[A7 运行台账](scratch/20260909-a7-144rank-multipath-audit/run-ledger.md)。

## 6. PacketSpray：直接解释 Clos 中相对优势被放大的重要证据

### 6.1 必须区分源端 TP 与网络内部选路

- `EnableMultiPath` 控制同一通信使用一个还是多个候选 TP。
- `UsePacketSpray` 影响数据包在网络内部候选路由之间的选择。
- **PacketSpray 不以多个 TP 为必要条件**。一个 TP 的包也可能在中间交换机遇到多个可选出口。
- 多个 TP 不保证每个 TP 的包都会分散；图中有多条路径，也不保证指定目的端口、最短路径约束和路由表下仍有多个候选。

此前“multipath 对 Clos 无效，所以 PacketSpray 大概率也无效”的推断已经被实验推翻。不能继续沿用这一解释。

### 6.2 全量实验结果

以 multipath=true、PacketSpray=false 为对照，只开启 App 和 TransportChannel 的 PacketSpray：

| 拓扑 | 变快 | 完全不变 | 变慢 |
|---|---:|---:|---:|
| Clos8l4s | 13 | 7 | 0 |
| Dragonfly32 | 10 | 0 | 10 |
| FullMesh-32 | 0 | 20 | 0 |
| Ndfm4x8 | 0 | 20 | 0 |
| Ring32 | 0 | 18 | 0 |
| 合计 | 23 | 65 | 10 |

98 个执行 case 全部完成。计数包含极小变化，例如 Clos/Ring/256KiB 仅减少 0.0008μs；“变快”数量不等于显著改善数量。

### 6.3 Clos/4MiB：NHR、RHD 已接近 FullMesh

| 算法 | PacketSpray=false，μs | PacketSpray=true，μs | 耗时下降 |
|---|---:|---:|---:|
| FullMesh | 215.38644 | 176.03328 | 18.27% |
| Ring | 263.47528 | 263.47528 | 0% |
| NHR | 285.25138 | 193.28094 | 32.24% |
| NHR-OneShot | 866.95344 | 866.95344 | 0% |
| RHD | 396.24058 | 192.49310 | 51.42% |

本组的重要性不是 FullMesh 仍第一，而是 NHR、RHD 的改善比 FullMesh 更大，领先幅度显著缩小。

| Clos 数据量 | NHR/FullMesh：关闭 → 开启 | RHD/FullMesh：关闭 → 开启 |
|---|---:|---:|
| 64KiB | 2.981 → 2.908 | 2.651 → 2.435 |
| 256KiB | 1.912 → 1.701 | 2.089 → 1.603 |
| 1MiB | 1.464 → 1.227 | 1.898 → 1.241 |
| 4MiB | 1.324 → 1.098 | 1.840 → 1.094 |

**这直接支持：关闭 PacketSpray 放大了已测 Clos 中 FullMesh 相对 NHR、RHD 的优势，尤其是大数据量**。4MiB 时其他两种算法仅比 FullMesh 多约 9%–10% 的时间。

### 6.4 其他拓扑没有复现同等幅度的改善

1. Ndfm4x8 的 20 个 case 完全不变，包括 FullMesh 43.50472μs、NHR 166.40592μs、RHD 168.55784μs 的 4MiB case。
2. FullMesh-32 和 Ring32 的有效 case 也完全不变。
3. Dragonfly/4MiB 的 NHR/FullMesh 从 2.081 降至 2.068，RHD/FullMesh 从 3.439 降至 3.390，差距收窄有限；Ring 本身反而慢 18.10%。
4. 16 个非 Ring 拓扑×数据量组仍由 FullMesh 最快；三个完整 Ring 组仍由 Ring 最快。最快算法没变，不代表差距没变。

不能从“不变”直接推出“没有路由瓶颈”或“multipath 已经足够”。没有可喷洒候选、路径改变不在关键耗时上等也可能导致不变。

证据：[全量汇总](scratch/20260911-32rank-packetspray-audit/results-summary.md)、[逐 case 结果](scratch/20260911-32rank-packetspray-audit/case-comparison.csv)。

## 7. TA 分段：确认存在交互，但不支持严重压制大消息算法

Ndfm4x8/32-rank/4MiB，固定 multipath=true、PacketSpray=false、phase_delay=0ns：

| 算法 | 16KiB 分段，μs | 64KiB 分段，μs | 256KiB 分段，μs |
|---|---:|---:|---:|
| FullMesh | 46.15572 | 43.50472 | 59.75328 |
| Ring | 168.21876 | 167.83276 | 333.38144 |
| NHR | 166.91804 | 166.40592 | 166.31668 |
| NHR-OneShot | 858.22540 | 855.84460 | 855.24940 |
| RHD | 169.58984 | 168.55784 | 168.33800 |

### 7.1 已观察到的影响

- 16KiB 相对 64KiB：FullMesh 慢 6.09%，其他算法慢约 0.23%–0.61%。
- 256KiB 相对 64KiB：FullMesh 慢 37.35%，Ring 慢 98.64%，其他三种算法改善不足 0.14%。
- 更细分段没有让大消息算法明显追近 FullMesh；更粗分段则明显影响 FullMesh 和 Ring。

### 7.2 代码支持的解释方向

本 case 的 FullMesh、Ring 每任务均为 128KiB：

- 16KiB：8 个 segment。
- 64KiB：2 个 segment。
- 256KiB：1 个实际大小为 128KiB 的 segment，不会填充为 256KiB。

TA segment 分配给单个 TP。任务只剩一段后，失去了在 TA 层通过多段分配到多个 TP 的机会。这与减速结果一致，但具体端口占用未由 TaskTrace 证明。

### 7.3 结论边界

分段有影响，但不能据此说默认 64KiB 让 NHR、OneShot、RHD 数倍变慢。本轮没有改变每 TP 流水深度，不能替代流水深度实验。

证据：[16KiB 实验](scratch/20260910-ndfm4x8-32rank-segment16k-audit/)、[256KiB 实验](scratch/20260910-ndfm4x8-32rank-segment256k-audit/)。

## 8. 算法结构和拓扑为何仍能产生明显剩余差距

### 8.1 总通信量相同，不代表完成时间相同

在已检查的 Ndfm4x8/32-rank/4MiB 输入中，五种算法的全体任务逻辑发送量均为 248MiB，即平均每 rank 7.75MiB；这里是任务发送字节数，不含协议头、ACK 或多跳重复承载。

| 算法 | 任务数 | 阶段数 | 主要通信特点 |
|---|---:|---:|---|
| FullMesh | 1984 | 2 | 每 rank 每阶段面向 31 个目的地，每任务 128KiB |
| Ring | 1984 | 62 | 阶段链长，每 rank 每阶段一个 128KiB 任务 |
| NHR | 320 | 10 | 分阶段、消息大小变化的交换调度 |
| NHR-OneShot | 62 | 10 | 整块 4MiB 树形归约及广播 |
| RHD | 320 | 10 | 递归减半/倍增调度，分阶段改变通信量 |

总量约束只说明“需要搬多少数据”，没有说明数据在哪些端口并行搬运、关键任务何时就绪、何时等待 ACK 或下一阶段。

普通 NHR 不应与 NHR-OneShot 的整块树形流程混为一谈，也不能仅因名称相似就赋予相同瓶颈。

### 8.2 每任务单路径不等于每主机单端口

- FullMesh 即使每个通信对只使用一个 TP，也可能通过大量不同目的地同时使用不同主机端口。
- 其他算法某阶段只面向少数通信对象，未必能用满主机所有端口。
- Ndfm4x8 每主机有 10 条物理连接；FullMesh-32 每主机有 31 条。当前模型下，这些是需要考虑的并行链路资源，不能统一按单条 400Gbps 主机上联理解。
- 但多 TP 和多任务仍共享它们实际经过的端口，不会为每条逻辑流自动创造独占 400Gbps。

### 8.3 路径约束和通信对共同决定可用资源

`UseShortestPaths=true` 会排除非最短绕行。一个目的地只有一条可用最短路径时，增加多路径开关不会自动把所有主机端口用于该任务。

FullMesh 同时面向很多目的地，有机会使用多组不同资源；RHD 等算法的通信配对可能与直连关系吻合，也可能集中经过共享链路。具体效果必须结合实际映射和路由候选分析。

### 8.4 阶段依赖仍然存在

phase_delay=0 仅去掉额外等待。前一阶段的通信未完成时，依赖它的任务依然不能开始。不同算法的尾部任务和阶段关键路径可能造成网络资源空闲。

不过阶段数本身不能直接决定倍数差距，因为每阶段的字节数、并发数和路径长度都不同。

## 9. 尚未通过独立实验确认的候选因素

| 候选项 | 当前检查到的配置/机制 | 为什么值得排查 | 当前结论 |
|---|---|---|---|
| TP 活跃发送深度 | 源码常量为 2 | 大任务与多 TP 小任务的流水方式不同 | 未改变测试；不是两个 segment 必须等 ACK |
| 每 TP 在途包限制 | DefaultMaxInflightPacketSize=1000 | 多 TP 的合计额度可能大于少 TP | 未证明窗口在目标 case 触发 |
| TP/Jetty segment 额度 | 1000 / 512 | 资源限制范围不同于统一主机额度 | 未证明是关键瓶颈 |
| 最短路径及 HASH 策略 | true / HASH | 可用出口和路径集中程度可能不同 | PacketSpray 已测，但未独立改变这些设置 |
| 端到端拥塞控制 | UB_CC_ENABLED=false | 注入与反馈行为可能影响算法差距 | 尚未 A/B；CBFC 仍生效 |
| CBFC 信用和缓冲 | 每队列预留 1MiB、SharedPoolBytes=0 等 | 信用等待、局部排队可能因算法而异 | 未量化；可能帮助或惩罚高并发 |
| 重传关闭 | EnableRetrans=false | 丢包可变成不完成而非恢复 | 更适合解释失败，不能直接解释成功 case 的数倍加速 |

代码索引：[App 属性及任务提交](src/unified-bus/model/ub-app.cc)、[TP 选择](src/unified-bus/model/ub-tp-connection-manager.cc)、[TA 分段](src/unified-bus/model/protocol/ub-function.cc)、[segment 调度](src/unified-bus/model/protocol/ub-transaction.cc)、[TP 窗口与流水](src/unified-bus/model/protocol/ub-transport.cc)、[路由选择](src/unified-bus/model/protocol/ub-routing-process.cc)。当前源码机制还需与实际运行构建版本对应，不能仅凭注释认定历史运行行为。

## 10. 对理论计算和因果结论的修正

### 10.1 不能给所有 FullMesh 流分别分配独占链路带宽

在单上联主机上，大量任务共享同一 400Gbps 出口。将每条流均按独占 400Gbps 计算，会重复使用同一物理容量，可能产生虚假的 N−1 倍优势。

在多端口拓扑上，也必须根据实际端口和路径约束计算聚合资源，不能反过来一律限制为单条上联。正确分析需要兼顾物理容量与调度关键路径。

### 10.2 已经可以说明什么

- A7 原单路径配置下的其他算法高耗时，包含显著的配置影响。
- Clos 原 PacketSpray 关闭条件放大了 FullMesh 相对 NHR/RHD 的领先，且在大数据量上更明显。
- 排名和差距对拓扑、数据量及配置具有条件依赖，不应视为算法的无条件属性。

### 10.3 还不能说明什么

- 不能称所有差距均由 EnableMultiPath 和 PacketSpray 关闭导致。
- 不能根据 A7 失败的 FullMesh=true 推断它的通信时间或最终名次。
- 不能把 TaskTrace 耗时改善直接等同于已观测的 HASH 碰撞消除或队列拥塞缓解。
- 不能把单个 RngRun=10 的结果当作跨随机种子的统计规律。
- 不能将 32-rank 与 A7 的结论未经验证地推广到原 256-rank 所有 case。
- 不能据此宣布真实设备上的 FullMesh 普遍最优；计算、内存、连接规模等模型边界仍需单独核查。

## 11. 适合汇报的总结

> 实验表明，FullMesh 的显著领先是算法通信结构、拓扑资源和 UB 路径配置共同作用的结果。FullMesh 的高并发、少阶段模式更有机会同时利用多条可用链路；关闭多路径或逐包喷洒时，部分其他算法受到更大的性能惩罚，从而放大 FullMesh 的相对优势。A7 开启多路径后，NHR、NHR-OneShot、RHD 的耗时下降约 88%–96%；Clos 开启 PacketSpray 后，4MiB 下 NHR、RHD 与 FullMesh 的耗时差距缩小到约 10%。这些结果说明原始巨大差距具有明确的配置条件，不能全部解释成算法本身的固有优势。同时，部分拓扑对开关完全不敏感，因此剩余差距仍需结合端口并行度、通信配对、阶段关键路径和传输调度理解。
