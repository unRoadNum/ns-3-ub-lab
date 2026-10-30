# 01-line-rate

## Planning Mode

single-case；四个独立功能demo，不构成单变量性能比较。

## Goal

16 QP 的无拥塞汇聚接近目标出口线速。

## Topology And Workload

4×25 Gbps -> switch -> endpoint4 100 Gbps；静态 IPv4 单路径。16个 Write，每个256 KiB，同时提交。

## Configuration

RoCE专用 `roce.conf` 与 `workload.txt` 为实际输入。使用预配置RC QP，复用现有驱动与静态IPv4路由，不使用UB traffic/TP配置。所有参数键均已核对现有RoCE配置解析器。

## Prediction (written before execution)

目标出口PORT9 busy ratio >= 0.98；聚合payload goodput >= 95 Gbps且<=100 Gbps；16次成功和16次执行，无交换机丢包。

原因：满PMTU长期连续发送；4路输入总带宽与出口相等。协议开销使payload goodput低于100 Gbps。

反证：任何预期数值未满足都记录为不匹配，保留日志，不将实际值改写为预期。

## Evidence And Metrics

RESULT/PORT/ENDPOINT/SWITCH/FAULT为模拟器直接输出；summary.json中的吞吐和利用率为log-derived。
端口busy ratio=wire_time_ns/(last_tx_end_ns-first_tx_ns)；包含帧头、控制包、重传和每帧20B物理开销。payload goodput=成功操作payload_bytes总和×8/(最后完成-首次提交)，单位Gbps（字节×8/ns）。
StopTimeNs用于有限观察和重放资源排空，不作为吞吐分母。QP按用例预配置；ICRC/FCS、真实内存和verbs仍为现有抽象。短流的busy ratio单独不足以说明长期满带宽。

## Execution Record

命令：`python3.12 ./ns3 run --no-build 'scratch/roce-quick-example --case-path=scratch/20261029-roce-demos/01-line-rate'`。
实际结果将在首次运行后写入根目录 RESULTS.md，原始日志与机器可读汇总在 results/。
