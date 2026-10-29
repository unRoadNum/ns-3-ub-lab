# RoCEv2 RC 首版收尾记录

_2026-10-29；分支 `feat/roce-model`；集成实现 `d3fe0cdc`，集成收尾 `98ba72a2`。_

首版任务 01–10 已完成。正式入口可运行混合操作、多个队列对（QP）及拥塞和故障场景，并报告操作结果、完成时延与网络开销。本文汇总交付和验证；配置、接口与模型细节见 [RoCE 模型指南](../../src/roce/doc/roce-model.rst)。

## 📦 已交付功能

| 范围 | 最终行为 | 实施依据或记录 |
| --- | --- | --- |
| 网络接入与 RC Write（01–03） | 独立 RoCE 端点、交换机和 QP；IPv4/UDP 承载；单包及分段 Write、累计确认、重放、超时与有界失败、QP 关闭和释放 | [架构决定](../adr/0027-add-roce-rc-with-shared-network-resources.md)、模型指南 |
| 共享交换资源（10） | RoCE 与 UB 共用 VOQ、缓冲、headroom 和 SP/DWRR 仲裁；各协议处理自身报文与可靠传输状态 | [任务 10 收尾](roce-ticket-10-closeout.md) |
| Send（04） | 按 RC 规则完成消息传输，使用抽象接收资源接口 | [任务 04 收尾](roce-ticket-04-closeout.md) |
| Read（05） | 一个请求产生分段响应，支持后缀重试、响应重放和完成去重 | [任务 05 收尾](roce-ticket-05-closeout.md) |
| CAS / Fetch-and-Add（06） | 64-bit Atomic 请求及原值响应；pending 或响应丢失后重试时只执行一次 | [任务 06 收尾](roce-ticket-06-closeout.md) |
| ECN/CNP/DCQCN（07） | 交换机 ECN 标记、按 QP 反馈、发送速率降低和恢复、实际帧线速计费 | [任务 07 收尾](roce-ticket-07-closeout.md) |
| Ethernet PFC（08） | 八个优先级的暂停、恢复、刷新与到期；控制帧实际排队和占线 | [任务 08 收尾](roce-ticket-08-closeout.md) |
| 混合操作与并行验收（09） | 多源、多 QP、五种操作；四种 PFC/DCQCN 开关组合；真实链路故障、MTU 检查、owner 上下文和成对 QP 释放 | [任务 09 收尾](roce-ticket-09-closeout.md) |

正式入口为 `openusim-network-example`，通过 `--NetworkProtocol=ROCE_V2` 选择整网 RoCE，默认使用现有 UB 入口。提供的混合用例位于 `src/roce/examples/cases/mixed/`。

`RESULT` 报告每个操作的状态和完成时延（FCT）。`PORT` 统计各跳实际发送的帧、帧字节、wire bytes 和占线时间，包含控制帧及重传；wire bytes 在每帧字节数上加 20 字节时间。`ENDPOINT`、`SWITCH` 和 `FAULT` 提供执行、反馈、丢弃、故障及释放证据。这些链路统计与应用有效吞吐量分别解释。

## ▶️ 运行与复核

以下命令在仓库根目录执行，适用于本次 macOS arm64/default 构建，已启用 RoCE、MPI、MTP、tests 和 examples。其他构建配置参见模型指南。

```bash
ninja -C cmake-cache -j4
build/src/roce/examples/ns3.44-openusim-network-example-default \
  --NetworkProtocol=ROCE_V2 --case-path=src/roce/examples/cases/mixed
build/utils/ns3.44-test-runner-default --suite=roce-network-example --verbose
```

系统验收自动运行已编译的 SERIAL、MTP（两线程）、MPI（两进程）和 HYBRID（两进程、每进程两线程）模式。MPI 接口使用 granted-time-window，HYBRID 使用对应的混合接口。每个模式覆盖混合操作、控制开关组合、双向 QP 关闭、4096-byte PMTU、故障、owner 检查和资源释放。

八个协议单元测试分别通过以下现有套件复核：`roce-single-write`、`roce-write-recovery`、`roce-send-receive`、`roce-read-recovery`、`roce-atomic-replay`、`roce-switch-fabric`、`roce-dcqcn`、`roce-pfc`。调用格式为 `build/utils/ns3.44-test-runner-default --suite=<名称> --verbose`。

## ✅ 验证结果

本次整体收尾重新执行了全量 Ninja 构建、八个 RoCE 单元测试套件和四模式系统验收，全部通过。源码与测试配置采用集成提交的实现。

任务 09 已执行的更广回归见其[收尾记录](roce-ticket-09-closeout.md)：

| 验证 | 结果及适用范围 |
| --- | --- |
| 四模式系统验收与 `MallocScribble=1` | 全部通过；此次重新运行常规四模式验收 |
| UB 定向回归 | 七个 unit/lifecycle/rerouting 套件通过 |
| 并行回归 | 六个远程事件、owner 和因果/链路顺序套件，四个 UB MPI/HYBRID launcher 套件通过 |
| 全量串行单元测试 | 185/186，零崩溃；`pcap-file` 因缺少 `src/network/test/known.pcap` 失败 |
| UB 完整系统套件 | 32 个子用例通过后，本地/MPI canonical 对比失败：任务 12、14 在 2653/2658 ns 的完成顺序相反；旧 MPI 库复现同一差异，各模式的新旧输出分别一致；剩余七个场景独立执行通过 |
| 通用 `mpi-example-simple-2` | 当前模块选择未生成 `simple-distributed`，未执行；UB 与 RoCE 的实际 MPI 进程验收已执行 |

本轮日志和命令位于本地 `.scratch/roce-rc/validation/overall-closeout-20261029/`。任务 09 的原始日志、旧 MPI 库对照和独立复审记录位于 `.scratch/roce-rc/validation/ticket09-integration/`。这两个目录按仓库约定存放工作区证据；版本库保存本文和各任务收尾记录。

## 📌 模型范围与后续工作

默认目标执行器返回抽象执行结果。完整内存注册与权限（MR）、接收队列（RQ）、完成队列（CQ）、RNR 及真实内存数值读写属于后续扩展；Atomic 的网络执行去重与真实数值运算分别建模。当前 MTU 验证针对已知静态路径，动态 PMTU、动态路由和外部 RNIC 互操作也属于后续工作。

有限观察时段内未结束的操作报告 `STALLED`。强逐包 CNP 标记下已有较大负载在观察结束时仍停滞的记录，后续需要单独研究其进展和收敛条件。

后续任务 11 为 DCQCN 论文复现实验，目前暂缓。已完成的机制验收支持本文所列实现行为；论文条件对应、收敛时间、公平性和利用率仍待实证验证。它们需要在后续实验中明确对照条件、测量定义及重复策略。

工作区的 `scratch/20261010-rdma-roce-behaviors/` 是早期 UB 行为演示，采用 UB 协议路径。正式 RoCE 配置及验收入口使用上述 `src/roce/` 路径。

## 📚 Knowledge Sources

- [ADR 0027](../adr/0027-add-roce-rc-with-shared-network-resources.md)：首版架构、协议职责与共享资源边界。
- [RoCE 模型指南](../../src/roce/doc/roce-model.rst)：当前配置、协议行为、指标定义、规范来源与模型限制。
- 任务 04–10 收尾记录：各操作、反馈控制、共享交换资源及集成验收的实际交付证据。
