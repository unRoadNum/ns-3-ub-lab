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
