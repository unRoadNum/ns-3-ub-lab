# 固定2 µs增速间隔的原1 MiB短流确认

比较AI10（本轮长流最少PFC）、40和400Mbps，每档RngRun1/2/3，共9次。仅改变RateAi；固定ECN32/64KiB、PFC256/128KiB、CNP10µs、timer2µs和原alpha/PFC设置。使用原02-incast四个同步1MiB Write，每QP一条，不与16条流水Write长流混合归因。预测各档完整操作goodput≥90Gbps、4次操作和执行成功、完成字节匹配、8个本地QP释放、交换机零丢包；较低AI可能减少pause，但短流不一定经历足够多AI阶段。反证是吞吐不足、完整性失败或PFC不减；保留全部结果。证据为results/ai-short的console和summary，派生ai-short-runs.csv；不声称短流稳态Jain。

checkpoint_policy: continue_full_matrix。生成和运行入口short_screen.py --ai-only；输入为登记长流配置及原demo workload，生成cases/ai-short-*和ai-short-manifest.json，仅覆盖本组同名输入/汇总，逐例日志各自保存；超时和启动异常留存后继续，错误退出非零。
