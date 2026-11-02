# 大水线下的反馈与增速联合扫描

目标：在 ECN 64/128 KiB、固定 PFC 256/128 KiB 下，减少 PFC 使用，同时保持四流近线速和稳定公平性。
对照是高水线矩阵同水线的 CNP10us/timer2us/AI400Mbps；处理是 CNP={2,5,10}us × timer={2,5}us × AI={40,100}Mbps，12 个组合各 RngRun1/2/3。
固定四源到单目标、单交换机、每流128MiB、16个流水Write、2ms错峰、PMTU4096、100Gbps、AlphaGain1/16、alpha更新5us、Pmax1、quanta4096和refresh10us。使用同一 SERIAL quick runner；每次运行是重复单位，100us箱不是独立重复。
预测：较小AI和较密CNP在大水线下可减少PFC；吞吐≥90Gbps、稳定Jain≥0.98、100us分箱Jain p10≥0.95是原调优目标。若减pause以吞吐、公平性或完整性为代价，则不选为最终demo。不对三项同时变化作单变量解释。
证据：每例console.log、flow.csv、summary.json；记录完成/字节/释放/丢包、稳定吞吐、Jain、分箱p10、非零PFC更新、独立暂停区间、按优先级累计暂停ns、入口单队列峰值和首次反馈时序。新观测复用已有trace，只读更新指标。
checkpoint_policy: continue_full_matrix。全部预定组合运行并保留失败和不匹配；进程输出目录独立，主线程写汇总。算法和默认值均沿用。历史低/高水线结果继续单独分组，不与本轮混合计算均值。
