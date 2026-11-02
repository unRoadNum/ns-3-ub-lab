# ECN/PFC 高水线补充实验

固定四流单瓶颈长流工作负载：每流 128 MiB、16 个流水 WRITE、2 ms 错峰、100 Gbps 输入和出口，DCQCN 固定为 CNP 10 us、增速 timer 2 us、RateAi 400 Mbps、AlphaGain 1/16、alpha 更新 5 us。每个 ECN/PFC 组合使用 RngRun 1/2/3。

ECN 档位为 baseline 16/32 KiB、late 32/64 KiB、high 64/128 KiB；PFC 档位为 large 128/64 KiB、xlarge 256/128 KiB、xxlarge 512/256 KiB、reserve 768/384 KiB。最高 XOFF 低于每 ingress queue 的 1 MiB reserve，并保留约 256 KiB 余量。ECN 观察出口 VOQ+egress，PFC 观察每个输入 ingress 总量，因此水线数值只作为相对实验因素，不能直接视作同一队列。

每例保存 `flow.csv`、quick runner 输出、事件时间线和汇总 JSON。主要响应为 100 us 稳定窗口聚合吞吐、四流 Jain、100 us 分箱 Jain p10、PFC/CNP/ECN 计数、丢包和首次事件顺序。历史低水线扫描及其结果保持不变。

追加的单因素RateAi实验独立登记于[ai-only-plan.md](ai-only-plan.md)，原1MiB确认见[ai-short-plan.md](ai-short-plan.md)。两组均为continue_full_matrix；主矩阵包含18次新长流，九次短流使用独立manifest和汇总，不混入长流分组。
