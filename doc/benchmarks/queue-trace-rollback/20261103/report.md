# Queue trace 回退集成验收

Queue 恢复旧的专用编码器和独立缓冲，同时保留单线程、MPI、MTP、混合模式支持。
实验补丁中的单 rank / owner0 限制已移除；执行 owner 切换先排空旧 Queue 块和 writer
缓冲，最终尾块仍归属最后的执行 owner。沿用原 3/3 开关，无新增配置要求。

CSV 默认、普通 Protobuf 1/1、其他家族编码和原默认发布门槛保持不变。
本轮集成验收通过，不等于 ticket09 完成或默认发布。

## 正确性与失败处理

- 开启及关闭 Protobuf 的完整已配置构建通过；OFF CSV 实际运行通过，OFF Protobuf
  两种选择均正确拒绝。既有 writer、recorder、lifecycle 与 7 项 batch 测试通过。
- 13 项集成测试通过，包含四种运行模式下显式启用 Queue 的完整 CSV 字节、报告、
  canonical 对比；常规缓冲下的 owner 7→0→7 顺序及并发 producer 顺序单独验证。
- 38 个真实 I/O 故障案例通过，其中 10 个针对 Queue 的 MPI 主线程和 MTP/混合 worker。
  watchdog、遗漏注入、残留进程和成功 manifest 都不能作为异常豁免。
- 10 项生产 reader/Queue 边界检查和 20 项技能文档检查通过。

## 原 64 主机单轮 A/B

A 为改动前 aca8b4266 的全家族共享预算实现；B 为该基线加本次 Queue 回退及并行适配。
采集前固定源码、输入、构建、tools 和 oracle 哈希。采用原始 64 主机、8 leaf / 8 spine、
4032 项 RTP URMA_WRITE（每项 3853517 字节）、balanced + Queue / SUMMARY、3/3、单 rank /
单线程、CPU15 和相同有效参数。A 一次、B 一次，无预热、无重试、无补样。

| 实测指标 | A | B | B 相对 A |
| --- | ---: | ---: | ---: |
| 采集 CPU（user + system，秒） | 334.01 | 274.39 | -17.85% |
| 采集 wall（秒） | 334.58 | 274.91 | -17.83% |
| 原始归档（字节，含 schema/manifest） | 2,779,521,076 | 2,423,001,025 | -12.83% |
| Queue 文件（字节） | 2,205,649,640 | 1,882,988,755 | -14.63% |
| 峰值 RSS（KiB） | 147,140 | 154,556 | +5.04% |

采集时间覆盖整个进程；raw 哈希和 Python 导出在计时之外。空间为完整 raw 归档；RSS
为 GNU time 的进程峰值，并非 writer 内部账本。每组随后使用正常生产 Python CLI 完整
导出，均核对 736 个文件、265,953,028 条记录和 11,736,029,548 字节实际 CSV 的有序哈希。
canonical 相等，导出前后 raw 的完整文件集合、大小和哈希不变。

预测状态：matched。CPU、Queue 空间和总 raw 空间在本轮均下降，RSS 上升。证据支持
本案例的一次描述性对照，不证明稳定加速、并行性能收益，也不能分离编码、缓冲、
锁和刷写各部分的 CPU 因果贡献。

## 内存边界

Queue 编码状态、字典、保留容量及编码临时空间独立于共享 owner 预算；生成的 writer
块仍受原有预算约束。writer storage 快照不包含这些独立内存，不能用作总 trace 内存
上限。Queue 原 1024 行 / 64 KiB 估算输入阈值是分块规则，不是进程内存上限；合法
超大记录仍接受，编码器的可复用 Protobuf 容量可保留到 Release。

## 证据与限制

- [结果](results.json)、[验证汇总](validation.json)、[运行记录](run-ledger.md)、
  [预注册计划](experiment-plan.md) 和 [启动绑定](launch-bindings.json)。
- validation-evidence.tar.gz 保留原始构建配置和完整构建与测试日志，validation.json 中记录各日志哈希。
- evidence.tar.gz 保留精确输入、源代码差异及修改文件快照、构建配置、执行脚本、
  oracle、两组 raw 清单、manifest、canonical、计时和完整有序 CSV 验证元数据。
- 完整 raw / CSV / 依赖快照保留在仓库本地
  scratch/20261103-queue-rollback-integration/，未把数十 GB 生成文件提交到 Git。
- 第一次准备因 Git 转义中文文件名导致源文件哈希失败；改为 NUL 分隔后完成准备。
  失败发生在仿真前，相关脚本、日志及局部准备文件保留，没有删除或替换测量样本。
- 无新解码器、协议算法、网络参数或 rank/thread 限制。未执行五轮正式发布验收。

## Knowledge Sources

[集成说明](../../../implementation/queue-trace-rollback.md)、
[ADR0034](../../../adr/0034-adopt-all-family-batched-protobuf-traces.md)、
[批量格式契约](../../../protobuf-batch-development.md)、既有 Queue 实验实现和生产
writer/recorder/reader 边界。没有引入新的 UB 协议解释或声称读取不可用的规范 PDF。
