# 04-loss-recovery

## Planning Mode

single-case；四个独立功能demo，不构成单变量性能比较。

## Goal

一次真实数据丢包经RC恢复且不重复执行。

## Topology And Workload

5个100 Gbps端点接一台交换机；0→4两个512 KiB Write，1→2一个512 KiB Write，2→3一个131075 B Send；首个work的首个数据帧丢失一次。

## Configuration

RoCE专用 `roce.conf` 与 `workload.txt` 为实际输入。使用预配置RC QP，复用现有驱动与静态IPv4路由，不使用UB traffic/TP配置。所有参数键均已核对现有RoCE配置解析器。

## Prediction (written before execution)

4次成功、4次执行；FAULT hits=1；endpoint0 PORT0 frames >256（两个Write原始各128包）；另外3个背景操作均在丢包操作之前完成；owner_errors=0，8个本地QP释放。

原因：丢失帧已计入发送端PhyTxBegin，但未交给正常链路；gap NAK或重试触发重放。额外发送帧是重放证据，不要求固定FCT或等待一个完整RTO。

反证：任何预期数值未满足都记录为不匹配，保留日志，不将实际值改写为预期。

## Evidence And Metrics

RESULT/PORT/ENDPOINT/SWITCH/FAULT为模拟器直接输出；summary.json中的吞吐和利用率为log-derived。
端口busy ratio=wire_time_ns/(last_tx_end_ns-first_tx_ns)；包含帧头、控制包、重传和每帧20B物理开销。payload goodput=成功操作payload_bytes总和×8/(最后完成-首次提交)，单位Gbps（字节×8/ns）。
StopTimeNs用于有限观察和重放资源排空，不作为吞吐分母。QP按用例预配置；ICRC/FCS、真实内存和verbs仍为现有抽象。短流的busy ratio单独不足以说明长期满带宽。

## Execution Record

命令：`python3.12 ./ns3 run --no-build 'scratch/roce-quick-example --case-path=scratch/20261029-roce-demos/04-loss-recovery'`。
实际结果将在首次运行后写入根目录 RESULTS.md，原始日志与机器可读汇总在 results/。
