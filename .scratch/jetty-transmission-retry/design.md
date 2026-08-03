状态: 已确认

# Jetty transmission retry

## 问题

ns-3 是离散事件模型。Jetty 中仍有未完成 WQE，不代表未来一定会再次执行发送逻辑。
当一次 RTP 分段尝试因为 `UbJetty::IsLimited()` 返回时，本次事件已经结束；只有在发送条件
恢复后显式重新检查，WQE 才能继续生成 WQE Segment。

已确认的故障顺序是：

```text
第一个 WQE Segment admission 成功
-> 下一次分段发现 Jetty inflight 已满
-> 当前发送事件结束
-> TAACK 到达并释放 Jetty inflight
-> 没有后续发送事件
-> WQE 永久留在 Jetty
```

修复不得清零或放宽 inflight。`m_taSsnSndNxt`、`m_taSsnSndUna` 和 ACK window 继续作为
Jetty inflight 的唯一协议状态。

## 当前 active path

RTP 当前不是由 TP 直接同步遍历 Jetty 并拉取 Segment。实际路径是：

```text
WQE 进入 RTP 调度
-> UbTransaction 的共享 RTP Tx queue 仲裁
-> Jetty::PrepareNextWqeSegment()
-> direct TP 或 TPG admission
-> TP packetization / transmit
```

TP 容量恢复时，`UbTransportChannel` 回调 `UbTransaction`。因此可以把对外语义定义为
“TP 请求 RTP 重新检查相关 Jetty”，但内部仍必须保留共享 RTP Tx queue。

共享队列不能删除，因为它同时保证：

- 多个 Jetty 共享 direct TP 或 TPG 时的公平仲裁；
- local WQE 与 remote WQE Segment 的固定顺序；
- transport backpressure 后的等待与恢复；
- event、active entry 和重复 enqueue 的幂等性。

## 统一继续发送入口

发送条件可能恢复后，由状态所属对象调用同名入口。重载参数明确限定检查范围：

```cpp
// UbTransaction: RTP
void TryContinueJettyTransmission(uint32_t relatedJettyNum);
void TryContinueJettyTransmission(Ptr<UbTransportChannel> relatedTp);
void TryContinueJettyTransmission(Ptr<UbTransportGroup> relatedTpGroup);

// UbCtpTransportService: CTP
void TryContinueJettyTransmission(const UbCtpEntityKey& relatedEntityKey);
```

各入口的行为是：

```text
relatedJettyNum
-> 只检查该 Jetty 的 active RTP WQE

relatedTp
-> 恢复该 TP 对应的 RTP Tx queue
-> 检查所有绑定该 TP 的 Jetty

relatedTpGroup
-> 恢复该 TPG 对应的 RTP Tx queue
-> 检查所有绑定该 TPG 的 Jetty

relatedEntityKey
-> 检查该 CTP entity 绑定的所有 Jetty
-> 使用 CTP 自己的 transaction window 和发送路径
```

调用方只表达“发送条件可能恢复，请重新检查”。入口不得绕过 admission、直接推进 TASSN，
或者强制生成 WQE Segment。

## RTP Tx queue

队列只包含两类具体协议对象：

1. 本地 Jetty 中等待生成下一个 WQE Segment 的 WQE；
2. 已经生成、等待 RTP TP admission 的 remote WQE Segment。

本次使用一个 entry 加明确的 kind，不引入 `std::variant`：

```cpp
struct RtpTxQueueEntry
{
    enum class Kind
    {
        LOCAL_WQE,
        REMOTE_WQE_SEGMENT,
    };

    Kind kind;
    uint32_t jettyNum;
    uint32_t taskId;
    UbLifecycleResourceIdentity operationIdentity;
};
```

`Packet` 不属于该队列。Packetization 是 TP 接收 WQE Segment 之后的职责。

## 命名

旧的 `source`、`admission domain`、`wake` 和 `apply` 名称不再扩展。实现时按下表统一替换：

| 当前名称 | 确认名称 |
| --- | --- |
| `ReadySourceKey` | `RtpTxQueueEntry` |
| `AdmissionDomainKey` | `RtpTxQueueKey` |
| `AdmissionDomainState` | `RtpTxQueue` |
| `m_admissionDomains` | `m_rtpTxQueues` |
| `readySources` | `pendingTxEntries` |
| `activeSource` | `activeTxEntry` |
| `sourceActive` | `txEntryActive` |
| `eventPending` | `txEventPending` |
| `blocked` | `waitingForTransportCapacity` |
| `capacityWakeEvents` | `transportCapacityRecoveryEvents` |
| `EnqueueRtpSource` | `EnqueueRtpWqe` |
| `EnqueueRemoteRtpSource` | `EnqueueRemoteRtpWqeSegment` |
| `DeferRtpSource` | `EnqueueRtpWqeAfterBackpressure` |
| `StartRtpScheduleChain` | `StartRtpWqeSegmentTx` |
| `CancelRtpScheduleChain` | `CancelRtpWqeSegmentTx` |
| `ClearRtpScheduleChain` | `ClearRtpWqeSegmentTxState` |
| `rtpScheduleChainActive` | `rtpWqeSegmentTxActive` |
| `ScheduleAdmissionDomain` | `ScheduleRtpTx` |
| `RunAdmissionDomainWake` | `RunRtpTx` |
| `CompleteAdmissionDomainAttempt` | `FinishActiveRtpTxEntry` |
| `WakeAdmissionDomain` | `TryContinueRtpTxQueue` |
| `RunRemoteRtpSource` | `RunRemoteRtpWqeSegmentTx` |
| `WakeDeferredRtpSources` | 删除，由 `TryContinueJettyTransmission(relatedTp)` 替代 |
| `ApplyScheduleWqeSegment` | 删除，由 `TryContinueJettyTransmission(relatedTp)` 替代 |
| `ApplyNextWqeSegment` | `TryContinueJettyTransmission` |
| `TriggerTpTransmit` | 删除，由对应作用域的 `TryContinueJettyTransmission` 替代 |

`RunTrackedPrepareRtpWqeSegment`、`RunTrackedAdmitRtpWqeSegment` 和
`TryAdmitRtpSegment` 已描述实际动作，保持不变。

## 恢复触发点

### Jetty-local

- 有效 TAACK 完成 ACK window 和 `m_taSsnSndUna` 更新后；
- cancel、abort、force-drain 等 terminal progress 推进完成游标后；
- WQE terminal 改变同一 Jetty 的 ordering eligibility 后。

这些路径调用 `TryContinueJettyTransmission(relatedJettyNum)`。ACK 更新前的旧触发必须删除，
因为那时 Jetty 仍可能 `IsLimited()`。

### RTP transport

- direct TP 从 WQE Segment capacity backpressure 恢复后，调用 related TP 重载；
- TPG 成员新增、替换或重新可用后，调用 related TPG 重载。

TP/TPG 入口先解除对应 RTP Tx queue 的 transport-capacity wait，再 enqueue 所有关联 Jetty
中的 eligible WQE。共享队列负责最终公平性；Jetty 遍历顺序不能直接决定 admission 顺序。

### CTP

CTP 使用相同名称、不同 class 和不同作用域。现有 `DrainJettys` 行为收敛到
`UbCtpTransportService::TryContinueJettyTransmission(relatedEntityKey)`。

正常 CTP TAACK 在 `completeUna` 前进后调用该入口。还必须用测试确认没有 TAACK 的 terminal
progress 是否会释放 Jetty inflight；若会，完成该 progress 后也调用同一 CTP 入口。

CTP 不进入 RTP Tx queue，也不使用 direct TP/TPG admission state。

## 不变量

- Jetty 仍 `IsLimited()` 时立即返回，不安排零时间重试循环。
- 只 enqueue 仍存在、非 terminal、未完成、有剩余字节且 ordering 允许的 WQE。
- 重复调用不得重复 enqueue、生成 WQE Segment、分配 TASSN 或完成 WQE。
- `m_taSsnSndNxt` 只在 WQE Segment admission commit 时推进。
- Jetty inflight 满不能表示为整个 TP/TPG 没有容量。
- 一个受限 Jetty 不能阻塞共享 TP/TPG 上的其他 Jetty。
- local WQE 与 remote WQE Segment 继续经过同一个 RTP Tx queue 仲裁。
- 不改变 TP packetization、ACK/RTO、拥塞控制、路由或 packet timing。

## 验收

1. `UbJettyInflightMax=1`、128-byte RTP WRITE、64-byte Segment，两个 Segment 均发送，WQE、
   operation 和 segment 资源全部完成并清零。
2. 两个 Jetty 共享 direct TP；一个 Jetty 等待 inflight 时，另一个仍能发送。
3. 多个 Jetty 共享 TPG；成员恢复后等待 WQE 继续发送且保持公平仲裁。
4. terminal progress 在没有 TAACK 时释放 inflight，等待 WQE 能继续发送。
5. 在 pending entry、active entry 和 tx event pending 三种状态下重复调用继续发送入口，不产生
   重复 WQE Segment、TASSN 或 completion。
6. CTP TAACK 后继续发送；若 CTP terminal progress 可以独立释放 inflight，也必须覆盖该路径。
7. focused Jetty inflight、CTP 和 lifecycle suites 依次通过；构建和测试不得并行启动。

## 交付边界

按以下独立批次实施：

1. 固化当前失败和调度公平性测试；
2. 仅重命名 RTP Tx queue 词汇，证明行为不变；
3. 实现 Jetty、TP、TPG 三种 RTP 继续发送入口并接入恢复点；
4. 收敛 CTP 入口并补齐经测试证实的 terminal 恢复缺口；
5. 完成 focused validation、独立 diff review 和旧名称清理。

当前 worktree 已存在未提交的 Jetty inflight 修复与 focused tests。它们是待审查原型，不是本
spec 的完成证据。实施 Ticket 01 前必须记录其 diff、当前 HEAD 和基线测试结果；不得回滚或覆盖。
