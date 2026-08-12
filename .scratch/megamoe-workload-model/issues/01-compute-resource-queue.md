# 01 — 给 COMPUTE 增加 UBPU 计算资源排队

**What to build:** 让同一 UBPU 上的 COMPUTE 任务使用有界 FIFO 资源，忙时排队，空闲时运行；通信仍可独立推进。

**Blocked by:** None — can start immediately.

**Status:** completed

- [x] COMPUTE 任务在依赖满足后进入 READY/QUEUED，并在获得 UBPU 计算资源后才进入 RUNNING
- [x] 同一 UBPU 的计算区间不重叠；不同 UBPU 的计算可以重叠
- [x] 资源释放后按 FIFO 唤醒下一个任务，任务完成能正确释放后继 phase
- [x] trace/state 能区分排队时间、运行时间和完成时间
- [x] 通信任务不因计算资源繁忙而被阻塞
- [x] 添加同 UBPU、跨 UBPU 和通信重叠的行为测试

验证：`UbTrafficGenComputeResourceQueueTest`；生成 case 的 `TaskTrace_node_*.tr`。
