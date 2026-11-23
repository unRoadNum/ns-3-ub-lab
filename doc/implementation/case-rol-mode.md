# 用例级 Jetty 服务模式验收

本地任务包位于 `.scratch/case-rol-mode/`。命令、退出码、探针源码、输入及原始输出保存在其 `evidence/` 子目录。各票使用同一个 release 构建，开启 tests，关闭 MPI 和 MTP。

## 01 RTP 用例配置

实现 `8329a9e08`。CFG-1（RTP）、CFG-2、CSV-1、OP-1（RTP）及 RTP-1 通过。
同一九列负载在省略属性和显式 ROI 时收到独立 TAACK，任务 17 在 190120 ps 完成。ROL 在 188880 ps 收到带成功结果的 TPACK 并完成。共享 TP 的混合模式、异步目标和多切片由 rol-binding、rol-write 套件覆盖。
四种表头分别经值读取和流式读取验证。旧尾列在两个解析入口以及普通、预编译拓扑入口被拒绝。release 的 ROL READ 在任务开始和首包之前终止，ROI READ 成功完成。

聚焦套件 rol-binding、rol-write、ctp-input、ctp-endpoint、atomic 均通过。实际 Ninja 目标名为 scratch_ub-quick-example。复核补充了同一 TP 上两种应答与成功终态的关联断言。非法值实跑揭示通用枚举转换依赖 debug 断言，因此在属性自身加入 release 可用的名称校验，复跑绑定和 WRITE 套件，以及九个 CLI 场景。详见 `evidence/01/cases.log`、各场景 `cli.log` 与同目录套件日志。

## 02 CTP 普通 WRITE

实现 `16cfc8ce9`。CFG-1（CTP）、CFG-2（CTP）、OP-1（CTP）、CTP-1 通过。
普通 case 的省略、显式 ROI 和 ROL 三组均核对了有效 Jetty 模式、请求和 TAACK 的 RCID/TASSN、默认 NO 以及一次完成。绑定与未绑定 Jetty 各复用了两笔 8192 B 写。每个请求切片携带 No_TAACK=0，返回 opcode 0x11。release ROL READ 在启动任务前报告 taskId=17，ROI READ 完成。

异步执行器延迟双切片写的末片 1 ms。此前第一份 TAACK 已到，重放该应答被拒绝，WQE 仍未完成；随后校验目标数据、一次完成与空窗口。另以显式 ROI 在默认 ROL 上成功完成 READ。复核补充了该 READ 的 Jetty/WQE 身份断言。原有 No_TAACK=1 拒绝由 01 的 atomic 套件覆盖，该解码路径本票无改动。

write-confirmation-controls、ctp-transaction、ctp-endpoint、wire-format 套件通过。八个 release CLI 场景及线上应答在 `evidence/02/cases.log` 和各场景 `cli.log`。

## 03 同一目标执行序

实现 `c05bc6a7e`。ORD-1 通过。单切片基线复跑中 B 在 326000 ps 开始，A 在 100321000 ps 完成。修复后 A 的完成时刻相同，B 在 100960000 ps 开始；A、B 各执行和成功完成一次。

双切片探针比较 A 最后一个切片的实际执行完成时间与 B 首次进入执行器的时间（ps）：

| 顺序 | A 最后完成 | B 首次开始 |
| --- | ---: | ---: |
| RO → SO | 100566000 | 101205000 |
| SO → SO | 100566000 | 101205000 |

回归同时覆盖多个有依赖的前序、独立 RO、同 Jetty 的 NO、独立 Jetty 及连续完成通知。即使更早的 NO 留下确认缺口，全部有依赖的写确认后 SO 也能执行。开启按包路由时 NO 正常发送，RO/SO 在提交时拒绝；切换到按流路由后检查线上路由和目标解析的顺序字段。复核修复了反向请求和第二个 Jetty 覆盖本地路由的问题，验证反向 NO 的应答沿其请求策略返回。

write-confirmation-controls、ctp-transaction、routing-modes、ctp-endpoint 全部通过。命令、退出码、目标事件和两笔 WQE 终态见 `evidence/03/same-target.log`、`RO-SO.log`、`SO-SO.log` 与套件日志。

## 04 跨目标执行序与集成回归

实现 `736d963ef`。ORD-2 和 ORD-1 回归通过。03 的发送端判断按 Jetty 归属，04 在一个发起节点、两个真实目标和一台交换机上验证了这条共用路径。原单切片探针在基线中测得 B 在 219000 ps 开始、A 在 100214000 ps 完成。修复后 A 仍在 100214000 ps 完成，B 在 100640000 ps 开始，两笔各成功一次。

跨目标的三切片 A 分别使用 RO 和 SO。两次运行中节点 1 最后一个切片均在 20376000 ps 执行完毕，有效应答按 TASSN 1、2、0 到达完成路径，最后一份在 120588000 ps 生效。节点 2 在 120802000 ps 开始 B，B 在 121014000 ps 成功完成。B 进入目标执行器时同时断言三份有效应答均已收到。两个节点的工作使用同一 RCID 和同一窗口。部分应答期间，同一 Jetty 的 NO 和独立 Jetty 均能执行。先执行的 NO 的 WQE 通知排在 B 之后。

真实应答编码和匹配路径拒绝重复、越窗 TASSN、未分配 RCID 及错误对端。销毁仍有未完成 RO 和待发 SO 的 Jetty 后，两笔旧 WQE 各失败一次。重建同号 Jetty 使用新 RCID，新 SO 在旧目标执行结束前开始，延迟的旧 TAACK 被拒绝。最终窗口排空。
原始执行、应答和 WQE 事件见 `evidence/04/final-temp/unified-bus-write-confirmation-controls/CTP_unbound_RO_then_SO_across_targets/execution.csv` 及对应 SO 场景，原探针见 `evidence/04/cross-target.log`。

release 同目标探针、九个 RTP CLI 场景和八个 CTP CLI 场景复验通过。ctp-transaction、ctp-endpoint、ctp-lifecycle、jetty-inflight、write-confirmation-controls 均通过。最终执行 `python3.12 ./ns3 build -j6` 和当前配置注册的全部 **54 个 Unified Bus QUICK 套件**，全部返回 0。`evidence/04/final.log` 保存汇总，`quick/` 逐套件保存命令和断言。完整八项验收已覆盖。MPI、MTP、多分区及 EXTENSIVE/TAKES_FOREVER 未运行。
