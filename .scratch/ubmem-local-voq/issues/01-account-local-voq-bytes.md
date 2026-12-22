# 【UBMem】端侧本地生成报文未纳入 VOQ 缓存统计，导致 AR 无法准确感知端口拥塞

状态: 已完成

类型: Bug

影响版本: A6 [206daa17](https://gitcode.com/open-usim/ns-3-ub/commit/206daa17307e7411f425b87b9e578ad7c7ded0f1)

修复提交: A6 [1842e474](https://gitcode.com/open-usim/ns-3-ub/commit/1842e4746d91941ff1ec692b28e5ae55d29273fa)

## 问题描述

端侧 NPU 本地生成的 UBMem 写请求和 ACK 通过 `PushPacketToVoq()` 直接进入本地业务 VOQ。这类队列满足 `inPort == outPort` 且 `priority != 0`。原实现只操作队列，入队和出队时均未同步更新 QueueManager 的出口占用。即使本地已有报文积压，`GetOutPortBufferUsed()` 仍可能返回 0。

## 问题影响

AR 根据 QueueManager 报告的出口负载与出口发送队列的字节数选择端口。当链路降 Lane 引发 CBFC 反压时，写请求和 ACK 可能积压在本地 VOQ，出口发送队列却已清空。此时 AR 会低估该端口的负载，可能继续选择受阻平面。

## 最小复现

1. 创建有两个等价出口的端侧节点，保持两个出口发送队列为空，确保没有转发流量。固定路由键和业务优先级 1，记录首次 AR 选中的端口 P。
2. 在调度器取包前，向 `voq[P][P]` 依次放入一个 16 B 的 ACK 和一个 540 B 的写请求，另一端口保持空闲。
3. 读取 `GetOutPortBufferUsed(P, 1)`，以相同路由键再次选路，再依次取出两个报文。

| 检查项 | 原版表现 | 预期行为 |
| --- | --- | --- |
| 两个报文入队后 | 出口计数为 0 B | 出口计数为 556 B |
| 再次选路 | 两个出口仍同分 | 选择另一空闲出口 |
| 依次出队 | 计数始终为 0 B | 先降至 540 B，再归零 |

## 验收条件

- [x] 每个出口、每个业务优先级的 VOQ 占用覆盖全部对应入口，包括本地对角线队列。入口处理中的转发字节仍单独统计，转入 VOQ 时只计一次。
- [x] 本地业务报文不占用入口准入缓存，不触发转发报文的入口信用返还。控制帧保留独立记账。
- [x] 保持原有 AR 评分和 CBFC 算法，验证本地队列排空及重新创建后的计数。

## 修复与验证

A6 在创建端侧本地业务 VOQ 时绑定 QueueManager，由 `Push()` 和 `Pop()` 同步更新出口字节数。[回归测试 UbAdaptiveLocalVoqBytesTest](https://gitcode.com/open-usim/ns-3-ub/blob/1842e4746d91941ff1ec692b28e5ae55d29273fa/src/unified-bus/test/ub-test.cc#L25607) 已通过。

## 代码位置

- 原版 [写请求入队](https://gitcode.com/open-usim/ns-3-ub/blob/206daa17307e7411f425b87b9e578ad7c7ded0f1/src/unified-bus/model/protocol/ub-ldst-api.cc#L114)、[ACK 入队](https://gitcode.com/open-usim/ns-3-ub/blob/206daa17307e7411f425b87b9e578ad7c7ded0f1/src/unified-bus/model/protocol/ub-ldst-api.cc#L240) 和 [AR 评分](https://gitcode.com/open-usim/ns-3-ub/blob/206daa17307e7411f425b87b9e578ad7c7ded0f1/src/unified-bus/model/protocol/ub-routing-policy.cc#L137)
- 修复后的 [绑定条件](https://gitcode.com/open-usim/ns-3-ub/blob/1842e4746d91941ff1ec692b28e5ae55d29273fa/src/unified-bus/model/ub-switch.cc#L405)、[入队记账](https://gitcode.com/open-usim/ns-3-ub/blob/1842e4746d91941ff1ec692b28e5ae55d29273fa/src/unified-bus/model/ub-ingress-queue.cc#L124)、[出队销账](https://gitcode.com/open-usim/ns-3-ub/blob/1842e4746d91941ff1ec692b28e5ae55d29273fa/src/unified-bus/model/ub-ingress-queue.cc#L145) 和 [出口计数器](https://gitcode.com/open-usim/ns-3-ub/blob/1842e4746d91941ff1ec692b28e5ae55d29273fa/src/unified-bus/model/ub-queue-manager.cc#L263)
