# RoCE demo 实测结果

最终复验时间：2026-10-30 09:16（UTC+08:00），指标与 2026-10-29 19:00:47 的运行一致。本机 macOS/arm64，使用已有 default 构建的 `roce-quick-example`。四个场景均为 5 端点、单交换机、预配置 RC QP；`run.py` 顺序运行后退出 0，四例的 `prediction_matched` 均为 `true`。

## 指标与结果

端口 busy ratio = `wire_time_ns / (last_tx_end_ns - first_tx_ns)`，时间窗口从首帧发送开始到末帧序列化结束，包含中间空闲。payload goodput = 所有成功操作的 `completed_bytes` 总和 ×8 /（最后完成时刻 − 首次提交时刻），时间单位为 ns，结果单位为 Gbps。所有操作成功后才报告 goodput。`StopTimeNs` 只用于有限观察和资源排空。

下表的 busy ratio 均取 PORT9，即交换机发往端点 4 的 100 Gbps 出口。混合与丢包场景还有其他方向的流量，PORT9 的利用率不代表全网利用率。

| Case | payload goodput（Gbps） | PORT9 busy ratio | 成功/操作数 | 目标执行数 | 释放的本地 QP | 预测匹配 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `01-line-rate` | 97.50 | 0.9993 | 16/16 | 16 | 32 | 是 |
| `02-incast` | 53.86 | 0.5497 | 4/4 | 4 | 8 | 是 |
| `03-mixed-bidirectional` | 62.99 | 0.3222 | 40/40 | 40 | 80 | 是 |
| `04-loss-recovery` | 12.80 | 0.1203 | 4/4 | 4 | 8 | 是 |

- `01-line-rate`：PORT9 利用率超过预测的 0.98，payload goodput 位于预测的 95–100 Gbps。操作窗口为 344135 ns；交换机丢包数为 0。
- `02-incast`：ECN 标记 338 次，接收 CNP 16 次，低于链路线速的速率更新 80 次，端口 PFC 暂停合计 20 次。出口利用率超过预测的 0.50，goodput 小于出口 100 Gbps 容量；交换机丢包数为 0。`rate_cuts` 是现有报告中的低于线速更新计数，不等同于逐次速率下降次数。
- `03-mixed-bidirectional`：Write、Send、Read、CAS、FAA 各成功 8 次，完成字节与请求字节一致。所有端点 `owner_errors=0`，80 个本地 QP 释放。其 goodput 跨多个方向，并包含 Atomic 延迟提交前的等待时间。
- `04-loss-recovery`：`FAULT mode=DROP_DATA hits=1`；PORT0 发送 384 帧，超过两个原始 Write 共 256 帧，表明发生重放。丢包操作在 1065962 ns 完成；其余三个操作分别在 87336、44589、12581 ns 完成，均早于丢包操作。目标总执行数为 4，所有端点 `owner_errors=0`，8 个本地 QP 释放。故障发生在测试注入路径；交换机丢包计数为 0。

## Incast 首轮与最终配置

`02-incast/experiment-spec.md` 在首次运行前记录的预测始终为：4 次成功和执行，反馈及暂停均出现，PORT9 busy ratio ≥0.50，payload goodput ≤100 Gbps。

| 运行 | PFC pause quanta | CNP 间隔 | PORT9 busy ratio | payload goodput（Gbps） | 成功/执行 | 预测匹配 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| 首轮 | 65535 | 10 µs | 0.2716 | 26.63 | 4/4 | 否：利用率低于 0.50 |
| 最终 demo 配置 | 4096 | 50 µs | 0.5497 | 53.86 | 4/4 | 是 |

最终 `roce.conf` 显式设置实例的 PFC quanta 和 CNP 间隔。两项参数同时变化，结果只能说明该配置满足本场景预测，不能分别归因于某一参数，也不能据此宣称最优配置或公平性。

## 运行命令与证据

在仓库根目录运行：

```sh
python3.12 ./ns3 build -j6 roce-quick-example
python3.12 scratch/20261029-roce-demos/run.py
```

本机原始证据存于以下目录，日志与机器可读汇总按仓库约定不纳入版本控制：

- `scratch/20261029-roce-demos/results/summary.json` 及同目录四个 `<case>.log`：最终四例指标、逐项预测检查和模拟器报告。
- `.scratch/roce-rc/validation/demo-20261029/initial-demo-results/`：首轮四例汇总，包括 incast 未匹配的结果。
- `.scratch/roce-rc/validation/demo-20261029/incast-feedback-50us/`：最终 incast 参数的定向运行结果。
- `.scratch/roce-rc/validation/demo-20261029/`：`final-build.log`、`final-network.log`、`entry-validation-runs.json` 及新旧入口输出对照。
- `.scratch/roce-rc/validation/demo-20261029/timeout-control/`：超时路径的失败汇总和日志。
- `.scratch/roce-rc/validation/demo-20261029/closeout-validation-runs.json`、`closeout-entry-runs.json` 和 `closeout-*-mixed.log`：最终串行验收、入口退出码及输出等价证据。
- `.scratch/roce-rc/validation/demo-20261029/closeout-timeout-truncated/`、`closeout-timeout-validation.json`：截断 `RESULT` 的超时替身程序运行；四例均记录失败和解析错误，保留部分标准输出与错误输出，整轮退出 1。

四例验证功能与模型内的传输表现。满带宽结论限于 `01-line-rate` 的配置及上述指标；短流利用率不说明长期稳态吞吐。ICRC/FCS、真实内存及 verbs 使用现有抽象，CAS/FAA 的完成不证明真实内存值。DCQCN 论文复现、真实 RNIC 性能、每流公平性和更大拓扑均不在本次结果范围内。
