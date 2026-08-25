# pod1d_v2 白皮书 GBN InitCredit=384 全量重跑

## Planning Mode
- `experiment-group`

## Claim
- 在保持各正式 case 的拓扑、路由、流量与故障定义不变时，使用已确认的 CBFC/RTP/GBN 参数重新生成 64 个 case 的三项 FCT，并按原工作簿版式比较标准 case 与故障 case。

## Simulator Boundary
- 结论仅代表当前分支 `codex/rtp-transaction-ack-channel`、提交 `2de44b3` 上的 OpenUSim/ns-3 仿真结果，不等同于真实硬件测量。
- 这些历史 CSV case 使用 runner 支持的 `sourceNode/destNode` 流量列名；当前 tools 的新式 case checker 要求 `sourceNodeId/destNodeId`，因此其 schema 检查不适用于本批次，输入有效性由真实冒烟运行和逐任务结果校验确认。

## Control And Treatments
- 每个 test 的 case01 为 control；该 test 其余正式 case 为 treatment。
- fixed_controls：case 自带 topology.csv、routing_table.csv、traffic.csv、node.csv、故障定义、逐包最短路自适应路由，以及同一套最小 trace 和 16 MTP 线程。
- changed_variable：同一 test 内仅 case 目录原有故障定义不同；参数迁移属于整组 interaction-study，不用于宣称单参数因果。

## Confirmed Network Profile
- CBFC：20 B/flit，8 flits/cell，InitCredit=384，data credit grain=4，control credit grain=1，credit return threshold=160。
- RTP：TpOooThreshold=2048，DefaultMaxInflightPacketSize=65536，DefaultMaxWqeSegNum=4096。
- 重传：EnableRetrans=true，GBN，关闭 fast retransmit，DYNAMIC RTO，BaseRTO=25.6 us，指数因子=1，最多 7 次。
- 拥塞控制关闭；保留当前代码中的独立优先 ACK 通道。
- 仅本批次关闭 `UB_TASK_SEGMENT_TRACE_ENABLE`：保留统计所需的任务起止事件，不写解析器忽略的逐 WQE-segment 行。

## Prediction And Falsification
- prediction：故障 case 的 mean FCT、max FCT 或算子完成时间通常不低于同 test 的标准 case；未经过故障路径的流量允许接近标准结果。
- reason：链路/端口/芯片/设备故障降低或重分配可用路径能力，可能引入排队、反压和重传。
- falsification_signal：统计缺失、不完整、输入不一致，或同一故障在重复验证中稳定显著优于标准且无法由流量路径解释。
- evidence_plan：每个 case 仅以 `output/task_statistics.csv` 为 trace-derived 统计源；三项指标定义见 Artifact Contract。

## Checkpoint Policy
- `checkpoint_policy: continue_full_matrix`
- 先并行运行 `test01_case01` 与 `test08_case08` 作为冒烟检查；成功后继续完整矩阵，不设置人工暂停门。
- 安全停止：相同错误连续出现、统计不完整、输出目录冲突、磁盘不足或进程异常。

## Artifact Contract
- 输入：每个正式 case 的 network_attribute.txt、node.csv、topology.csv、routing_table.csv、traffic.csv。
- 运行输出：只保留 `output/task_statistics.csv`；校验成功后立即删除 runlog、throughput.csv 和 output 中的其他派生文件。
- mean FCT：所有任务 `(taskCompletesTime-taskStartTime)` 的算术平均，单位 us。
- max FCT：上述任务 FCT 最大值，单位 us。
- 算子完成：`max(taskCompletesTime)-min(taskStartTime)`，单位 us。
- 最终输出：`scratch/pod1d_v2/A6_亚健康仿真_白皮书GBN_Init384_v2.xlsx`，不覆盖模板。

## Execution Policy
- 两个 case 并行，每个 case 使用 `--mtp-threads=16`；编译与仿真不并发。
- 完整统计校验后再清理，随后才补入下一 case；失败 case 保留现场直到诊断完成。
- 进度工作簿从原模板清空旧数值生成；每个 case 校验成功后立即原子刷新，未完成位置保持空白。

## Analysis Notes
- 待全部 case 完成后写入。
