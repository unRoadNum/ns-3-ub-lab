# RoCE Task 12：RC 规范审计修复收尾

完成日期：2026-10-29。分支：`feat/rocev2`。
实现提交：`d51eecbecdc94ca7c81766516ee2980e169e8f12`。
修复前提交：`ddce2897bfd5d306cfe7c6da79907fee0038d449`。

本任务修复本轮审计确认的 F01–F13（F01 为 P1，其余为 P2），以及两轮复审提出的 7 项跟进问题。实现沿用 RoCE transport、BTH codec、QP 状态和发送队列路径；新增 `roce-conformance` 套件，并补充既有 Read、Write、Send 和 DCQCN 回归。公开行为见 [模型指南](../../src/roce/doc/roce-model.rst)。

## 审计问题与修复结果

| 编号 | 修复后的行为 | 验收结果 |
| --- | --- | --- |
| F01 | Read First 接受递增前 MSN；Last/Only 校验并推进显式确认 | First/MSN0 和 First/MSN1 对照均为一次请求、一次成功完成、768 字节；混合操作流水回归通过 |
| F02 | Write First/Middle 的负载长度为完整 PMTU | PMTU256 下的短 First 和短 Middle 均返回 Invalid Request NAK（`0x61`），执行数为 0 |
| F03 | Write Last 的负载长度为 1..PMTU；零字节消息使用 Only | 零 Last 返回 `0x61`、执行数为 0；Only0 合法对照通过 |
| F04 | 首次未来 PSN 返回 Sequence Error NAK（`0x60`）；按期望包恢复情况重置抑制状态 | 首 gap 有响应，后续 gap 被抑制；此前执行结束后发送、纠正包替换未发送 NAK 的用例通过 |
| F05 | 跨操作类型的非法分段序列返回 `0x61` 并终止该 QP | Send First 后的 Write Middle 不执行；后续纠正包不能使非法消息完成 |
| F06 | 重复已完成 Send/Write 的 ACK 使用最新完成请求 PSN 和当前 MSN | 两次新 Write 后重传第一次，ACK 为 PSN1/MSN2，执行数仍为 2 |
| F07 | Read 重试接受由原始完整响应包组成的子集，使用原 PSN、opcode 和 payload | 中间 256 字节子集仅返回 Middle/PSN1；512 字节后缀返回 Middle/PSN1、Last/PSN2，执行数为 1 |
| F08 | Write/Read 的 API admission 长度上限为 2^31 字节（含边界） | 两种操作均接受 2^31，拒绝 2^31+1；用例在传输前销毁仿真 |
| F09 | 接收端解码 BTH TVer，并仅接受版本 0 | TVer1：drops=1、executions=0、acks=0 |
| F10 | 接收端核对 QP P_Key 的 partition ID 和 membership；协议包使用配置的 P_Key | invalid、partition 不匹配、双方 limited membership 均被拒绝；匹配且一方 full membership 的对照通过 |
| F11 | 接收端验证 IPv4 头校验和 | 错误 checksum：drops=1、executions=0、acks=0；合法对照成功 |
| F12 | 新 Atomic 请求的地址对齐错误返回 `0x61` | 非对齐 CAS 的执行数为 0，观察到 `0x61`；既有 Atomic 重复重放回归通过 |
| F13 | 启用拥塞管理时，CE CNP 同时触发降速和 CNP 反馈 | rate_events=1、cnps=1；CE Write 对照仍生成 CNP |

接收端通过现有控制发送路径排队协议 NAK。Invalid Request NAK 在此前完整操作及结果发送后提交，再使 QP 进入错误状态；出口背压期间保留待发送响应。重复错误请求按 C9-115 静默处理，原始错误 NAK 丢失时，请求端可最终报告 `RETRY_EXHAUSTED`。

## 复审跟进修复

1. Read 重放的 AETH 插入当前 MSN；后续操作改变 MSN 后，重复 Read 仍返回原始数据。
2. 活动 Read 重试范围合并重叠部分，排队处理不相交子集；范围之间不插入未请求的响应包。
3. 请求端接受已发出部分分段所对应的致命 NAK，即使后续分段仍受出口背压阻塞。
4. 重复已完成 Write 的 First/Middle 也能触发最新完成 PSN/MSN 的 ACK，且不再次执行。
5. 多个 QP 就绪时，同步 trace 或错误完成回调触发 Dispose 后，发送循环立即停止。
6. 待发送的重复 ACK 独立于已过期的重放记录；关闭中的 QP 在 ACK 提交后自动释放。
7. 发送 Sequence NAK 期间，同步回调替换的待发送 NAK 继续有效，新的 Invalid Request NAK 能发送并终止 QP。

最终独立只读复审的 Spec 和 Standards 两轴均为 0 项剩余问题。复审结论限于本任务的差异和列明验收要求。

## 最终验证

在本机 macOS/arm64 的现有 Ninja/C++ 构建环境完成全量构建，退出状态为 0。随后在 2026-10-29 17:56–17:57（UTC+08:00）串行运行以下 10 个套件，全部通过。

| 套件 | 通过用例数 |
| --- | ---: |
| `roce-conformance` | 32 |
| `roce-single-write` | 8 |
| `roce-write-recovery` | 12 |
| `roce-send-receive` | 23 |
| `roce-read-recovery` | 46 |
| `roce-atomic-replay` | 57 |
| `roce-switch-fabric` | 22 |
| `roce-dcqcn` | 44 |
| `roce-pfc` | 37 |
| `roce-network-example` | 4（SERIAL、MTP、MPI、HYBRID） |

四种网络模式均通过混合操作、故障和 owner 清理验收。三个修复后复现程序也再次退出 0，输出符合审计问题表中的期望值。复现程序的退出状态表示运行完成，符合性结论来自输出值与审计验收条件的比较。`git diff --check` 通过。

执行命令：

```sh
ninja -C cmake-cache -j 6
for t in roce-conformance roce-single-write roce-write-recovery roce-send-receive \
         roce-read-recovery roce-atomic-replay roce-switch-fabric roce-dcqcn \
         roce-pfc roce-network-example; do
  ./build/utils/ns3.44-test-runner-default --test-name="$t" --verbose || exit 1
done
.scratch/roce-rc/validation/spec-audit-20261029/rc-repro-fixed all
.scratch/roce-rc/validation/spec-audit-20261029/read-repro-fixed --case=all
.scratch/roce-rc/validation/spec-audit-20261029/wire-repro-fixed
```

本地证据目录为 `.scratch/roce-rc/validation/spec-audit-20261029/`，按仓库任务跟踪约定仅存于开发工作区：

- `report.md`、`page-map.json`：原始发现、规范条款及页码映射。
- `closeout-full-build.log`、`closeout-validation-runs.json`、`*-closeout.log`：最终构建、命令、退出状态和结果。
- `fixed-repro-runs.json`：复现程序的编译和链接参数；本轮复用这些程序，通过动态库运行最终实现。
- `review-*.log`：复审跟进修复的红绿对照；`final-readonly-review.md`：最终两轴复审结果。

## 证据范围与后续工作

规范依据为 IBTA Volume 1 Release 2.1 FINAL（2026-07-31）的 Chapter 9、Annex A17，以及 RFC 791。Read MSN 对应 C9-148；重复 ACK 和当前 MSN 对应 C9-105/C9-149；Read 子集对应 §9.4.4、C9-24.1/C9-107.1；其余条款和逐项观察记录见本地审计报告。

ICRC/FCS 仍使用模型占位抽象；MR/RQ/CQ、完整 verbs 错误上报、真实内存值和外部 RNIC 互操作属于后续工作。2^31 字节边界只验证 API admission，未运行巨型消息传输。DF=0 的未分片 IPv4 报文仍可接收。本轮验收覆盖任务指定套件，全仓库单元测试未重跑；既有首版全量回归结果见 [首版收尾记录](roce-first-version-closeout.md)。DCQCN 论文参数和性能复现实验由暂缓的任务 11 承接。
