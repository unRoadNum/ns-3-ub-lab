# Issue 36 · ROL WRITE 验证记录

## 01 复现提前完成与 CTP 漏回 TAACK

实现提交 `83904efd8`。

两份已保存探针分别按设计重新编译，各跑五例，两个 run.py 均退出 0。研究版本 RTP ROL 在 990 ns 报成功，目标在 1,000,651 ns 写入。研究版本内置 CTP ROL 在 10 ms 仍有一个挂起 WQE，TAACK 为零。当前基线 RTP ROL 在发送前 SIGABRT。原始重跑输出使用 ps，见本地任务包 evidence/01/{2357d1bfa,05eb9408e}/replay.log。

执行 ninja -C cmake-cache -j5 test-runner 后，逐一以 --verbose --suite 运行 unified-bus-write-confirmation-controls（三例通过）、unified-bus-rol-write（预期红测，隔离进程退出 -6）、unified-bus-ctp-transaction（通过）。日志在本地任务包 evidence/01/。复核确认拓扑和 TP 安装函数与基线逐字相同，仅提取为 inline 测试 fixture。异步处理从收到的显式载荷写入目标缓冲区，完成回调核对内容；端口观察使用生产包头解码。未修改协议路径。

## 02 在 Jetty 创建和绑定时建立模式关联

实现提交 `544df7ee7`。

公开创建 API 的默认 ROI、显式 ROL、共享 TP 的实发 WRITE、同号跨节点 Jetty、双成员 TPG 的 NO、拒绝 RO/SO、单 Jetty 清理及部分绑定回滚均在 unified-bus-rol-binding 通过。unified-bus-rtp-resolution、unified-bus-transaction-urma、unified-bus-write-confirmation-controls、unified-bus-atomic 通过。RTP ROL 红测从首包前中止变为正常执行到断言：独立 TAACK = 1，结果 TPACK = 0，退出 1，转票 03 修复。

复核修正了两处生命周期问题：先安装各成员关联再发布 TPG，避免回滚撤销其它 Jetty 的组；全局 Controller 清理时由各端清空本地关联，避免在 NodeList 销毁中重新路由。使用已有因果控制通道发送代次绑定，跨执行分区等待确认后再调度。当前配置关闭 MPI/MTP，未运行多进程或多线程分区测试。实际命令及逐套退出码在本地任务包 brief-02.md、evidence/02/。

## 03 把目标执行结果带回正确的 WRITE 切片

实现提交 `c90e0f5d0`。

异步 8 KiB RTP ROL 红测转绿。目标核对收到的字节后，线上一份对应末包 PSN 的 5/2 TPACK 完成 WQE，独立 TAACK 为零。第二例在双切片写最后一个结果延迟时检查共享 TP 的发送窗口已排空、另一个 ROL 和 ROI 已完成、该写仍挂起。重复回调、未知 RSPINFO 及重复错误 TPACK 均未制造额外终态。明确错误的 5/1 TPACK 使所属 WQE 失败一次。

release 模块和测试 runner 构建成功；unified-bus-rol-write、unified-bus-wire-format、unified-bus-transport-pipeline、unified-bus-transaction-urma、unified-bus-ctp-transaction、unified-bus-rol-binding 逐套通过。复核了乱序重组取原末包、普通 ACK 与结果分离、代次/TASSN/请求方匹配及原始 CTP 出口。实际命令、退出码在本地任务包 evidence/03/。

## 04 在 RTP 向上递交时保证 ROL 执行序

实现提交 `481448156`。

共享 TP 的三切片 RO 和两笔后继 SO：B 已在 1,815 ns 到达，A 的最后一次写入在 101,809 ns 完成。红测中 B 在 1,815 ns 已向上递交；修复后在 101,809 ns 递交。B 的包和 A 的后续切片交错。另一笔 RO、同 Jetty 的 NO 及独立 Jetty 的 SO 都在 A 完成前进入写入逻辑。注入明确错误时，两个受阻 SO 各失败一次，目标写入次数均为零。

unified-bus-rol-order、unified-bus-rol-write、unified-bus-transaction-urma、unified-bus-jetty-inflight、unified-bus-rtp-resolution 均通过。复核了序号在提交时分配、普通与重传共用描述符、执行反馈推进完整前序、注册撤销时释放顺序状态。时间单位及实际命令见本地 evidence/04/ 下的 red.log 和逐套日志。

## 05 恢复丢失结果，并使超时与资源退役安全

实现提交 `cfbf0effa`。

发送 TP 为每个已接纳的 ROL 切片保留 64 位结果序号、原末包描述符及结果等待事件。数据 ACK 释放 PSN 窗口后，结果重试仍可经原 TP 发原末包。默认等待 2 ms，每个切片独立复用 MaxRetransAttempts；目标明确错误与重试耗尽分别写入 WQE 的 TARGET_UNRECOVERABLE 和 RESULT_TIMEOUT_REMOTE_STATE_UNKNOWN。发送端只在精确匹配结果或显式放弃后发布连续释放前缀，空闲时也通知目标；新请求携带该前缀。每个 TP 未释放的结果序号跨度最多为 DefaultMaxWqeSegNum。通过前缀回收、数据去重及完整代次检查，已确认旧包不会复写目标。

串行通过 rol-replay、rol-order、rol-write、rol-binding、write-confirmation-controls、transport-retrans、modulo-sequence-regression、tp-teardown、jetty-inflight（同一 unified-bus- 前缀）。注入丢包后实际观察到一次执行、成功及错误结果各发两次，持续丢时共四次应答、一次超时终态；空闲时数据窗口、结果等待和目标缓存均排空。另验末包在执行中重复、24 位 PSN 回绕、容量 2 连续执行 12 笔、等待重放时销毁、目标进入前后销毁及同号 Jetty/TP 重建。异步执行已开始时，旧回调不会影响新代。初版丢包测试遗漏端口完成通知，修正注入器后重跑通过。构建与逐套件输出见 `.scratch/issue36-rol-write/evidence/05/`。本票为单进程实测。

## 06 接通 traffic.csv，并验收共享 TP 混用和兼容性

实现提交 `e37574549`。

`traffic.csv` 的四种原有表头均可追加 `serviceMode`。值读取、流式读取和普通 UbApp 入口共用模式转换。预编译拓扑只保存拓扑和路由，运行时仍逐行加载 traffic.csv。已实跑预编译拓扑的旧九列输入与混合模式输入。小写 rol、ROL READ、ROL Atomic 和 CTP 应用行选 ROL 各自按预期退出，报告了 taskId 9 及字段名。

以下路径相对于本地任务包 `.scratch/issue36-rol-write/evidence/`。

| 场景 | 基线现象 | 修后预期 | 实测结果 | 证据 |
| --- | --- | --- | --- | --- |
| RTP ROL，8 KiB，异步 1 ms | 研究版在 990 ns 报成功，目标在 1,000,651 ns 写入；分支基线在首包前中止 | 目标写入并核对数据后，由末包 TPACK 完成 | 目标在 1,000,647 ns 核对全部 8,192 B，发起端在 1,000,965 ns 收到 PSN 1 的 5/2 并上报唯一成功，独立 TAACK 为零。 | `01/{2357d1bfa,05eb9408e}/replay.log`、`06/post-probe.log`、`06/unified-bus-rol-write.log` |
| 普通 CTP WRITE，要求 TAACK | 研究版内置处理在 10 ms 时仍挂起；分支基线完成 | 内置与异步目标各回一份 0x11，窗口排空 | 内置 ROI、ROL 均在 639 ns 收到 0x11；异步 ROL 在 1,000,321 ns 核对 64 B，在 1,000,639 ns 收到 0x11。每例终态一次，窗口 1/1。 | `06/post-probe.log`、`06/unified-bus-write-confirmation-controls.log` |
| 两行普通应用 WRITE 共享 TP | 分支基线只可使用 ROI | 每个 Jetty 收自己的确认 | TPN 0→0。Jetty 0 的 64 B 目标完成于 101.574 ns，190.120 ns 收到 TAACK 并完成。Jetty 1 的 128 B 目标完成于 108.120 ns，195.426 ns 收到 PSN 1 的 TPACK（RSPST=5、RSPINFO=2）并完成，独立 TAACK 为零 | `06/mixed/traffic.csv`、`06/mixed-normal.log`、`06/mixed-observed.log`、`06/mixed-target-observed.log` |
| 旧九列 RTP，含 WRITE 与 READ | 4 个可见完成事件 | 任务时序和协议输出兼容 | 4/4 完成，38 个文件共 1,800,519 字节逐一相同。对照使用已保存的 d08204a95 release 输出，该版本与 05eb9408e 的 src、scratch 子树哈希相同 | `06/legacy-comparison.tsv`、`06/legacy/canonical.rank0.txt` |
| 数据重传与执行延迟 | 控制用例在目标延迟时推迟事务结果 | 普通数据重试独立于结果等待 | 开启 EnableRetrans 且目标延迟 1 ms 时，ROL 末包在执行结束前发生一次普通数据重发，收到了数据 ACK。目标只执行一次，最终一份 5/2 完成 WQE。 | `06/slow-retrans.log` |
| READ、Atomic、CTP、排序、结果丢失与退役 | 旧输入与原有操作是兼容对照 | 旧套件通过，新增用例满足逐切片因果约束 | 最终 release 构建中注册的 54 个 Unified Bus 套件在 QUICK 档全部通过，串行执行。 | `06/final-suites.log` 和各套件详细日志 |

混合用例先用普通命令实跑，再只连接端口和应用 trace，最后通过公开的目标执行器接口记录完成时刻。第三次保留内置执行器的 ScheduleNow 完成时序，三次的应用完成时间一致，后两次的逐包记录一致。这里的 190.120 和 195.426 ns 是 UbApp 的 WQE 完成通知；任务图另在 290 和 295 ns 记录 COMPLETE_VISIBLE。CSV 用例模拟指定字节数；独立 8 KiB 异步探针使用显式载荷写入缓冲区并核对每个字节。

从仓库根目录执行 `python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=.scratch/issue36-rol-write/evidence/06/mixed'` 可重跑普通入口。实际命令和退出码随各日志保存。整轮复验脚本为 `06/final-verify.sh`，观测器源码为 `06/observer.cc`。发布配置启用测试并关闭 MPI/MTP；多进程、多线程分区运行与全仓其它模块测试未运行。
