# 03-mixed-bidirectional

## Planning Mode

single-case；四个独立功能demo，不构成单变量性能比较。

## Goal

多优先级双向混合操作完成并正确释放QP。

## Topology And Workload

5个100 Gbps端点接一台交换机；0..3与4双向通信。每方向Write256 KiB、Send65539 B、Read65539 B、CAS8 B、FAA8 B，共40次操作；DSCP0/8/16映射priority0/1/2。

## Configuration

RoCE专用 `roce.conf` 与 `workload.txt` 为实际输入。使用预配置RC QP，复用现有驱动与静态IPv4路由，不使用UB traffic/TP配置。所有参数键均已核对现有RoCE配置解析器。

## Prediction (written before execution)

40次成功、40次执行；五种operation均出现8次；completed_bytes等于payload_bytes；所有owner_errors=0，共80个本地QP释放。

原因：独立QP隔离不同操作和优先级；Atomic延迟启动，展示多阶段负载。Read的负载方向与提交方向相反，混合统计不解读成单一链路线速。

反证：任何预期数值未满足都记录为不匹配，保留日志，不将实际值改写为预期。

## Evidence And Metrics

RESULT/PORT/ENDPOINT/SWITCH/FAULT为模拟器直接输出；summary.json中的吞吐和利用率为log-derived。
端口busy ratio=wire_time_ns/(last_tx_end_ns-first_tx_ns)；包含帧头、控制包、重传和每帧20B物理开销。payload goodput=成功操作payload_bytes总和×8/(最后完成-首次提交)，单位Gbps（字节×8/ns）。
StopTimeNs用于有限观察和重放资源排空，不作为吞吐分母。QP按用例预配置；ICRC/FCS、真实内存和verbs仍为现有抽象。短流的busy ratio单独不足以说明长期满带宽。

## Execution Record

命令：`python3.12 ./ns3 run --no-build 'scratch/roce-quick-example --case-path=scratch/20261029-roce-demos/03-mixed-bidirectional'`。
实际结果将在首次运行后写入根目录 RESULTS.md，原始日志与机器可读汇总在 results/。
