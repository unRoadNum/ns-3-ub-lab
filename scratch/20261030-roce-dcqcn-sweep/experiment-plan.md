# RoCE 长流 incast DCQCN 参数扫描

用户目标：提高02-incast吞吐，延长四流观察控制过程，画实际接收吞吐时间曲线并检查公平份额。用户已授权扫描和绘图；本计划在数据采集前写入。当前阶段为探索性参数优化。

## Claim and simulator boundary

固定5端点单交换机、4×100 Gbps竞争100 Gbps、同优先级、相同静态路由。将四条Write各延长到64 MiB，考察DCQCN反馈、alpha与恢复参数能否同时得到高利用率和公平份额。8 MiB canary只用于测量运行成本和观测正确性，不用于选优。

控制为调优前02-incast的网络配置，加上64 MiB工作负载和200 ms有限观察期；所有DCQCN默认值显式写入。扫描期间不改写原短流demo。CNP会重置两个恢复计时器，先逐项扫描9个可配置DCQCN参数，再在已登记的新阶段考察关键交互。ECN/PFC参数在首轮固定；若后续扫描，会独立分组记录。

## Control and treatments

阶段screen：一条64 MiB长流对照；CnpIntervalNs、AlphaGain、AlphaUpdateIntervalNs、RateIncreaseTimerNs、ByteCounterThreshold、FastRecoveryLimit、RateAi、HyperAiRate、InitialRate各自变化，其余配置固定。具体值见sweep.py SCREEN及运行前生成的matrix.yaml。之后的组合是interaction-study，不用组合结果声称单变量因果效果。

## Predictions and falsification

CNP间隔50 µs而恢复timer55 µs可能抑制恢复；将恢复timer缩短到反馈间隔以下，或延长CNP间隔，预期能改善持续流利用率。更快增速/更低字节阈值可能改善吞吐，也可能引起更强振荡和不公平；参数方向均属于待检验预测。无改善、操作失败、收包不全、丢包或公平性下降均保留为负结果。

预先定义调优目标：四条操作全部完成、8个本地QP释放、每流目的端唯一到达字节恰为请求字节；共同活跃区间中段60%的聚合payload吞吐≥90 Gbps、平均吞吐Jain≥0.98、100 µs分箱Jain的第10百分位≥0.95。阈值是本次优化目标，不宣称协议保证；未达到时如实报告。

## Metrics and evidence

flow.csv采集目的端PhyRxEnd的Write payload，经生产DecodeRoceDatagram、BTH与RETH解码，按流及PSN去重。该指标早于RC接受判定；用完成字节、执行计数和交换机丢包另行核对。10 µs原始分箱，缺失箱按0计入；绘图默认100 µs分箱，另画启动或振荡局部视图。

共同活跃窗口从四流首次到达的最大时刻，到四流最后唯一数据到达的最小时刻；统计其中20%–80%区间，向内对齐100 µs。避免结束后少数剩余流独占出口造成虚假公平判断。不把时间分箱当独立重复实验。初轮固定RngSeed=1/RngRun=1；Pmax=1时Kmin到Kmax之间仍为概率标记，因此最终候选增加RngRun=2/3复验，另做更长流和不同启动偏移复验。

每流线速公平参考25 Gbps；payload参考约24.51 Gbps（25×4096/4178），并非25 Gbps payload。控制器速率不替代实测接收吞吐。操作goodput取首次提交到最后完成，不使用200 ms排空观察期。

## Execution and checkpoint policy

checkpoint_policy: continue_full_matrix。单机现有Python3.12与已构建二进制，构建和仿真串行运行；canary记录墙钟时间后决定扩大规模是否需要远端。每例120秒墙钟超时；失败与预测不匹配记录后继续。每例独立输出目录，已有结果跳过，禁止覆盖原始证据。

RoCE native case inputs为roce.conf和workload.txt；不使用UB的CSV拓扑、TP或network_attribute.txt。matrix.yaml/command-manifest.yaml采用JSON兼容的YAML1.2，不依赖PyYAML。生成器只在prepare动作生成输入和计划，run动作只执行已登记命令。结果在results/，输入在cases/；run-ledger.md记录每例状态、耗时、退出码和指标；console.log、flow.csv、summary.json为每例证据。

## Figure plan

用Matplotlib输出中文PNG/SVG：长流对照与最终候选的每流时间曲线、聚合吞吐、Jain曲线；标出共同测量区间与24.51 Gbps/流参考。参数扫描用按参数分组的吞吐与公平性比较图。数据全部来自flow.csv及summary.json，不画假定的公平收敛曲线。

## Runtime sizing revision (before pipeline data collection)

单条64 MiB Write对照耗时78.816秒且RSS约3.4 GB，完成后停止该批次；下一例已启动但中止，其余25例未运行，状态和运行成本记录均保存。为减小单条消息接收组装成本，新增pipeline-pilot（每流4×4 MiB）和pipeline-screen（每流16×4 MiB，共64 MiB）。全部WR在1000 ns提交到同一QP；现有每QP16个WR窗口可接受完整流水。原始参数方向预测和公平性目标保持不变，新阶段所有控制/处理均使用相同分块负载。原single-WR对照只用于成本观察，不与pipeline参数处理作单变量因果比较。后续矩阵登记在执行前完成。

## Interaction-study refinement (registered before execution)

首轮5 µs恢复timer达到约98.1 Gbps，但PFC暂停为9000次；CNP=100 µs则约96.18 Gbps稳态、92次暂停。第二阶段以同一64 MiB流水负载考察alpha衰减与恢复的交互，以免单纯快速升速依赖高频PFC也被解释成DCQCN平滑收敛。组合矩阵：AlphaGain={1/64,1/16,1/4} × AlphaUpdateIntervalNs={5000,10000} × RateIncreaseTimerNs={10000,25000,55000}，CNP固定50000；另在CNP100000下考察gain={1/16,1/4} × alphaTimer={5000,10000}、recovery55000。所有其他参数保持对照。共22例，均为interaction-study。

选择规则：先满足既定正确性和公平性目标，再在稳态payload≥95 Gbps的配置中优先较少PFC暂停，报告goodput和振荡，不将时间分箱当重复。未找到≥95配置时回退到既定≥90目标，并如实报告。最终错峰/长时复验只测试筛选候选，不改写首轮目标。

## Confirmation block (registered before execution)

比较较少暂停候选A（AlphaGain=1/64、AlphaUpdateIntervalNs=5000，其余原值）与折中候选B（AlphaGain=1/16、AlphaUpdateIntervalNs=5000，其余原值）。两者分别复验128 MiB/流（同QP16×8 MiB）及64 MiB/流错峰0/2/4/6ms；并复验原参数和5µs恢复高PFC配置在相同错峰负载下的行为。另在原1 MiB/流短负载下分别验证A/B。选择仍依据共同活跃窗口的目标与PFC/操作goodput折中；同时报告未达到目标的场景，不能用单次同步启动保证一般公平收敛。

## Additive recovery refinement (registered before execution)

错峰结果显示候选B在四流共同活跃时Jain约0.990，但流陆续结束后空闲带宽回收较慢。本阶段固定B的alpha参数，对RateAi={100,200,400,800}Mbps分别运行同步与错峰64 MiB负载（共8例），与B原40Mbps已有结果比较。预测较大增速步长可提高退出流之后的带宽回收，但也可能增加PFC和振荡。新增选优要求：两种启动负载均完成，错峰操作goodput≥90Gbps，共同活跃窗口Jain≥0.98，100µs分箱第10百分位Jain≥0.95，PFC暂停<1000；达不到时继续报告B的限制，不声称已解决。

## Final candidate validation (registered before execution)

RateAi400Mbps与800Mbps均改善错峰退出后的带宽回收；选择400Mbps作为动态负载折中候选：同步和错峰的共同窗口聚合均≥95Gbps、Jain≥0.98，且错峰操作goodput≥90Gbps。800Mbps同步共同窗口均值94.84Gbps，未达到优先的95Gbps水平。最终补验400Mbps的原1MiB短流和128MiB长流，沿用既定正确性/公平性要求；若失败则不推广该候选。原40Mbps候选B作为较低PFC及同步goodput更高的可选结果一并报告。

## Random-stream confirmation (registered before execution)

ECN在Kmin与Kmax之间仍为概率标记。固定RngSeed=1，增加RngRun2/3，分别重复原长流对照、最终400Mbps候选的同步和错峰64MiB场景，共6例。连同run1形成每场景3次模拟，报告范围，不把分箱当独立重复或声称总体最优。若个别随机流不满足目标则逐项展示，不能隐藏。

## Longer staggered confirmation (registered before execution)

64MiB错峰场景仍有流间差异（run1窗口均值约19.87–27.31Gbps），延长到128MiB/流以观察更长共同竞争期。最终400Mbps候选保持相同0/2/4/6ms启动偏移，执行RngRun1/2/3三个独立随机流，沿用所有指标与目标，保留64MiB结果而不覆盖。此组用于区分启动收敛与长期份额，不声称所有时刻精确公平。

## Execution closeout

79例完成，1例中止、25例跳过；完成例中50例达到原始目标、29例未达到。确认结束后将推荐的三个实例参数应用于原短流demo并完成四例回归；预测条件保持运行前记录。详细分析见RESULTS.md。
