# DCQCN组合与流长：逐流吞吐和Jain

本轮在已有两个扫描包之后，增加流长档位和参数组合，并发运行独立仿真。研究目标是比较短流完成、较长窗口公平性、短时分配波动和反馈开销。输入和预测见 [experiment-plan.md](experiment-plan.md)，参数矩阵见 [matrix.yaml](matrix.yaml)，命令见 [command-manifest.yaml](command-manifest.yaml)。

439次仿真已完成，结果、稳定窗口定义和主要取舍见 [RESULTS.md](RESULTS.md)。

## 范围

- 100组筛选：CNP 5/10/20/50µs，增速timer 2/5/10/25/55µs，RateAi 40/100/200/400/800Mbps。
- 8组配置，每流256KiB、1/4/16/64/128MiB，同步和按流长缩放的错峰启动，RngRun1/2/3。主矩阵每流16WR，共288例。
- 256KiB、1/4MiB另测每流单WR，同样8配置与两种启动，run1，共48例；另3例成本canary。全部439例。
- 固定5端点单交换机、四条Write、100Gbps出口、PMTU4096、ECN/PFC/队列、AlphaGain=1/16和alpha更新5µs。原短demo输入不变。

`c10-t5-a400` 表示CNP最小间隔10µs、增速timer5µs、RateAi400Mbps。6项固定profile与按预定规则选择的2项见 [profiles.json](profiles.json)。

## 运行与复现

从仓库根目录运行，复用已构建的 `build/scratch/ns3.44-roce-quick-example-default`，各worker只写自己的目录，主线程写汇总：

```sh
python3.12 scratch/20261030-roce-dcqcn-lengths/sweep.py run --stage=canary --jobs=4
python3.12 scratch/20261030-roce-dcqcn-lengths/sweep.py run --stage=screen --jobs=4
python3.12 scratch/20261030-roce-dcqcn-lengths/sweep.py run --stage=length --jobs=4
python3.12 scratch/20261030-roce-dcqcn-lengths/sweep.py run --stage=single-wr --jobs=4
python3.12 scratch/20261030-roce-dcqcn-lengths/analyze.py
```

已有完整结果跳过，不覆盖。完整重跑前将本目录 `results/` 移到其他位置。输入、profiles和命令已登记，无需再次prepare/select；这些动作仅用于最初登记，不覆盖现有输入/选择。每例120秒超时，失败记录后继续；runner失败与性能未达目标分开显示。构建可用 `python3.12 ./ns3 build -j6 roce-quick-example`，构建期间不跑实验。

绘图使用已有NumPy/Matplotlib环境：

```sh
/Users/ytxing/workspace/retrans/.venv/bin/python scratch/20261030-roce-dcqcn-lengths/plot.py
```

输入复用首轮生成器；执行复用首轮逐例runner和生产观测器。新脚本增加并发调度、两个时间粒度的分析、逐流FCT、三次范围和流长图。原始CSV、日志、JSON和PNG/SVG存在本机忽略目录 `results/`，数值表和输入随包提交。

## 如何读Jain

观测来自目的设备 `PhyRxEnd` 唯一Write payload，早于RC接受判定；10µs稀疏箱补零。共同活跃区间按四流的首个到达箱至末个到达箱求交集，存在10µs边界精度。统计中段20%–80%，分别向内对齐10µs和100µs。

窗口平均Jain使用该区间内四流平均吞吐；分箱Jain p10描述短时分配。至少10个100µs箱才列为较长窗口Jain；这是操作性观察窗口，不证明严格稳态。短流给10µs分箱对应窗口的瞬态Jain、每流FCT和整体完成goodput。无可用对齐窗口时记不可估计。

全零箱的Jain记null，不参与分箱p10，其零吞吐仍计入窗口均值，并单独报告空箱比例。一条流零而其他流有数据时，照常计算公平性。各宽度的p10不能直接比较，生命周期总字节Jain也不用于等长流评优。

每流FCT从该流自身首次提交到最后WR完成；错峰goodput从全部流最早提交到最晚完成，包含计划错峰等待。不同流长使用不同gap，不能只将跨流长差异归因于字节数。PFC/CNP同时报告原计数及每GiB计数，暂停事件数不代表暂停时长。

## 数值与图

已生成：

- [length-summary.md](length-summary.md)：各流长/profile/启动方式的三次范围，以及较长窗口每流平均吞吐。
- [all-results.csv](all-results.csv)：逐例完整窗口、四流吞吐/FCT、CNP/PFC及归一化字段。
- [summary-table.md](summary-table.md)：全部运行和未达目标的状态。
- [single-wr-summary.md](single-wr-summary.md)：每流单WR与16WR的配对比较。
- `results/length-throughput-jain.png/.svg`、`transient-jain-fct.png/.svg`、`screen-tradeoffs.png/.svg`、`selected-fair-share.png/.svg`。

结论限于当前模型、四条Write与固定ECN/PFC条件；三随机运行和有限参数搜索不能证明总体最优。原始1MiB单WR短demo与主矩阵16WR的结果应分开阅读。
