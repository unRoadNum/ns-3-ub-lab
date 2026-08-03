状态: 已完成

# 实现 RTP Jetty、TP、TPG 继续发送入口

阻塞于: 02

## 目标

在 Jetty inflight、TP capacity 或 TPG availability 可能恢复后，显式重新发现 eligible WQE，
并通过现有 RTP Tx queue 公平推进。

## 工作范围

- 实现 `TryContinueJettyTransmission(relatedJettyNum)`。
- 实现 `TryContinueJettyTransmission(relatedTp)`。
- 实现 `TryContinueJettyTransmission(relatedTpGroup)`。
- 在有效 TAACK 更新 ACK window 与 `m_taSsnSndUna` 后调用 Jetty 入口。
- 在 terminal progress 推进完成游标后调用 Jetty 入口。
- TP capacity 恢复调用 related TP 入口。
- TPG member 恢复调用 related TPG 入口。
- 删除 ACK 更新前无效触发以及被新入口替代的旧 wrapper。

## 不变量

- 入口只发现和 enqueue，不直接 commit WQE Segment。
- Jetty `IsLimited()` 时立即返回。
- TP/TPG capacity state 与 Jetty inflight state 不混用。
- 一个 Jetty 受限不得阻塞共享 transport 上的其他 Jetty。
- 重复入口调用必须由现有 queue、entry 和 event 状态去重。

## 验收

- inflight=1 的两 Segment WQE 完成且资源清零。
- direct TP 与 TPG 多 Jetty 公平性通过。
- terminal progress 无 TAACK 时等待 WQE 继续。
- pending entry、active entry、tx event pending 三种重复调用测试均不重复 admission。
