# 03 — 接入 token block 与 expert wave DAG

**What to build:** 让生成的 workload 表达 block 级 Dispatch→L1 就绪，以及 wave 内 L1→ACT/L2→Combine 依赖，并允许后续 wave 通信提前进行。

**Blocked by:** 01, 02 — 需要资源队列和 routing-derived block 输入。

**Status:** completed

- [x] 每个 token block 的 L1 仅依赖自身 Dispatch 完成，不依赖全局 Dispatch 完成
- [x] ACT/L1 epilogue、L2 和 Combine 保留真实数据依赖，不允许越过依赖执行
- [x] 同一 owner-local block 的下一 wave L1 等待上一 wave L2；后续 wave 的 Dispatch 可以提前启动。实际计算是否立即执行仍受 UBPU FIFO 资源约束
- [x] wave 不被实现成网络 collective，通信任务仍由 routing-derived peer 集合决定
- [x] 同 wave 与跨 wave 的 ready/queued 事件可从 trace 中观察
- [x] 添加一个能区分“全局 barrier”和“block/wave 调度”的最小 case

验证：生成器 phase metadata assertions；`/tmp/dsv4-megamoe-smoke-20260812`。
