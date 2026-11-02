# ECN/PFC 水线扫描

固定 `02-incast` 长流工作负载，比较 ECN/PFC 水线与 CNP/恢复间隔、AI增幅的配合；再用同步流长和原短流确认。实验解释和完整负结果见 [RESULTS.md](RESULTS.md)。

最终选择ECN32/64 KiB、PFC256/128 KiB、CNP10 µs、增速5 µs、AI40 Mbps。可直接运行的128 MiB错峰输入在[selected-incast](selected-incast/experiment-spec.md)。135次登记运行、6次短流筛选及最终三个短流RngRun各自留存；图表包含25 Gbps线路公平份额参考。

准备并发运行、汇总和绘图：

```sh
python3.12 scratch/20261102-roce-pfc-waterlines/sweep.py prepare
python3.12 scratch/20261102-roce-pfc-waterlines/sweep.py prepare-recovery
python3.12 scratch/20261102-roce-pfc-waterlines/sweep.py prepare-refine
python3.12 scratch/20261102-roce-pfc-waterlines/sweep.py prepare-length
python3.12 scratch/20261102-roce-pfc-waterlines/sweep.py run --jobs=8
python3.12 scratch/20261102-roce-pfc-waterlines/short_screen.py
python3.12 scratch/20261102-roce-pfc-waterlines/analyze.py
/Users/ytxing/workspace/retrans/.venv/bin/python scratch/20261102-roce-pfc-waterlines/plot.py
```

准备脚本只追加缺少的case；运行脚本跳过已有汇总。全新复验先把原results目录移到其他位置存档。每次仿真均为SERIAL，最多8个独立进程各写自己的目录，主线程汇总；结果中的失败和性能不匹配不因脚本执行结束而变成PASS。

中断后恢复时，runner先从已完成的逐例summary重建汇总；未完成目录移入results/attempts后再重试，已有输出继续可查。汇总通过临时文件替换写入，单个worker异常落盘为失败并继续其他case。短流筛选超时保存部分输出，启动异常保存错误信息，均继续后续case；进程/worker错误返回非零，性能不匹配通过逐例状态判断。

恢复和失败路径检查：`python3.12 -m unittest discover -s scratch/20261102-roce-pfc-waterlines -p test_recovery.py`，五项测试使用临时目录和模拟进程结果，不启动仿真。

`results/` 保存逐例日志、`flow.csv`、原始汇总和验证日志，按约定忽略。`all-runs.csv`、`grouped-summary.csv`、热图和逐流曲线随包保存。PORT追加独立pause区间和按优先级累计暂停ns，SWITCH追加入口单队列峰值；TIMELINE记录首次事件。非零PFC更新含refresh，暂停时间不等于应用阻塞时间。

复用现有Python3.12执行仿真和分析，Matplotlib/NumPy使用本机已有绘图环境。图脚本在macOS上从已安装PingFang TTC中选择SC字体面，缓存只写入忽略的results目录；其他系统优先已安装的思源或Noto CJK字体。算法、默认值和UB路径沿用原实现。
