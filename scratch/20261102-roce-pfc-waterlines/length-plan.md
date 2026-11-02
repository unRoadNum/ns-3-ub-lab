# 最终配置的同步流长确认

固定最终 ECN32/64KiB、PFC256/128KiB、CNP10us/timer5us/AI40Mbps，以及原alpha和PFC刷新设置。
四源同步、每QP16个流水Write；仅改变每流总长8/32/64/128MiB，每档RngRun1/2/3。原128MiB、2ms错峰确认独立保留，不把启动方式差异归因为流长效应。
预测：四个长度档均无损完成，稳定窗口吞吐≥90Gbps、Jain≥0.98、100us分箱p10≥0.95；记录PFC实际区间、非零更新和入口峰值。零PFC允许，目标是少暂停且性能合格。1MiB原demo只另报操作goodput，不从其短窗口声称稳态。
checkpoint_policy: continue_full_matrix。保持完整12次结果和负结果。每例console.log/flow.csv/summary.json，沿用目的设备首次唯一Write payload观测和共同活跃中段60%、100us对齐指标。
