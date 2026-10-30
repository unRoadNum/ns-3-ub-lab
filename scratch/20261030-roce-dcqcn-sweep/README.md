# RoCE incast：DCQCN 扫描与每流吞吐

这是首轮扫描记录。后续缩短CNP与增速间隔的长流结果见 [反馈/恢复间隔联合扫描](../20261030-roce-dcqcn-timers/RESULTS.md)：长流可用40Mbps小步长取得更高吞吐，但原1MiB短负载有代价。本目录配置仍作为原短demo参数及后续对照。

本实验延长 `02-incast` 的四条流，并扫描 DCQCN 的 9 个实例参数。推荐配置为：

```text
AlphaGain 0.0625
AlphaUpdateIntervalNs 5000
RateAi 400Mbps
```

CNP 间隔仍为 50 µs，速率恢复 timer 仍为 55 µs，沿用原有 ECN/PFC、队列和协议算法。原 `02-incast` 短 demo 已采用这三个参数；本目录的 `tuned-incast/` 提供每流 64 MiB 的长流版本，每个 QP 同时提交 16 条 4 MiB Write。

## 运行推荐长流

在仓库根目录执行：

```sh
python3.12 ./ns3 build -j6 roce-quick-example
python3.12 ./ns3 run --no-build \
  'scratch/roce-quick-example --case-path=scratch/20261030-roce-dcqcn-sweep/tuned-incast'
```

要采集每流时间序列，可增加 `--flow-stats-file=/tmp/incast-flow.csv --flow-bin-ns=10000`。观测默认关闭；启用后仅支持 SERIAL 和 Write。CSV 按源、目的 QP 及 PSN 去重，记录目的端设备收到的唯一 payload，位置早于 RC 接受判定。多条 WR 可共用一个 QP；去重范围限于同一 PSN 周期，本实验最大每流 128 MiB，远低于回绕长度。

CSV 是稀疏的 10 µs 分箱，分析补齐零流量箱。显示时汇总为 100 µs，吞吐为箱内字节 ×8/箱宽 ns，单位 Gbps。公平份额参考为每流 25 Gbps wire、约 24.51 Gbps payload；纳秒序列化量化和短时间分箱会有小幅舍入差异。

## 数据与图

实测结论、随机流复验和限制见 [RESULTS.md](RESULTS.md)。

- [同步四流：原参数与推荐参数](results/throughput-fair-share.png)，附同名 SVG。
- [错峰加入：每流吞吐与聚合吞吐](results/staggered-fair-share.png)，附同名 SVG。
- [9 个参数的逐项扫描](results/parameter-screen.png)，附同名 SVG。
- [全部运行的数值表](summary-table.md)；原始 `flow.csv`、控制台报告、逐例 JSON 在 `results/<case_id>/`。

三张图分别回答控制恢复是否更快、流加入及离开时带宽如何分配、参数变化有何取舍。图中画的是实际接收 payload，不是控制器的设定速率。灰色统计区间取四流共同活跃窗口的中段 60%，不包含资源排空时间；Jain 接近 1 表示窗口内分配较均匀，不意味着任意时刻完全相等。

## 复现实验

运行前写入的计划、所有输入、命令和执行状态分别见 `experiment-plan.md`、`matrix.yaml`、`command-manifest.yaml`、`run-ledger.md`。两个 YAML 文件使用兼容 YAML 1.2 的 JSON 格式，脚本仅依赖 Python 标准库。所有命令在仓库根目录串行执行：

```sh
python3.12 scratch/20261030-roce-dcqcn-sweep/sweep.py run --stage=pilot
python3.12 scratch/20261030-roce-dcqcn-sweep/sweep.py run --stage=screen
python3.12 scratch/20261030-roce-dcqcn-sweep/sweep.py run --stage=pipeline-pilot
python3.12 scratch/20261030-roce-dcqcn-sweep/sweep.py run --stage=pipeline-screen
python3.12 scratch/20261030-roce-dcqcn-sweep/sweep.py run --stage=refine
python3.12 scratch/20261030-roce-dcqcn-sweep/sweep.py run --stage=confirm
python3.12 scratch/20261030-roce-dcqcn-sweep/sweep.py run --stage=ai-refine
python3.12 scratch/20261030-roce-dcqcn-sweep/sweep.py run --stage=final-confirm
python3.12 scratch/20261030-roce-dcqcn-sweep/sweep.py run --stage=rng-confirm
python3.12 scratch/20261030-roce-dcqcn-sweep/sweep.py run --stage=late-long-confirm
```

已有结果会跳过。要完整重跑，可先将本地 `results/` 移到另一目录；`matrix.yaml` 中明确标记跳过或中止的早期成本样例不会自动重试。每例默认 120 秒超时，失败会记录，后续例继续运行。输入目录已生成；`prepare` 用于初始登记，不覆盖已有目录。

`plot.py` 需要 NumPy 和 Matplotlib。选用有这两个包的 Python 运行即可重新生成 PNG/SVG。本机绘图复用了 `/Users/ytxing/workspace/retrans/.venv/bin/python`，未创建新环境。原始结果和图片位于忽略目录 `results/`，当前工作区可直接查看；计划、输入和数值记录随实验包保存。
