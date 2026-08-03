# Jetty transmission retry tickets

| 编号 | 任务 | 状态 | 阻塞于 |
| --- | --- | --- | --- |
| 01 | 固化现有故障、原型 diff 与公平性基线 | 已完成 | - |
| 02 | 统一 RTP Tx queue 命名 | 已完成 | 01 |
| 03 | 实现 RTP Jetty、TP、TPG 继续发送入口 | 已完成 | 02 |
| 04 | 收敛 CTP 继续发送入口并验证 terminal 恢复 | 已完成 | 03 |
| 05 | 完成 targeted validation、review 与旧名称清理 | 已完成 | 04 |

Ticket 02 是纯命名批次，不得改变队列顺序、事件时序或 backpressure 行为。Ticket 03 才引入
RTP 行为修复。Ticket 04 只有在测试证明 CTP 非 TAACK terminal path 存在恢复缺口时才增加对应
行为；否则只完成入口命名收敛和现有 TAACK 路径 characterization。

实现、测试、验证和 review 证据已写入各 ticket；提交前仍保留当前基线与最终 diff 的可追溯性。
