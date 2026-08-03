状态: 已完成

# 固化现有故障、原型 diff 与公平性基线

阻塞于: 无

## 目标

记录当前 HEAD、未提交原型 diff、原始卡死调用链和现有 RTP Tx queue 公平性，形成后续重命名
与行为修改的可靠基线。

## 工作范围

- 记录 ACK 更新前旧触发、`IsLimited()` 返回和事件耗尽的完整调用链。
- 保存当前未提交的实现与测试 diff 摘要，不回滚、不覆盖。
- 复用现有 lifecycle 和 RTP ready-entry 公平性 fixture。
- 补齐 active entry、tx event pending 和 TPG member 恢复所需的 characterization seam。
- 明确 local WQE 与 remote WQE Segment 的现有固定顺序。

## 验收

- 记录 pre-refactor commit、工作树差异和 targeted baseline 命令。
- 至少一个测试能在缺少 ACK 后重新检查时稳定复现多 Segment WQE 停滞。
- 公平性测试锁定两个 Jetty 共享 direct TP 及 local/remote entry 的现有顺序。
- 未修改生产调度行为。

## 讨论

- 当前未提交的 `TryContinueJettyTransmission(uint32_t)` 和 focused tests 视为原型证据，必须
  先审查再决定复用范围。

## Batch Reuse Map

Pre-refactor commit: `d06e547c4b2c9072726a3856d8d4364496c90aae`

Semantic batch: Jetty inflight retry characterization and RTP Tx queue naming/entry ownership.

Old active symbols: `UbTransaction::RunAdmissionDomainWake()`、
`UbTransaction::EnqueueRtpSource()`、`UbTransaction::WakeDeferredRtpSources()`、
`UbTransportChannel::ApplyNextWqeSegment()`、`UbJetty::ProcessWqeSegmentComplete()`、
`UbJetty::ApplyWqeSegmentTerminalProgress()` 和 CTP `DrainJettys()`。

Old call paths: WQE submit -> RTP ready queue -> Jetty segment preparation; TP ACK/capacity
transition -> RTP queue wake; TAACK/terminal progress -> Jetty completion cursor; CTP start and
TAACK -> CTP pending-segment drain.

Continuous code blocks reused: existing RTP admission queue, `StartRtpScheduleChain()` prepare/admit
events, `TryAdmitRtpSegment()` direct-TP/TPG selection, CTP `DrainJettys()` round-robin drain, and
the existing focused lifecycle fixtures.

Reuse mode: rename the existing queue and event machinery first; add only scoped retry discovery and
transport/entity entry points. Do not introduce a second scheduler or typed preparation result.

Required lifecycle adaptations: set `terminalPending` before terminal progress can re-discover an
operation; preserve operation identity and event cancellation while retrying.

Preserved ordering and observable behavior: TASSN admission order, ACK-window advancement,
direct-TP/TPG fairness, local/remote RTP queue order, CTP round-robin selection, packet timing, and
lifecycle resource retirement.

Existing characterization: `unified-bus-jetty-inflight` currently passes all four prototype cases;
`unified-bus-lifecycle` passes its QUICK suite with its existing expected negative-case abort output.

Explicit behavior changes: after Jetty inflight, TP capacity, TPG membership, or CTP transaction
window recovery, an explicit continuation check must exist for eligible retained work.

Excluded paths: TP packetization, congestion control, routing policy, ACK/RTO algorithms, unrelated
transport teardown, and broad typed-result abstractions.

Focused validation: run `unified-bus-jetty-inflight` and `unified-bus-lifecycle` serially before and
after each behavior batch; run CTP and RTP resolution suites after their respective batches.

Re-approval triggers: a retry entry must mutate TASSN directly; a queue ordering change is required;
the CTP path needs to enter RTP queue state; an existing test failure has an unknown cause; or a
third scheduler/event ledger becomes necessary.

## Baseline evidence

- cwd: `/Users/ytxing/Documents/ns-3-ub-next-0803`
- HEAD: `d06e547c4b2c9072726a3856d8d4364496c90aae`
- `./build/utils/ns3.44-test-runner --test-name=unified-bus-jetty-inflight --fullness=QUICK`:
  exit `0`, `PASS unified-bus-jetty-inflight 0.004 s`.
- `./build/utils/ns3.44-test-runner --test-name=unified-bus-lifecycle --fullness=QUICK`:
  exit `0`, `PASS unified-bus-lifecycle 0.152 s`. The runner prints expected negative-case
  `NS_FATAL` diagnostics before reporting the suite pass.
- Existing worktree changes at baseline were limited to the four protocol/test files and the new
  `.scratch/jetty-transmission-retry/` planning directory; no unrelated files were changed.
