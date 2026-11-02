# 固定2 µs增速间隔的RateAi单因素实验

问题：在原selected-flow-throughput左图条件下，仅降低RateAi，能否减少PFC而维持吞吐和公平性？
对照为AI400Mbps；处理为AI10/20/40/100/200Mbps；每档RngSeed1、RngRun1/2/3，共18次。对照重新运行以获得相同的pause区间/时间观测，历史对照不与新结果混合平均。
固定ECN32/64KiB、PFC256/128KiB、CNP10µs、RateIncreaseTimer2µs、AlphaGain1/16、alpha更新5µs、HyperAiRate100Mbps、FastRecoveryLimit5、ByteCounterThreshold10MiB、InitialRate0bps（线路速率启动）。固定100Gbps四源到单接收者、单交换机、PMTU4096、每流128MiB、16个流水Write、2ms错峰、PFC quanta4096和refresh10µs、SERIAL runner及相同观测。
预测：降低AI可降低恢复过冲，减少PFC非零更新和实际累计暂停；但过低AI可能降低吞吐或恶化公平性。原性能目标为稳定payload≥90Gbps、窗口Jain≥0.98、100µs分箱Jain p10≥0.95；选择时优先保持≥97Gbps且PFC少。反证是PFC不降，或以性能、完成数、字节完整性、丢包为代价。
证据：每例console.log、flow.csv、summary.json；完整操作goodput、共同活跃中段60%（向内100µs对齐）的聚合吞吐/每流吞吐/Jain/p10；非零PFC更新（含refresh）、源端口优先级独立pause区间与累计时间、入口单队列峰值。每次仿真是重复单位；100µs箱不是独立重复。
checkpoint_policy: continue_full_matrix。18次均执行并保留负结果；最多8个独立进程，各写独立目录，主线程汇总。逐例comparison_status沿用原性能目标；针对“减少PFC且近线速”的判断另在分析表中报告。
候选若拟用于最终demo，另登记原1MiB同步四Write的三次确认；只报告完整操作goodput及完整性，不从短窗口声称稳态。
生成入口：sweep.py prepare-ai-only；输入为原demo配置和上述显式覆盖；输出为本包cases、追加matrix、command-manifest和run-ledger。已有case跳过，结果和历史预测均不改写；错误抛出，不执行仿真。运行入口：sweep.py run --jobs=8。
