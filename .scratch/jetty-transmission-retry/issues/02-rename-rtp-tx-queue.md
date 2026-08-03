状态: 已完成

# 统一 RTP Tx queue 命名

阻塞于: 01

## 目标

把含糊的 `source`、`admission domain`、`wake` 和 `apply` 词汇替换为 design 中确认的 RTP、
WQE、WQE Segment 和 Tx queue 名称，不改变运行行为。

## 工作范围

- 完成 design 命名表中的类型、字段和内部函数迁移。
- 使用一个 `RtpTxQueueEntry` 和 `LOCAL_WQE` / `REMOTE_WQE_SEGMENT` 两种 kind。
- 保持本地 WQE 与 remote WQE Segment 的原有 queue ordering。
- 删除仅在行为入口迁移后确定无调用者的旧 wrapper；不得提前改动恢复逻辑。

## 不变量

- 不引入 `std::variant`。
- 不将 entry 命名为 source、work item 或 Packet。
- 不改变 `ScheduleNow` 数量、调用顺序、queue front/back 规则或 backpressure 状态。
- 不改变 TASSN、TP/TPG selection、ACK/RTO 和 lifecycle 行为。

## 验收

- focused lifecycle、RTP resolution 和现有公平性测试通过。
- production code 中不再出现被 design 明确替换的旧调度名称。
- diff review 能逐项证明每个改动是机械命名迁移。
