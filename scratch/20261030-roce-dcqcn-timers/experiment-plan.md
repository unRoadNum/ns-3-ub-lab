# CNP 反馈频率与增速间隔联合扫描

2026-10-30，用户要求尝试缩短 CNP 间隔，检验缩短增速间隔是否比仅提高增幅合理。沿用已完成长流实验，用户已授权扫描；本计划在运行前写入。

## 问题与模型边界

CNP 是拥塞降速反馈的最小发送间隔，RateIncreaseTimerNs 是时间驱动的增速间隔；两者不是同一参数。当前 ReceiveCnp 会取消并重启 alpha 与增速 timer、清零恢复计数。假设：缩短 CNP 和增速间隔能更快响应拥塞和回收带宽，并允许 RateAi 回到 40 Mbps；若反馈过快但恢复 timer 较长，增速可能被延后，alpha 衰减也可能受抑制。

只调整实例参数，不修改控制算法。固定 5 端点单交换机、4×100G→100G、PMTU4096、原 ECN/PFC/队列、alpha gain=1/16 与更新间隔5µs、SERIAL、Write、预配QP、静态路由。64MiB/流，同一QP上16×4MiB同时提交。观察200ms排空期，指标不以排空时间为分母。

## 矩阵与对照

timer-screen：CnpIntervalNs={50000,25000,10000,5000} × RateIncreaseTimerNs={55000,25000,10000,5000,2000} × RateAi={40,400}Mbps，共40例，RngSeed=1/RngRun=1，使用同一负载。

对照 cnp50-timer55-ai400 是上轮推荐配置的重复，cnp50-timer55-ai40 是较小增幅对照。每次同一CNP/AI下比较增速间隔、同一timer/AI下比较CNP；整个矩阵属于交互研究，组合变化不归因单因素。5µs CNP与5µs alpha timer相等，实际事件顺序可能抑制alpha衰减；本轮先固定该因素并如实报告。出现该现象再预先登记alpha间隔补验，不能事后静默改变。

## 预测、选优与反证

较短反馈搭配更短恢复间隔可能提高吞吐、降低大幅振荡；过快恢复也可能依赖频繁PFC。要求所有64次操作/执行/字节正确、8本地QP释放、无交换机丢包、唯一接收字节准确。原性能目标：共同活跃窗口中段60%聚合≥90Gbps、均值Jain≥.98、100µs分箱Jain p10≥.95。优先窗口≥95Gbps、PFC<1000次及较小RateAi；不能只按峰值选优。

从同步筛选最多两个短CNP且短恢复timer的候选，优先AI40、低PFC、满足公平性的配置。候选在64MiB错峰0/2/4/6ms确认，要求操作goodput≥90Gbps。通过后再以128MiB错峰（16×8MiB）及RngRun2/3确认；全部后续例在运行前补登记。若候选不满足目标，保留负结果和上轮推荐，不宣称短间隔一定更好。

## 证据、图与执行

复用 ../20261030-roce-dcqcn-sweep/sweep.py 的输入登记、执行、报告解析和指标计算，不另造协议解码或测量公式。目的设备PhyRxEnd的唯一Write payload（早于RC接受），10µs稀疏箱补零，图用100µs箱。记录实际CNP次数、PFC次数、操作goodput、逐流吞吐及公平参考24.51Gbps。不同运行长度的计数另按每GiB归一化比较。对照、候选绘制时间序列；40例矩阵绘制吞吐/PFC响应图。

checkpoint_policy: continue_full_matrix。本机已建二进制，无需重构建，串行执行，每例120s；日志、CSV、summary.json在results/<case_id>/，run-ledger记录所有状态、负结果及失败。已有结果跳过，不覆盖。长流每例数秒，无需迁移远端。仅最终候选追加三个随机流；时间箱不作独立重复。

## 工件

matrix.yaml、command-manifest.yaml使用JSON兼容YAML1.2；cases/<id>/{roce.conf,workload.txt,experiment-spec.md}在执行前生成。sweep.py是旧脚本的薄包装，run只执行矩阵已登记阶段。全部预测、数值表和限制写入RESULTS.md，原始输出和PNG/SVG在忽略目录results/。原02-incast配置在确认完成前保持当前值。


## 64 MiB错峰确认（运行前登记）

40例同步完成后，选择cnp10-timer5-ai40与cnp5-timer2-ai40两个候选：窗口分别98.10/98.09Gbps、Jain约.9990/.9998，PFC48/16次；均使用40Mbps步长。新阶段stagger-confirm包括这两项及上轮50µs/55µs/400Mbps对照，每流64MiB、16WR、0/2/4/6ms错峰、RngRun1。所有网络和alpha配置固定。除原公平性目标外，要求错峰操作goodput≥90Gbps和PFC<1000；通过的候选按预设规则追加128MiB三随机流，失败不隐藏。


## 128 MiB错峰与随机流确认（运行前登记）

64MiB错峰的两个40Mbps候选均通过：10µs/5µs与5µs/2µs的操作goodput分别95.37/95.51Gbps，窗口98.11Gbps且Jain≥.998。继续long-confirm：每流128MiB，16×8MiB，同样错峰。候选两项及上轮对照，各RngRun1/2/3，共9例。检查吞吐、公平、实际CNP/PFC计数以及按GiB归一化开销，仍使用原门槛。优先较少PFC与较好公平性，数值接近时选较长的CNP/增速间隔以减少反馈频率；不只按峰值或最小间隔选优。后续同步随机/短流验证独立登记。


## 最终同步随机流与短流验证（运行前登记）

128MiB错峰确认已接近结束，两个候选均满足公平性与吞吐目标。为避免只验证动态负载，新增final-confirm：两个候选在64MiB同步负载上RngRun2/3，以及原1MiB/流单WR短负载RngRun1，共6例。同步run1沿用timer-screen。短流窗口太短，主要核对完成与操作goodput；不拿一个100µs箱证明长期公平。

最终按已登记的PFC/公平性/反馈开销取舍报告两项：5µsCNP/2µs恢复若所有验证通过，作为更低PFC和更快回收候选；10µs/5µs作为减少反馈次数、短时分配更均匀的可选。两者仍保留gain1/16与alpha5µs；AI均回到40Mbps。原短demo只在最终确认完成后应用选定值。


## 执行结论（预测之后记录）

58例完成，均通过操作/字节/释放与零丢包检查。5µs/2µs/40Mbps作为长流示例，10µs/5µs/40Mbps作为反馈开销较低的备选。原1MiB短负载的操作goodput分别88.51/93.68Gbps，低于上轮97.87Gbps；因此本轮选择限于长流，用tuned-incast提供可运行输入，原02-incast短demo维持已有参数。同步/错峰原始负结果全部可见，不将长流优化推广成短流改进。
