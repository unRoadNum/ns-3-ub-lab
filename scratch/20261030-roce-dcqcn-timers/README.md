# CNP 与增速间隔联合扫描

后续扩展到256KiB–128MiB和更多增幅组合的结果见 [多流长与Jain确认](../20261030-roce-dcqcn-lengths/RESULTS.md)，并列窗口平均Jain、分箱p10和逐流FCT。

本目录承接 [DCQCN 首轮扫描](../20261030-roce-dcqcn-sweep/README.md)，检验缩短反馈和增速间隔，是否能用较小的增速步长改善 incast。`CnpIntervalNs` 控制每 QP 成功提交 CNP 的最小间隔；`RateIncreaseTimerNs` 控制时间驱动恢复间隔；`AlphaUpdateIntervalNs` 控制 alpha 衰减间隔，三者作用不同。

输入与预测在运行前登记于 [experiment-plan.md](experiment-plan.md)、[matrix.yaml](matrix.yaml) 和 [command-manifest.yaml](command-manifest.yaml)。阶段状态见 [run-ledger.md](run-ledger.md)，实测结论见 [RESULTS.md](RESULTS.md)，全部58例见 [summary-table.md](summary-table.md)。所有输入采用 RoCE native `roce.conf` 和 `workload.txt`。

长流配置采用 `CnpIntervalNs=5000`、`RateIncreaseTimerNs=2000`、`RateAi=40Mbps`，alpha gain=1/16、alpha更新间隔5µs。输入在 `tuned-incast/`，每流64MiB，同QP16条Write。128MiB错峰三次确认的窗口聚合约98.10Gbps、均值Jain≥.9992。该配置在原1MiB短负载上goodput下降，因此适用范围是本次长流；原短demo采用首轮参数。

在仓库根目录直接运行长流：

```sh
python3.12 ./ns3 run --no-build \
  'scratch/roce-quick-example --case-path=scratch/20261030-roce-dcqcn-timers/tuned-incast --flow-stats-file=/tmp/timed-incast.csv --flow-bin-ns=10000'
```

## 复现

使用已构建的 `build/scratch/ns3.44-roce-quick-example-default`，从仓库根目录依次运行：

```sh
python3.12 scratch/20261030-roce-dcqcn-timers/sweep.py run --stage=timer-screen
python3.12 scratch/20261030-roce-dcqcn-timers/sweep.py run --stage=stagger-confirm
python3.12 scratch/20261030-roce-dcqcn-timers/sweep.py run --stage=long-confirm
python3.12 scratch/20261030-roce-dcqcn-timers/sweep.py run --stage=final-confirm
```

缺少二进制时先运行 `python3.12 ./ns3 build -j6 roce-quick-example`。四个阶段串行执行，已有汇总会跳过；完整重跑前将本目录 `results/` 移到别处。`prepare --stage=timer-screen` 仅用于初始登记，已存在的输入不能再次生成。后续确认阶段按运行前登记的矩阵执行。

`sweep.py` 复用首轮脚本的生成、执行与指标计算。`plot.py` 复用首轮绘图工具；使用已有 NumPy/Matplotlib 环境执行，例如本机 `/Users/ytxing/workspace/retrans/.venv/bin/python scratch/20261030-roce-dcqcn-timers/plot.py`。PNG/SVG 与日志、逐例 CSV/JSON 位于忽略目录 `results/`。

## 测量边界

曲线统计目的设备 `PhyRxEnd` 首次到达的唯一 Write payload，早于 RC 接受判定；完成字节、执行计数、资源释放和丢包另行核对。10 µs 稀疏分箱补零，显示为 100 µs 箱。窗口取四流共同活跃区间的中段 60%，向内对齐 100 µs。每流公平参考是 25 Gbps wire，约 24.51 Gbps payload。操作 goodput 从首次提交到最后成功完成计算。

不同流长分别比较计数，并在报告中给出每 GiB 的 CNP/PFC 次数。三个随机运行用于描述确认范围；时间箱不作为独立重复。结论限于单交换机四流、当前 ECN/PFC 和模型，不等同于真实 RNIC 或标准 DCQCN 论文验证。
