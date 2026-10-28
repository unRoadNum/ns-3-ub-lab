# ns-3-UB 支持 RoCE 的协议栈与网络模型差距

调查日期：2026-10-12。范围：Zotero 中 UB Base Specification 2.1.0 与 InfiniBand Architecture Volume 1 Release 2.1（2026-07-31），以及本地 `ns-3-ub` 工作树，HEAD `d6aa9e24`。下文规范页码均为印刷页。结论来自规范与活跃源码路径的静态核对，本次没有构建或运行仿真。

建议首期目标为 **RoCEv2 RC 网络仿真**：能正确模拟数据包、控制包、连接隔离、可靠传输、路由、拥塞与反压对完成时间、吞吐和队列的影响。它允许抽象内存执行、预配置连接、用占位数据表示载荷；其覆盖范围可以先限定 IPv4。完整规范合规设备还需满足 IPv6 等额外要求。[^r-format]

现有拓扑、链路时延、队列、缓冲、路由候选、丢包、序号窗口和 DCQCN 算法是可复用基础。主要新增工作是 **RoCE endpoint/QP、操作分包与确认、协议报文/长度适配，以及 Ethernet/IP 对应的流控与拥塞行为**。当前 UB 行为用例能证明相关机制存在，不能代替这些差异的建模。[^c-path][^c-demo]

## 📋 必要新增与可复用部分

| 网络建模内容 | 当前实现 | 支持 RoCEv2 RC 需要的变化 | 为什么影响结果 |
| --- | --- | --- | --- |
| 操作分包与确认 | WQE → UB TA segment → RTP；Write/Send 有 TAACK，Read 按 TA 段请求 | 独立定义 RC Write/Send/Read 的请求、响应、ACK、NAK及完成规则 | 决定正反向包数、ACK流量、短流延迟、Read吞吐 |
| QP 状态与绑定 | 不同 Jetty 可按 peer/priority 复用 TP；PSN/CC状态按 TP | QP pair 身份；每 QP 的序号、在途请求、重试与发送速率；工作负载显式绑定 QP | 决定流间顺序、阻塞、拥塞反馈与公平性 |
| 报文及线上占用 | 已有 IPv4/UDP，但内外仍含 UB DLH/NH/TP/TA | Ethernet + IP + UDP + BTH及按操作出现的扩展头；准确头长、padding、ICRC/FCS、帧间隔 | 决定链路利用率、队列字节、控制反馈时延与PFC触发 |
| MTU | 固定 4096 B TP payload；64 KiB默认 TA分段 | 可配置 RC payload PMTU，并检查承载网络包长；按首/中/尾/only包分别计长 | 避免把 payload MTU 当IP/Ethernet MTU，避免继承UB分段 |
| 路由与流分类 | 候选路由/ECMP已实现，解析 UB头和物理端口关联信息 | 目的 IP 转发；UDP目的端口4791；每有序QP稳定的UDP源端口；DSCP/PCP → traffic class/priority | 决定路径冲突、乱序与优先级隔离 |
| ECN/CNP与调速 | UB NH.FECN → UB CNP → TP级 DCQCN | IP ECT/CE → RoCE CNP → 对应 QP 的速率；按所研究的队列范围标记 | 决定反馈粒度、反馈RTT、流间公平性和多优先级干扰 |
| Ethernet反压 | CBFC默认；已有PFC阈值策略，但用UB credit帧传暂停状态 | 研究PFC部署时补8优先级暂停状态、控制帧占用、暂停时序，并按目标加入timer/refresh | 决定headroom、暂停持续时间、HOL阻塞及拥塞丢包 |
| Fabric/缓冲/丢包 | 链路序列化与传播、VOQ、reserve/shared/headroom、overflow drop已存在 | 复用并参数化目标交换机的队列、调度、缓冲政策；调整协议解析和计费 | 无须从零重建fabric；交换机模型选择仍影响协议比较 |

各行源码与规范依据见后续分析。这里的“需要”指能支撑相应网络结论的模型能力；PFC、ECN/DCQCN等部署策略可按研究目标启用。

## 🔧 操作与可靠传输需要单独建模

### Write/Send 的额外 UB 事务响应会改变流量

当前 `ub-transaction-rules.cc:28–70` 为普通 Write/Send 指定 TAACK 且默认需要事务响应。目标执行完成后，`UbTransaction::BuildTransactionResponse` 构建独立 RESPONSE segment，重新进入 RTP。收到 TAACK 本身又经过 `RecvDataPacket` 的传输确认路径；请求端的 WQE 不能仅凭原请求的 TPACK 完成。[^c-operation]

普通 RC 对 Write/Send 使用 ACK/AETH 确认，支持累积和合并确认。RoCE网络路径应以这些确认完成操作；ACK频率和调度可以是配置策略。不能在其中继续附带 UB TAACK 的往返。这个区别即使在不模拟真实内存的情况下，也直接影响完成延迟和控制包负载。[^r-ack]

### Read 的请求数、响应确认和 PSN 都不同

当前默认 TA segment 是64 KiB；`UbJetty::PrepareNextWqeSegment` 对 Read也按它切分。每段产生一个零载荷请求，目标响应再按4096 B分包。[^c-read]

例如单次 **1 MiB Read、PMTU=4096 B、正常无丢包**：

| 模型 | 正向 Read 请求 | 反向数据响应 | 确认方式 |
| --- | --- | --- | --- |
| 普通 RoCE RC 单个 Read 操作 | 1个 | 256个（first 1、middle 254、last 1） | first/last含AETH；数据响应本身确认请求 |
| 当前 UB 默认64 KiB事务分段 | 16个 | 合计256个数据包 | 每段作为TA响应走RTP，其接收还生成独立TP确认 |

RoCE Read还会为预期的数据响应预留PSN范围：请求PSN为`p`，这个例子的响应使用`p..p+255`，后续请求从`p+256`继续。普通RC正常路径没有为每个Read响应额外回送独立transport ACK。应用如果希望拆成16个64 KiB Read，应由workload表达。[^r-read]

因此，应先定义RoCE操作的网络行为，再复用WQE/任务提交和完成通知的通用部分。UB transaction层的响应、TASSN和保序规则不宜整体套入RoCE。Atomic若纳入工作负载，只需要正确的请求/响应长度和处理延迟模型；数值执行与内存原子性不是这个网络支持目标的前提。

### 普通 RC 的可靠性范围

可复用现有24位序号运算、在途窗口、GBN机制和事件定时器；需要按RC调整ACK/NAK、重复包处理、Read请求/响应状态、重试终止及任务失败通知。当前 `EnableRetrans` 默认关闭，超时重试耗尽路径存在 `NS_ASSERT`，不能直接作为RoCE任务失败的模型。[^c-reliability]

普通RC遇到缺序请求，会拒绝推进并发sequence-error NAK，使用重试恢复；正常ACK可合并。UB SELECTIVE/TPSACK和逐包喷洒适合作为另行声明的扩展研究，不能自动进入普通RC支持范围。[^r-reliability]

## 🔗 连接与报文需要改变的最小边界

### 每 QP 的状态与实际队列调度

`UbApp` 为每个任务建Jetty，但默认TP检索键为`BY_PEERNODE_PRIORITY`，连接管理器可以复用已有TP；DCQCN对象也绑定在TP。两个同端点、同priority任务因此可能共享PSN和拥塞状态。UB规范本身允许多initiator/target共享TP channel；普通RC QP的网络模型要单独表达连接关系。[^c-qp][^u-transport]

最小QP只需保存本地/对端身份、PSN、请求/响应在途状态、重试参数和CC状态。连接可在仿真开始前配置为ready。同一QP多个任务共享状态，不同QP独立；多个QP还应通过端口调度共享物理带宽。只有建立多个身份对象，而仍合并发送/反馈状态，不足以研究多流公平性。

### 网络字段与占用准确，字段数值按目标抽象

当前活跃解析顺序为`UB DLH → UB NH → IPv4 → UDP → UB TP → UB TA/扩展头`。已有ns-3 IPv4/UDP代码可利用，但UDP目的端口来自物理目标端口，IP TOS置0。RoCEv2应使用自己的封装和分类规则。[^c-packet]

参与转发、传输或拥塞处理的字段至少包括IP src/dst、UDP源熵/目的端口、DSCP/ECN、优先级、opcode、DestQP、PSN、ACK/NAK信息、请求长度。地址/rkey的实际权限语义可抽象；相应RETH等扩展头的字节占用仍需按包型计入。BTH、RETH、AETH分别为12、16、4 B，首/中/尾包携带的扩展头不同；padding、ICRC和FCS也参与占用。[^r-format][^r-length]

应区分payload bytes、packet/frame bytes与wire发送时间：例如无VLAN的IPv4满4096 B Read response middle，IP包为4140 B，含MAC头/FCS的Ethernet帧为4158 B；first/last再多4 B AETH。preamble和IFG按选定的链路计费口径另算，避免遗漏或重复计算。[^r-length]

`UbPort`目前按`Packet::GetSize()`做序列化，默认IFG为0；DCQCN sender则收到`descriptor.progressBytes`并据此pacing。新增RoCE模型需要明确速率是payload rate还是wire rate，并用一致的字节口径调度和统计；UB flit/NOB/credit机制只应用在其对应模型中。[^c-wire]

### ECMP 与 Ethernet 优先级

路由候选生成、哈希和拓扑工具可以复用。普通connected QP中有序报文保持稳定UDP源端口；源端口是ECMP熵信息，目的端口固定4791，不对应物理出口编号。目的IP用于查找候选出口，具体哈希字段可以作为交换机策略配置。[^r-ecmp][^c-routing]

当前UB priority0数据在转发入口被拒绝，业务通常使用1..15 VL；Ethernet使用0..7优先级。内部队列编号可以继续复用，但需要明确DSCP/PCP、traffic class和PFC priority的映射，覆盖priority0，并让数据、ACK、CNP按各自类别调度。跨L3子网时，出口链路的L2优先级映射也影响PFC保护。[^c-routing][^r-qos]

## 📉 拥塞、反压与交换机建模

### ECN/CNP 层和反馈粒度

当前DCQCN数值控制环已有标记、CNP抑制、降速、alpha、按时间/字节恢复及pacing；复用价值很高。但`UbSwitchDcqcn::MaybeMarkPacket`修改UB NH.FECN，接收端构造UB TP/CNP消息；状态按TP维护。RoCEv2的对应路径是IP ECT/CE、独立RoCE CNP、CNP定位到被反馈QP。RoCEv2不使用IB BTH FECN/BECN作为其IP拥塞信号。[^c-cc][^r-cc]

RCM是规范的optional normative功能，DCQCN是可选算法，并非规范固定算法。首期若以典型DCQCN部署为目标，应适配已有算法的字段和QP上下文，并明确CNP生成频率、真实反馈包长度、网络调度及丢失行为。[^r-cc]

还有一个独立的队列粒度问题：当前`GetOutPortQueueBacklogBytes()`聚合该出口所有VL与本地控制包。单TC实验可以明确使用这种出口总积压策略；模拟多优先级隔离时，需要提供按`outPort + traffic class`取积压、阈值和标记的能力，以及相应队列调度。不能让其他TC的积压无条件标记当前RoCE队列。[^c-queue]

### PFC 的补齐按研究目标分层

UB规范的原生链路反压是credit-based flow control。当前默认CBFC；PFC_FIXED/DYNAMIC/DYNAMIC_PAPER已经有阈值、pause/resume及headroom基础，但发的是UB control credit packet，用0/最大credit表达暂停/恢复。[^u-flow][^c-pfc]

如果目标只覆盖阈值导致的暂停，可采用抽象PFC模型，并校正控制帧占用、优先级和传播/生效延迟。若要研究完整PFC暂停行为，则增加Ethernet的8优先级enable/quanta、按链路速率递减的pause timer、到期恢复及refresh。尤其在pause/resume丢失、headroom不足和长时间暂停的研究中，当前只靠状态变化发帧的模型会改变结果。完整MAC帧互通仍可按网络目标抽象。

headroom应覆盖反馈传播/生效期间继续抵达的in-flight bytes及正在发送的数据帧。现有reserve/shared/headroom与入口admission可复用，需按实际速率、链路延迟、包长和阈值校准。RoCEv2规范推荐低丢包网络，PFC是典型实现手段，也允许其他方法；可靠传输仍需处理丢包。应支持按目标选择PFC部署或无PFC部署。[^r-qos][^c-queue]

### 通用 fabric 能复用，交换机政策按实验选择

VOQ、缓冲记账、调度、入口overflow drop和链路传播可作为公共fabric机制。VOQ不是所有Ethernet交换机唯一结构；若要模拟特定交换机或比较HOL/PFC效应，应明确是否使用该VOQ抽象、出口队列如何分TC，以及共享缓冲策略。现有机制的存在不能替代目标设备的参数校准。[^c-queue]

UB可靠重路由可保存和重放在途包，并在receipt时释放备份；RoCE普通IP网络的故障恢复应由所选路由变化、网络丢包和RC重试模型表达。这个UB恢复路径不宜作为RoCE默认网络能力。[^c-fault]

## 🧩 可选扩展与本次范围之外的部分

| 项目 | 何时添加 | 最小网络抽象 |
| --- | --- | --- |
| RNR / 接收资源不足 | 研究Send或Write-with-immediate的接收瓶颈 | 接收槽位计数、RNR NAK、等待与retry；无需真实RQ内存 |
| outstanding Read/Atomic限制、endpoint处理能力 | 研究读密集或端点瓶颈 | 在途操作上限、处理延迟、服务速率；无需RNIC内部细节 |
| IPv6 | 需要对应地址/路由或头长比较 | 地址、40 B基本头、ECN与转发行为 |
| RoCEv1 | 研究L2 RoCE | 独立EtherType/GRH封装和L2转发范围 |
| TCP/UDP混合、ETS/QoS | 研究收敛Ethernet和跨TC干扰 | 相应流量、分类、调度与缓冲政策 |
| 选择性恢复、逐包喷洒、特殊路由/CC算法 | 明确研究协议扩展或其他部署 | 单独定义丢包、乱序、反馈及恢复规则 |
| MRC | 明确研究本版Annex A21 | MRC QP/报文、多路径熵、SACK可靠性、窗口CC等独立模型 |

RNR会影响网络，但只有模拟接收资源瓶颈时才有必要引入。完整verbs API、MR注册/页表/rkey权限、真实内存值、CAS/FAA数值执行与线性化、CQ轮询、中断、OS驱动、PCIe/DMA、连接管理握手和PHY/FEC均不属于首期网络支持。固定长度字段和执行时间可用于相应网络开销；CRC数值计算只在错误检测细节或线上互通成为目标时增加。[^r-reliability][^c-scope]

本次RoCE规范包含Annex A21 **MRC（Multipath Reliable Connection）**，它是独立的新QP类型。其Write/Write-with-immediate限定、逐包熵、多路径乱序、独立SACK可靠性、NSCC窗口拥塞控制等规则，不能倒灌为普通RC默认。UB已有多路径/选择性恢复可供机制复用；MRC仍需单独报文和状态规则。[^r-mrc]

## 🛠️ 建议实现顺序与验证目标

以下为设计建议，尚未实施：

```mermaid
flowchart LR
    accTitle: RoCE Network Model Boundaries
    accDescr: UB and RoCE use separate endpoint protocol models while reusing common fabric mechanisms. Ethernet PFC is a deployment option on the RoCE side.
    workload["任务与流量编排"] --> ub_endpoint["UB Jetty / TA / TP"]
    workload --> roce_endpoint["RoCE QP / 操作 / RC"]
    ub_endpoint --> ub_adapter["UB 报文与流控"]
    roce_endpoint --> roce_adapter["RoCE 报文 / ECN / 可选PFC"]
    ub_adapter --> fabric["公共拓扑 / 路由候选 / 队列 / 链路"]
    roce_adapter --> fabric
    fabric --> metrics["完成时间 / 吞吐 / 排队 / 控制开销"]
```

1. **先做IPv4 RoCEv2 RC核心**：QP与任务绑定、操作包型、PMTU、请求/响应/ACK/NAK、丢包恢复、重试终止、准确报文长度和ECMP。验收单Write/Send无额外UB事务响应；1MiB单Read为1请求/256响应且PSN正确；数据、ACK、Read响应各自丢失后按RC规则恢复或报告失败。
2. **适配ECN/CNP和已有DCQCN**：状态按QP、反馈走网络、标记取目标队列、pacing计费一致。验收两个同端点同priority的独立QP可分别降速；只拥塞一条路径时反馈定位正确；重传和控制开销进入其相应调度/统计。
3. **按部署目标接入PFC与QoS**：复用阈值/缓冲，增加所需Ethernet暂停时序。验收只暂停目标priority；其他priority仍进展；timer到期、refresh及足够/不足headroom下的丢包和RC恢复符合所选模型。
4. **扩大工作负载和部署范围**：长短流、公平性、incast、多TC、不同QP数量，然后按需要加入RNR、IPv6或MRC。QP数量作为显式变量，不把一个flow/task强行等同于一个QP。

这一顺序先使网络模型的包数、确认和状态粒度成立，再评估拥塞策略；实际代码复用量需要后续接口设计。`UbSwitch`、`UbPort`和transport当前均依赖UB解析，不能预先承诺只加报文头即可完成支持。

## 📚 证据与核对边界

本次通过Zotero Desktop本地只读API定位条目和附件，使用`pdftotext`抽取原文并核对章节。源码按本地活跃调用链核对；没有更新远端分支。本地main落后origin/main 4个提交，本结论适用于上述本地HEAD及当前工作树。

已有`scratch/20261010-rdma-roce-behaviors/`记录四组UB行为演示；它在当前工作区未跟踪。这些历史结果展示操作方向、RTP丢包恢复、暂停事件与UB FECN/DCQCN反馈，本次没有重跑，也没有将它们作为新增RoCE模型的验证。新的验收场景是建议，尚无实现或运行结果。[^c-demo]

[^r-format]: [IBTA Vol1 Release2.1，本地RoCE PDF](/Users/ytxing/Zotero/storage/2J5MWFUK/RoCE.pdf)，Zotero item `9R68WUMZ` / attachment `2J5MWFUK`；A17.2.4 p.2114，A17.3 pp.2115–2120；RoCEv1见A16.3 pp.2096–2097。
[^r-length]: 同上，§5.2.13 p.188；§9.2/Fig.67 p.266、Table38 p.268；§9.3.3 p.275、§9.3.5 p.277；§9.7.3.4 p.333；A17.3 pp.2115–2120。4158 B例为这些头长和payload长度的直接加和，不含VLAN/preamble/IFG。
[^r-ack]: 同上，§9.7.2 pp.327–328，§9.7.5.1.2 pp.349–350，§9.7.5.1.6 pp.361–362，§9.7.5.1.8 p.363。
[^r-read]: 同上，§9.4.4 pp.292–293、Fig.79；§9.7.3.1 pp.329–330；§9.7.5.1.3 pp.350–351；§9.7.5.1.9 pp.363–364。
[^r-reliability]: 同上，§9.7.1 pp.324–326；§9.7.4.1.2 pp.339–342；§9.7.5.1.4 pp.353–358；§9.7.5.2.8 pp.369–372；§9.7.6.1.2–3 pp.377–382。
[^r-ecmp]: 同上，A17.3.2.1–2 pp.2118–2119；A17.9.4 pp.2132–2133；目的端口4791数值亦见本版A21.3.5.5.2 p.2259。
[^r-cc]: 同上，A17.3.1 ECN pp.2116–2118；A17.4.8 p.2124；A17.9.3 pp.2131–2132、Fig.361。降速/恢复参数在规范范围之外。
[^r-qos]: 同上，A17.4.2 pp.2121–2122；A17.4.9 p.2124；A17.9.1–2 pp.2130–2131。这里的PFC详细timer/refresh为对应Ethernet机制的建模建议；未将IBTA附录表述为IEEE 802.1Qbb逐条合规审计。
[^r-mrc]: 同上，A21.1 pp.2228–2230；A21.2.2.2 pp.2232–2235；A21.3.5.5 pp.2258–2259；A21.4 pp.2269–2270；A21.6 pp.2284–2285。这里“可选扩展”指项目范围选择，不宣称整篇A21含有Optional Normative标记。
[^u-transport]: [UB Base Specification2.1.0 clean PDF](/Users/ytxing/Zotero/storage/QCXT7Z94/UB-Base-Specification-2.1.0-en-clean.pdf)，Zotero item `5ZS65M92` / attachment `QCXT7Z94`；§6.1 pp.181–182，§6.4.2 pp.195–218，§6.6.1 p.220。
[^u-flow]: 同上，§4.6 pp.139–142，按VL的credit flow control。
[^c-path]: [ub-app.cc](../model/ub-app.cc) `437–489`；[ub-transaction.cc](../model/protocol/ub-transaction.cc) `855–916`；[ub-transport.cc](../model/protocol/ub-transport.cc) `856–888,2353–2391`；[ub-switch.cc](../model/ub-switch.cc) `717–742,819–881`；[ub-port.cc](../model/ub-port.cc) `790–911`。
[^c-operation]: [ub-transaction-rules.cc](../model/protocol/ub-transaction-rules.cc) `28–70`；[ub-transaction.cc](../model/protocol/ub-transaction.cc) `1955–2040`；[ub-transport.cc](../model/protocol/ub-transport.cc) `1343–1360,2353–2391`。
[^c-read]: [ub-datatype.h](../model/ub-datatype.h) `39–40`；[ub-function.cc](../model/protocol/ub-function.cc) `1174–1181,1331–1347`；[ub-transport.cc](../model/protocol/ub-transport.cc) `42–76`。
[^c-reliability]: [ub-transport.cc](../model/protocol/ub-transport.cc) `35–36,225–283,2220–2298`；[ub-retrans.cc](../model/protocol/ub-retrans.cc) `216–256,1201–1224`。
[^c-qp]: [ub-app.h](../model/ub-app.h) `134,138`；[ub-app.cc](../model/ub-app.cc) `437–489`；[ub-tp-connection-manager.cc](../model/ub-tp-connection-manager.cc) `173–241`；[ub-dcqcn.cc](../model/protocol/ub-dcqcn.cc) `128–139`；[ub-transport.cc](../model/protocol/ub-transport.cc) `1908–1909`。
[^c-packet]: [ub-port.cc](../model/ub-port.cc) `935–972`；[ub-transport.cc](../model/protocol/ub-transport.cc) `1043–1163`；[ub-switch.cc](../model/ub-switch.cc) `1215–1227`。
[^c-routing]: [ub-switch.cc](../model/ub-switch.cc) `994–996,1264–1273`；[ub-routing-process.cc](../model/protocol/ub-routing-process.cc) `70–93,806–827`；[ub-transport.h](../model/protocol/ub-transport.h) `305–317`。
[^c-wire]: [ub-port.cc](../model/ub-port.cc) `170–173,637–684,805–808`；[ub-transport.cc](../model/protocol/ub-transport.cc) `744–748`；[ub-dcqcn.cc](../model/protocol/ub-dcqcn.cc) `594–626`。
[^c-cc]: [ub-dcqcn.cc](../model/protocol/ub-dcqcn.cc) `263–280,387–400,416–452,531–570,630–675,727–808`；[ub-transport.cc](../model/protocol/ub-transport.cc) `892–945,1564–1583`。
[^c-pfc]: [ub-switch.cc](../model/ub-switch.cc) `59–72`；[ub-pfc.cc](../model/protocol/ub-pfc.cc) `225–282,355–405`；[ub-datalink.cc](../model/protocol/ub-datalink.cc) `24–52`。
[^c-queue]: [ub-queue-manager.cc](../model/ub-queue-manager.cc) `158–175,415–434,439–500,576–586`；[ub-switch.cc](../model/ub-switch.cc) `973–1005`；[switch-buffer-architecture.md](switch-buffer-architecture.md)。
[^c-fault]: [ub-link.cc](../model/ub-link.cc) `67–71,186–225`。
[^c-demo]: [ROCE-UB-COMPARISON.md](../../../scratch/20261010-rdma-roce-behaviors/ROCE-UB-COMPARISON.md)；[VALIDATION.md](../../../scratch/20261010-rdma-roce-behaviors/VALIDATION.md)。相对路径从本文件所在目录解析。
[^c-scope]: [README.md](../../../README.md) 项目概述，明确项目对硬件内部细节、物理层、控制面、内存管理和安全策略的建模边界。
