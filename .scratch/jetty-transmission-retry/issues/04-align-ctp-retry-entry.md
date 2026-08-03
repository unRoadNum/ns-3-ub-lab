状态: 已完成

# 收敛 CTP 继续发送入口并验证 terminal 恢复

阻塞于: 03

## 目标

让 CTP 使用与 RTP 相同的“发送条件可能恢复后重新检查”语义，同时保留 CTP entity、transaction
window 和 pending WQE Segment 的独立状态模型。

## 工作范围

- 将现有 `DrainJettys` 行为收敛到
  `UbCtpTransportService::TryContinueJettyTransmission(relatedEntityKey)`。
- 保持 CTP round-robin Jetty selection 和 transaction window admission 不变。
- 锁定 `completeUna` 前进后重新检查的现有 TAACK 行为。
- 检查 cancel、abort、force-drain 等非 TAACK terminal path 是否独立释放 Jetty inflight。
- 仅在测试证明存在缺口时，为对应 terminal path 接入 CTP 入口。

## 不变量

- CTP 不进入 RTP Tx queue。
- CTP 不使用 RTP direct TP/TPG capacity state。
- 不重复生成 WQE Segment、分配 TASSN 或完成 WQE。
- 不改变 CTP window、ACK 顺序或 packet timing。

## 验收

- CTP TAACK window 恢复后继续发送。
- 重复调用 CTP 入口保持幂等。
- 非 TAACK terminal case 得到明确的通过测试或“不释放 inflight”的代码证据。
