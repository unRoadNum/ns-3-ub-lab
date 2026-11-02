# 02-incast

## Planning Mode

single-case；四个独立功能demo，不构成单变量性能比较。此 case 使用长流 ECN/PFC 水线扫描选出的稳定组合。

## Goal

4→1过订阅汇聚触发反馈且有限时间内完成。

## Topology And Workload

4×100 Gbps -> switch -> endpoint4 100 Gbps；4个1 MiB Write，同时提交。开启ECN/DCQCN/PFC。

## Configuration

RoCE专用 `roce.conf` 与 `workload.txt` 为实际输入。使用预配置RC QP，复用现有驱动与静态IPv4路由，不使用UB traffic/TP配置。DCQCN 使用 CNP 10 us、增速 timer 5 us、RateAi 40 Mbps；ECN Kmin/Kmax 为32/64 KiB；PFC XOFF/XON 为256/128 KiB。128 MiB错峰长流三次均只有5次非零PFC更新、1段pause，稳定吞吐98.104–98.107 Gbps，稳定Jain为0.999147–0.999801，零丢包；原1 MiB短流三次均为97.87 Gbps。所有参数键均已核对现有RoCE配置解析器。

## Prediction (written before execution)

4次成功、4次执行，ecn_marks>0、cnp_rx>0、rate_cuts>0、pfc_pauses>0；目标出口busy ratio >=0.50；payload goodput <=100 Gbps。

原因：输入峰值400 Gbps，出口最多100 Gbps；反馈和暂停限制输入，速率恢复及尾部排空可能使平均吞吐低于线速。此场景不预设每流公平或论文参数一致。

反证：任何预期数值未满足都记录为不匹配，保留日志，不将实际值改写为预期。

## Evidence And Metrics

RESULT/PORT/ENDPOINT/SWITCH/FAULT为模拟器直接输出；summary.json中的吞吐和利用率为log-derived。
端口busy ratio=wire_time_ns/(last_tx_end_ns-first_tx_ns)；包含帧头、控制包、重传和每帧20B物理开销。payload goodput=成功操作payload_bytes总和×8/(最后完成-首次提交)，单位Gbps（字节×8/ns）。
StopTimeNs用于有限观察和重放资源排空，不作为吞吐分母。QP按用例预配置；ICRC/FCS、真实内存和verbs仍为现有抽象。短流的busy ratio单独不足以说明长期满带宽。

## Execution Record

命令：`python3.12 ./ns3 run --no-build 'scratch/roce-quick-example --case-path=scratch/20261029-roce-demos/02-incast'`。
2026-11-02 当前配置为 `CnpIntervalNs 10000`、`RateIncreaseTimerNs 5000`、`AlphaGain 0.0625`、`AlphaUpdateIntervalNs 5000`、`RateAi 40Mbps`、ECN `KminBytes/KmaxBytes 32768/65536` 和 PFC `PfcXoffBytes/PfcXonBytes 262144/131072`。本轮短流复验指标见根目录 RESULTS.md，原始日志与机器可读汇总在 results/。水线和恢复联合扫描、流长负结果及实时fair-share图见 `scratch/20261102-roce-pfc-waterlines/RESULTS.md`；8 MiB同步、16个Write档未达吞吐目标，不将长流结论外推到所有流长。
