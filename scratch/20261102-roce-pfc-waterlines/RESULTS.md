# ECN/PFC 水线与 DCQCN 配合实测

2026-11-02，macOS/arm64，default 构建。每个仿真使用 SERIAL，独立仿真最多8路并发。

最终 `02-incast` 采用 **ECN Kmin/Kmax=32/64 KiB、PFC XOFF/XON=256/128 KiB、CNP=10 µs、增速 timer=5 µs、RateAi=40 Mbps**。128 MiB错峰长流三次均只有 **5次非零PFC更新、1段实际暂停**，稳定吞吐 **98.104–98.107 Gbps**。原1 MiB短demo三次均为 **97.87 Gbps**，PFC更新为 **20、21、20** 次。

随后固定左图timer2 µs，仅扫RateAi10/20/40/100/200/400 Mbps，各3次：AI10仍有242–248次更新，较AI400减少95.87%，稳定98.107 Gbps、Jain≥0.999115。九次原1MiB短流的AI10/40/400均为97.8686 Gbps、80次更新/16段pause。详见[本轮单因素结果、逐流公平性和图表](ai-only-analysis.md)；按尽量少PFC的目标，最终demo仍采用上面的timer5 µs/AI40。新增18次长流全部完整无损、性能匹配，主矩阵现为153次（150完整无损、134性能匹配、16性能不匹配、3次PFC-off诊断失败）。下文135次为此前水线及联合扫描范围。

## 最终参数

| 参数 | 最终值 |
| --- | ---: |
| KminBytes / KmaxBytes | 32768 / 65536（32/64 KiB） |
| PfcXoffBytes / PfcXonBytes | 262144 / 131072（256/128 KiB） |
| CnpIntervalNs | 10000（10 µs） |
| RateIncreaseTimerNs | 5000（5 µs） |
| RateAi | 40 Mbps |
| AlphaGain / AlphaUpdateIntervalNs | 0.0625 / 5000 |
| Pmax / PfcQuanta / PfcRefreshIntervalNs | 1 / 4096 / 10000 |

ECN相对原8/16 KiB扩大4倍，约为8/16个4096 B payload的量级；实际队列还计入协议开销。PFC相对原64/32 KiB扩大4倍。所有参数通过实例roce.conf设置。

## 长流选择依据

以下均为四流、128 MiB/流、同QP上16个流水Write、2 ms错峰，各RngRun1/2/3。每例64个操作和执行成功，唯一到达字节与请求相同，8个本地QP释放，交换机零丢包。

| 配置 | 操作goodput Gbps | 稳定payload Gbps | 稳定Jain | 100 µs分箱Jain p10 | 非零PFC更新/运行 |
| --- | ---: | ---: | ---: | ---: | ---: |
| ECN8/16、PFC64/32 KiB；CNP10/timer2 µs、AI400 Mbps | 97.929–97.950 | 98.108–98.109 | 0.971718–1.000000 | 0.968575–0.999966 | 3053–9107；均值5080.7 |
| ECN32/64、PFC256/128 KiB；CNP10/timer2 µs、AI400 Mbps | 97.972–97.976 | 98.109 | 1.000000 | 0.999966 | 5901–5936；均值5916.3 |
| **最终：ECN32/64、PFC256/128 KiB；CNP10/timer5 µs、AI40 Mbps** | **94.663–95.310** | **98.104–98.107** | **0.999147–0.999801** | **0.991538–0.992683** | **5、5、5** |

非零PFC更新均值相对原水线减少 **99.90%**，相对同水线AI400/timer2对照减少 **99.92%**。稳定吞吐基本相同，完整操作goodput较低，启动和尾部仍有代价。选择同时考虑短流、完整性、公平性和暂停使用量，不按单次最低计数排名。

最终每次只有1段源端口/优先级pause，累计 **43.010–43.229 µs**；入口单队列峰值均为 **266112 B（259.875 KiB）**。四个源的累计暂停时间是各端口/优先级时间之和，不等于应用阻塞时间。首次pause生效在6.054–6.071 ms；第四流计划在6.001 ms加入。首次mark约2.004 ms，CNP RX和首次低于线速更新约2.008 ms。

全部数值见 [all-runs.csv](all-runs.csv)、[summary-table.md](summary-table.md)，选择记录见 [selection.json](selection.json)，长流输入见 [selected-incast](selected-incast/experiment-spec.md)。

## 实时吞吐和 fair share

![同水线对照与最终配置的逐流、聚合吞吐和分箱Jain](selected-flow-throughput.png)

曲线使用RngRun1的目的设备首次唯一到达Write payload，10 µs稀疏记录补零后合为100 µs箱；四流用不同颜色和线型。虚线是四流竞争时 **25 Gbps线路公平份额**；payload需扣除协议开销，满PMTU近似为每流24.51 Gbps。灰色区间是各运行共同活跃区间的中段60%，向内对齐100 µs。加入、退出与微秒级振荡不包含在稳定均值里。

最终配置单独展示三次运行逐时刻均值；浅色带表示三次运行的实测min–max范围，不是置信区间。每条曲线使用100 µs分箱，不额外做时间平滑。三次记录按仿真时间对齐，图展示共同覆盖的时间段；灰色区间为三个稳态统计窗口的交集。均值可能减弱不同运行中时刻不一致的波动，单次行为应参照上面的RngRun1对照图：

![最终5 µs / AI40 Mbps配置的三次运行平均吞吐和fair share](selected-final-flow-throughput.png)

| RngRun | 流0 Gbps | 流1 Gbps | 流2 Gbps | 流3 Gbps | 稳定Jain | 分箱Jain p10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 25.1430 | 24.1710 | 25.2663 | 23.5267 | 0.999147 | 0.992683 |
| 2 | 24.1910 | 24.9825 | 24.1480 | 24.7837 | 0.999780 | 0.991626 |
| 3 | 24.8671 | 24.0653 | 24.3197 | 24.8524 | 0.999801 | 0.991538 |

三次运行是重复单位，时间箱不是独立重复。对照图展示RngRun1，最终配置专图展示三次均值和范围，表格列出全部三个重复的统计值。

## 扫描范围与负结果

共登记 **135次**：初轮低水线和PFC-off诊断30次、高水线36次、CNP/timer/AI联合扫描及观测对照39次、交互确认18次、流长确认12次。132次完整无损成功，PFC-off的3次失败保留。116次满足原吞吐≥90 Gbps、稳定Jain≥0.98、分箱p10≥0.95目标；16次成功运行未达到性能目标。另有6次原1 MiB短流交叉检查。

- 低水线：ECN8/16、16/32、32/64 KiB × PFC16/8、32/16、64/32 KiB，各3次。
- 高水线：ECN16/32、32/64、64/128 KiB × PFC128/64、256/128、512/256、768/384 KiB，各3次；CNP10/timer2 µs、AI400 Mbps。
- 联合扫描：ECN64/128、PFC256/128 KiB；CNP={2,5,10} µs × timer={2,5} µs × AI={40,100} Mbps，各3次，加3次AI400/timer2观测对照。
- 交互确认：ECN32/64配PFC128/64或256/128、ECN64/128配PFC128/64 KiB；分别搭配CNP5/timer2/AI40与CNP10/timer5/AI40，各3次。

![高水线的非零PFC更新均值](highwaterline-pfc-events.png)

单独扩大水线的收益有限。固定AI400/timer2时，ECN16/32配PFC128/64、256/128、512/256、768/384 KiB的PFC更新均值依次约7094、5984、5330、5091；ECN32/64对应7062、5916、5320、5059。高水线36次全部无损、约98.109 Gbps、Jain约1，仍有大量pause更新。ECN64/128的完整数据同样留在汇总表。

![大水线下CNP、增速间隔和增幅联合扫描](recovery-response.png)

最终低PFC依赖水线和反馈/恢复参数配合。在ECN64/128、PFC256/128 KiB下，CNP10/timer2/AI40为285–295次更新、约98.108 Gbps；CNP10/timer5/AI40为5–14次、97.776–97.793 Gbps。ECN32/64配最终恢复参数后，三次均为5次、98.104–98.107 Gbps。

更短CNP也有代价：ECN64/128、PFC256/128 KiB下，CNP2/timer2/AI40无PFC，但只有90.148–91.278 Gbps；CNP2/timer2/AI100为83.858–85.721 Gbps，某次Jain约0.75。不能按PFC为零直接选优。

6次原1 MiB短流交叉检查中，ECN32/64、PFC256/128、CNP5/timer2/AI40为57.34 Gbps且未出现PFC，原demo预测不匹配；同水线CNP10/timer5/AI40为97.87 Gbps且出现PFC。输入见 [short-screen-manifest.json](short-screen-manifest.json)，结果见 `results/short-screen/summary.json`。每例spec声明单次筛选，不声称稳态公平性。

初轮27次启用PFC的低水线运行中有9次PFC早于首次低于线速更新。旧CNP10/timer2/AI400配置的3次PFC-off诊断均失败，switch drops为16446、17000、17001；该结果不能推广到其他反馈配置。

## 最终配置的流长确认

四源同步，每QP16个流水Write，仅改变每流总量，各3个RngRun。128 MiB错峰另列，避免把启动方式差异归因为流长。

| MiB/流；启动 | 操作goodput Gbps | 稳定payload Gbps | 稳定Jain | 分箱Jain p10 | PFC更新 | pause区间 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8；同步 | 85.090–85.276 | 83.740–83.777 | 0.999982–0.999999 | 0.999645–0.999889 | 20–21 | 4 |
| 32；同步 | 90.553–92.108 | 97.991–98.105 | 0.999337–0.999890 | 0.995135–0.996667 | 20–21 | 4 |
| 64；同步 | 95.029–95.814 | 98.084–98.106 | 0.999257–0.999884 | 0.992063–0.995512 | 20–21 | 4 |
| 128；同步 | 94.173–95.652 | 98.102–98.107 | 0.998275–0.999088 | 0.988403–0.990746 | 20–21 | 4 |
| 128；2ms错峰 | 94.663–95.310 | 98.104–98.107 | 0.999147–0.999801 | 0.991538–0.992683 | 5 | 1 |

![最终配置的同步流长确认](length-response.png)

8 MiB三次均未达到≥90 Gbps吞吐目标，是这组参数的限制。原1 MiB、每QP一条Write的demo三次完整操作goodput均为97.8686 Gbps、PFC更新20/21/20、各4段pause、零丢包。它与表中16条Write工作负载不同，不从1 MiB和8 MiB推导单调流长效应。

## 队列语义和容量

ECN读取出口VOQ+egress backlog；固定PFC读取每个输入、每个优先级的ingress总占用，两者不在同一个队列。代码为 `roce-switch.cc:GetOutputPriorityBytes/MaybeMarkPacket/UpdatePfc` 与 `ub-pfc.cc:Evaluate`。分析参考 `.agents/skills/openusim-references/congestion-control-and-pfc-lessons.md`。

默认每ingress queue有1 MiB reserve，shared pool和额外headroom为0（`ub-queue-manager.h`和`CheckIngressAdmission`）。最终XOFF256 KiB到1 MiB上限之间有768 KiB尚未使用的reserve；实测峰值259.875 KiB。该余量不是额外headroom。扫描最高XOFF768 KiB留下256 KiB reserve余量；高水线36次无丢包，但当时尚无峰值观测，不能给出实测峰值。

较大XOFF/XON允许更大队列并扩大回差，可能以排队或更长单次暂停换取较少更新。quanta4096在100 Gbps下约20.97 µs，refresh10 µs，因此一次pause常有多次非零更新。

runner追加 `PORT pfc_pause_episodes/pfc_paused_priority_ns`、`SWITCH peak_ingress_queue_bytes`和`TIMELINE`，仅使用既有trace。pause在设备收到非零quanta时开始，在零quanta resume/expiry时结束，报告时裁剪到停止时刻；不同优先级的时间相加。它测量应用的pause，不测量应用工作阻塞。TIMELINE的PFC时刻不是交换机跨过XOFF的时刻；first_rate_cut_ns及rate_cuts沿用低于线速更新口径。MPI报告的端点首次时间只覆盖报告rank的本地端点；本扫描均为SERIAL。

## 验证与复现

quick构建、全量 `ninja -C cmake-cache -j6`、四demo、roce-pfc、roce-dcqcn、roce-switch-fabric和roce-network-example均退出0。最后一项覆盖SERIAL/MTP/MPI/HYBRID，耗时10.467s。新旧入口正式mixed输出逐字节一致，5项CLI检查符合预期。3次observer对照在原有吞吐、公平性、字节、ECN/CNP/PFC和丢包指标上与先前运行精确相等。Python语法和差异空白检查通过。

恢复/异常处理的五项临时目录测试通过：子结果恢复、未完成目录存档重试、截断汇总恢复、单worker异常继续、短流超时/启动异常保存输出并继续。六个真实短流重放数值一致。runner汇总用临时文件替换；中断的旧输出留在results/attempts。C++格式化后全量/quick构建、四demo与四模式系统套件再次退出0，系统套件9.242s。最终独立数值和代码只读复审均为0项剩余finding。

```sh
python3.12 ./ns3 build -j6 roce-quick-example
python3.12 scratch/20261102-roce-pfc-waterlines/sweep.py prepare
python3.12 scratch/20261102-roce-pfc-waterlines/sweep.py prepare-recovery
python3.12 scratch/20261102-roce-pfc-waterlines/sweep.py prepare-refine
python3.12 scratch/20261102-roce-pfc-waterlines/sweep.py prepare-length
python3.12 scratch/20261102-roce-pfc-waterlines/sweep.py run --jobs=8
python3.12 scratch/20261102-roce-pfc-waterlines/short_screen.py
python3.12 scratch/20261102-roce-pfc-waterlines/analyze.py
/Users/ytxing/workspace/retrans/.venv/bin/python scratch/20261102-roce-pfc-waterlines/plot.py
python3.12 scratch/20261029-roce-demos/run.py
```

输入、计划、命令和派生CSV/PNG/SVG随实验包保存。`results/`不提交，保存135次逐例console.log/flow.csv/summary.json、validation.json、构建/测试日志、short-final/和短流筛选结果。已有汇总的case不会自动重跑；全新复验前先将原results移到其他目录存档，再执行矩阵。

绘图使用Matplotlib；中文用本机PingFang SC，从已安装TTC选择SC字体面的缓存仅写入忽略的results/plot-fonts/。误差线是3次运行的观察范围，不是置信区间。

## 限制

- 单交换机、四条Write流、固定PFC和当前低延迟；未验证更大incast、其他RTT、动态PFC、多优先级或真实RNIC。
- 8 MiB同步档未达吞吐目标，完整操作goodput与中段稳定吞吐不同；不保证所有流长最优。
- 100 µs箱不揭示微秒振荡；未保存连续ingress/output曲线或完整alpha轨迹，只有入口峰值、首次事件和pause时间总计。
- receiver唯一payload在RC接受前计数，另用成功完成、执行/字节/释放验证完整性；PSN去重限单周期，本次最大128 MiB/流。
- 纳秒序列化量化会使payload/wire比率与连续时间近似有小偏差，不据此声称硬件超过线速。全仓库单元测试和DCQCN论文复现未执行。
