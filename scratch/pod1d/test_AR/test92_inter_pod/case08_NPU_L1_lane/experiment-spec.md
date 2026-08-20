# Experiment Spec: test92 inter-Pod

## Planning Mode

- `experiment-group`，`case8_intra_vs_inter`处理行。

## Goal

- 在case8单lane降速拓扑上测量Pod0与Pod1各72个NPU成对双向传输128 MiB时的任务和算子尾部。

## Topology

- 精确复用`scratch/pod1d/test_AR/test08_dp_reduce_scatter/case08_NPU_L1_lane`的CSV拓扑。
- 故障链路`1368:1 <-> 2736:0`为`112Gbps`，其余拓扑与case8保持一致。

## Topology Realization

- 参考CSV拓扑，保留显式物理端口和现有`routing_table.csv`。

## Workload

- Pod0的NPU `0..71`与Pod1的`72..143`一一配对并双向发送：`i -> i+72`及`i+72 -> i`。
- 共144条任务；每条`134217728 Byte`（128 MiB）、`URMA_WRITE`、priority 7、delay 10ns、phase 0、无依赖。

## Routing Intent

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`，保留case8参考路由表。

## Network Overrides

- 保留case8参数，包括CBFC `CbfcInitCreditCell=384`和`CbfcCtrlCrdRtrThldCell=160`。

## Transport Channel Mode

- `on-demand`。

## Observability

- 自定义Trace：保留task、packet、port、逐跳packet、flow-control/CBFC和congestion-control；关闭QueueTrace和lifecycle Trace；自动解析开启，原始`runlog/`保留。

## Startup Readiness

- `./ns3`、构建产物、runner、tools、parser和case8参考输入已验证。

## Execution Record

- Case path: `scratch/pod1d/test_AR/test92_inter_pod/case08_NPU_L1_lane`
- Command: `python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=scratch/pod1d/test_AR/test92_inter_pod/case08_NPU_L1_lane --mtp-threads=16'`
- Baseline: success，return code 0；2026-08-20 09:31:58+08:00至09:43:56+08:00，墙钟718.068 s；144/144任务完整。
- Dedicated Transaction ACK channel: success，return code 0；仿真665.926 s、Trace解析84.030 s、总墙钟762.467 s；144/144任务完整。

## Validation Notes

- “128MB”按仓库二进制负载惯例解析为128 MiB，即`134217728 Byte`。
- “对打”落实为一一配对的双向任务，不是全互发。

## Analysis Notes

- 基线：task 0 `0→72`为`411.668499 us`，task 1 `72→0`为`412.010199 us`。
- 独立ACK通道后：task 0为`217.204496 us`，下降`47.238%`；task 1为`419.177525 us`，单次运行上升`1.740%`。
- 新运行144条任务FCT：最小`217.204496 us`、平均`222.156432 us`、P95 `220.944945 us`、最大`419.177525 us`；次大值仅`221.081292 us`，task 1是唯一明显拖尾。
- Trace确认普通数据使用`TPN 0→0`，Transaction ACK使用独立的`TPN 1→1`。
- task 0数据在`209.925 us`前到齐，末个Transaction ACK在`209.928 us`发出并于`217.204 us`到达，因此已回到健康流区间。
- task 1数据自身直到`410.024 us`才发完、`418.834 us`才到齐；慢lane仍承载`1393`包，其他23条lane平均约`1364`包。慢lane平均时延`5.987 us`，正常lane约`0.944 us`，发送端出现`70`个大于`1 us`的停顿。
- 结论：独立ACK通道已生效并解决`0→72`的ACK被数据TP阻塞问题；`72→0`剩余拖尾来自数据方向的AR分流与慢lane排队，而不是Transaction ACK通道。
