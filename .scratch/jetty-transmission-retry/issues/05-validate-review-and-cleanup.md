状态: 已完成

# 完成 targeted validation、review 与旧名称清理

阻塞于: 04

## 目标

验证修复确实补上发送条件恢复后的事件，而不是放宽 inflight、改变 transport capacity 或绕过
RTP/CTP admission。

## 工作范围

- 依次构建并运行 Jetty inflight、CTP、RTP resolution 和 lifecycle focused suites。
- 运行最小 OpenUSim inflight reproduction case。
- 对照 pre-refactor source review ACK 更新顺序、queue fairness、TASSN commit 和 terminal cleanup。
- 搜索并删除 design 中已废弃的名称和无调用 wrapper。
- 执行格式与 diff 检查。

## 验收

- 所有 ticket 约定的 focused suites 串行通过；不得同时启动多个 build/test。
- 原始 inflight reproduction case 完成，不残留 WQE、operation 或 segment 资源。
- 没有重复 WQE Segment、TASSN 或 completion。
- diff 中没有清零 inflight、扩大窗口或把 Jetty limit 写入 TP/TPG capacity state 的实现。
- review 结论、实际命令、退出状态和残余风险写入本 ticket 的完成证据。

## 完成证据

- 基线：`d06e547c4b2c9072726a3856d8d4364496c90aae`；ACK 更新前触发已删除，继续发送入口只
  重新发现并 enqueue eligible WQE，不清零或放宽 Jetty inflight。
- 构建：`ninja -C cmake-cache unified-bus-test`，退出 `0`。
- 串行测试：
  - `./build/utils/ns3.44-test-runner --test-name=unified-bus`，退出 `0`，`PASS`。
  - `./build/utils/ns3.44-test-runner --test-name=unified-bus-jetty-inflight`，退出 `0`，`PASS`。
  - `./build/utils/ns3.44-test-runner --test-name=unified-bus-ctp-transaction`，退出 `0`，`PASS`。
  - `./build/utils/ns3.44-test-runner --test-name=unified-bus-ctp-lifecycle`，退出 `0`，`PASS`。
  - `./build/utils/ns3.44-test-runner --test-name=unified-bus-rtp-resolution`，退出 `0`，`PASS`。
  - `./build/utils/ns3.44-test-runner --test-name=unified-bus-lifecycle`，退出 `0`，`PASS`。
- OpenUSim smoke：`python3.12 ./ns3 run --no-build 'scratch/ub-quick-example
  --case-path=scratch/rtp-ctp-micro-rtp-write'`，退出 `0`；1 个任务完成并生成
  `scratch/rtp-ctp-micro-rtp-write/output/task_statistics.csv` 与
  `scratch/rtp-ctp-micro-rtp-write/output/throughput.csv`。精确的 `inflight=1`、128-byte
  WQE、64-byte segment 回归由 `unified-bus-jetty-inflight` 覆盖。
- 静态 review：生产代码不再保留旧调度符号；未发现 ACK 顺序、TASSN commit、TP/TPG scope、
  CTP 独立 window 或 terminal cleanup 的 correctness 问题。重复-kick 测试通过 test-only seam
  显式观察 `txEntryActive` 与 `txEventPending`，并保持 pending entry、TASSN 和 completion 计数
  不重复。五个 RTP Jetty inflight 用例已复用统一 fixture；RTP Tx queue 局部变量已统一为
  `queue` / `queueIt`，不再沿用 `domain`。
- CTP TAACK 回归：新增 `UbJettyInflightMax=1` 的多 Segment CTP WQE wire TAACK 用例。临时移除
  `completeUna` 前进后的 continuation 后，`unified-bus-ctp-transaction` 明确失败；恢复入口后
  suite 通过，证明用例能检测“ACK 更新后缺少后续发送事件”。
- 格式检查：`git diff --check` 通过。
