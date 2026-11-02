# RoCE demo 实测结果

`01-line-rate`、`03-mixed-bidirectional` 和 `04-loss-recovery` 最终复验于 2026-10-30；`02-incast` 于 2026-11-02 使用最终 ECN/PFC 水线组合复验。本机 macOS/arm64，使用 default 构建的 `roce-quick-example`。四个场景均为 5 端点、单交换机、预配置 RC QP；四例均满足各自预测。长流水线、公平性和 pause 次数证据见 [ECN/PFC 水线扫描结果](../20261102-roce-pfc-waterlines/RESULTS.md)。

## 指标与结果

端口 busy ratio = `wire_time_ns / (last_tx_end_ns - first_tx_ns)`，时间窗口从首帧发送开始到末帧序列化结束，包含中间空闲。payload goodput = 所有成功操作的 `completed_bytes` 总和 ×8 /（最后完成时刻 − 首次提交时刻），时间单位为 ns，结果单位为 Gbps。所有操作成功后才报告 goodput。`StopTimeNs` 只用于有限观察和资源排空。

下表的 busy ratio 均取 PORT9，即交换机发往端点 4 的 100 Gbps 出口。混合与丢包场景还有其他方向的流量，PORT9 的利用率不代表全网利用率。

| Case | payload goodput（Gbps） | PORT9 busy ratio | 成功/操作数 | 目标执行数 | 释放的本地 QP | 预测匹配 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `01-line-rate` | 97.50 | 0.9993 | 16/16 | 16 | 32 | 是 |
| `02-incast` | 97.87 | 1.0000 | 4/4 | 4 | 8 | 是 |
| `03-mixed-bidirectional` | 62.99 | 0.3222 | 40/40 | 40 | 80 | 是 |
| `04-loss-recovery` | 12.80 | 0.1203 | 4/4 | 4 | 8 | 是 |

- `01-line-rate`：PORT9 利用率超过预测的 0.98，payload goodput 位于预测的 95–100 Gbps。操作窗口为 344135 ns；交换机丢包数为 0。
- `02-incast`：RngRun1 的 ECN 标记1009次，接收CNP136次，低于链路线速的速率更新672次，非零PFC更新20次、独立pause区间4段。4个操作成功，释放8个本地QP，PORT9 busy ratio为1.0000，payload goodput为97.87 Gbps，交换机丢包为0。RngRun1/2/3的goodput相同，PFC更新分别为20/21/20。`rate_cuts` 是低于线速更新计数；非零PFC更新包含refresh，不等同于独立暂停区间或累计暂停时长。
- `03-mixed-bidirectional`：Write、Send、Read、CAS、FAA 各成功 8 次，完成字节与请求字节一致。所有端点 `owner_errors=0`，80 个本地 QP 释放。其 goodput 跨多个方向，并包含 Atomic 延迟提交前的等待时间。
- `04-loss-recovery`：`FAULT mode=DROP_DATA hits=1`；PORT0 发送 384 帧，超过两个原始 Write 共 256 帧，表明发生重放。丢包操作在 1065962 ns 完成；其余三个操作分别在 87336、44589、12581 ns 完成，均早于丢包操作。目标总执行数为 4，所有端点 `owner_errors=0`，8 个本地 QP 释放。故障发生在测试注入路径；交换机丢包计数为 0。

## Incast 实测配置对照

`02-incast/experiment-spec.md` 在首次运行前记录的预测始终为：4 次成功和执行，反馈及暂停均出现，PORT9 busy ratio ≥0.50，payload goodput ≤100 Gbps。

| 运行 | PFC pause quanta | CNP 间隔 | PORT9 busy ratio | payload goodput（Gbps） | 成功/执行 | 预测匹配 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| 首轮 | 65535 | 10 µs | 0.2716 | 26.63 | 4/4 | 否：利用率低于 0.50 |
| 任务 13 收尾配置 | 4096 | 50 µs | 0.5497 | 53.86 | 4/4 | 是 |
| DCQCN/PFC 最终水线组合 | 4096 | 10 µs | 1.0000 | 97.87 | 4/4 | 是 |

最终demo配置为CNP间隔10 µs、增速timer 5 µs、`AlphaGain=0.0625`、`AlphaUpdateIntervalNs=5000`、`RateAi=40Mbps`、ECN `Kmin/Kmax=32/64 KiB`、PFC `XOFF/XON=256/128 KiB`。128 MiB/流、16个流水Write、2 ms错峰的三次确认均为零丢包，稳定吞吐98.104–98.107 Gbps，稳定Jain为0.999147–0.999801，100 µs分箱Jain p10为0.991538–0.992683，非零PFC更新均为5次且只有1段实际pause。相对原8/16 KiB ECN、64/32 KiB PFC组合的平均5080.7次更新减少99.90%。完整操作goodput为94.663–95.310 Gbps，启动和尾部有代价；8 MiB同步、16个Write档的稳定吞吐约83.7 Gbps，未达调优目标。流长结果与实时图见[水线扫描报告](../20261102-roce-pfc-waterlines/RESULTS.md)。短流结果不用于推断长期公平性。

## 运行命令与证据

在仓库根目录运行：

```sh
python3.12 ./ns3 build -j6 roce-quick-example
python3.12 scratch/20261029-roce-demos/run.py
```

本机原始证据存于以下目录，日志与机器可读汇总按仓库约定不纳入版本控制：

- `scratch/20261029-roce-demos/results/summary.json` 及同目录四个 `<case>.log`：当前四例指标、逐项预测检查和模拟器报告。
- `scratch/20261102-roce-pfc-waterlines/results/`：153次水线/恢复/流长及固定2 µs AI扫描的CSV/日志/JSON、构建和套件日志；`short-final/`为当前1 MiB配置的三个RngRun，`ai-short/`为九次固定2 µs短流确认。新实验验证为`ai-only-validation.json`。
- `scratch/20261030-roce-dcqcn-sweep/results/`：79例先前参数扫描及确认的CSV/日志/JSON、每流吞吐PNG/SVG和`final-validation.json`；`final-short/`为该轮参数的历史证据。
- `.scratch/roce-rc/validation/demo-20261029/initial-demo-results/`：首轮四例汇总，包括 incast 未匹配的结果。
- `.scratch/roce-rc/validation/demo-20261029/incast-feedback-50us/`：最终 incast 参数的定向运行结果。
- `.scratch/roce-rc/validation/demo-20261029/`：`final-build.log`、`final-network.log`、`entry-validation-runs.json` 及新旧入口输出对照。
- `.scratch/roce-rc/validation/demo-20261029/timeout-control/`：超时路径的失败汇总和日志。
- `.scratch/roce-rc/validation/demo-20261029/closeout-validation-runs.json`、`closeout-entry-runs.json` 和 `closeout-*-mixed.log`：最终串行验收、入口退出码及输出等价证据。
- `.scratch/roce-rc/validation/demo-20261029/closeout-timeout-truncated/`、`closeout-timeout-validation.json`：截断 `RESULT` 的超时替身程序运行；四例均记录失败和解析错误，保留部分标准输出与错误输出，整轮退出 1。

四例验证功能与模型内的传输表现。`01-line-rate` 和当前 `02-incast` 在上述负载下接近满带宽；持续吞吐和每流公平性的结论以独立长流扫描为准。ICRC/FCS、真实内存及 verbs 使用现有抽象，CAS/FAA 的完成不证明真实内存值。DCQCN 论文复现、真实 RNIC 性能和更大拓扑均不在本次结果范围内。

固定左图增速间隔2 µs、仅减小RateAi的18次长流及九次原1MiB确认见[单因素结果](../20261102-roce-pfc-waterlines/ai-only-analysis.md)。AI400→10 Mbps将长流PFC更新均值5916.3→244.3，稳定吞吐仍98.107 Gbps；短流三档均97.8686 Gbps、80次更新。当前demo的5 µs/AI40暂停更少，继续作为最终配置。
