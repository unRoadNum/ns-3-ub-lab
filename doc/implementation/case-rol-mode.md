# 用例级 Jetty 服务模式验收

本地任务包位于 `.scratch/case-rol-mode/`。命令、退出码、探针源码、输入及原始输出保存在其 `evidence/` 子目录。各票使用同一个 release 构建，开启 tests，关闭 MPI 和 MTP。

## 01 RTP 用例配置

实现 `8329a9e08`。CFG-1（RTP）、CFG-2、CSV-1、OP-1（RTP）及 RTP-1 通过。
同一九列负载在省略属性和显式 ROI 时收到独立 TAACK，任务 17 在 190120 ps 完成。ROL 在 188880 ps 收到带成功结果的 TPACK 并完成。共享 TP 的混合模式、异步目标和多切片由 rol-binding、rol-write 套件覆盖。
四种表头分别经值读取和流式读取验证。旧尾列在两个解析入口以及普通、预编译拓扑入口被拒绝。release 的 ROL READ 在任务开始和首包之前终止，ROI READ 成功完成。

聚焦套件 rol-binding、rol-write、ctp-input、ctp-endpoint、atomic 均通过。实际 Ninja 目标名为 scratch_ub-quick-example。复核补充了同一 TP 上两种应答与成功终态的关联断言。非法值实跑揭示通用枚举转换依赖 debug 断言，因此在属性自身加入 release 可用的名称校验，复跑绑定和 WRITE 套件，以及九个 CLI 场景。详见 `evidence/01/cases.log`、各场景 `cli.log` 与同目录套件日志。
