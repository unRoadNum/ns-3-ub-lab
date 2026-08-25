# Experiment Spec: test08_case08

## Planning Mode
- `experiment-group`; block `test08`; role `treatment`.

## Goal
- 用确认后的白皮书 GBN InitCredit=384 参数运行原始 `case08_NPU_L1_lane`，生成三项 FCT。

## Topology And Workload
- 复用 `scratch/pod1d_v2/test_AR/test08_dp_reduce_scatter/case08_NPU_L1_lane` 中现有 node/topology/routing/traffic；不修改流量和故障行为。

## Routing And Transport
- 保留该 case 的逐包最短路 + ADAPTIVE 路由和既有传输通道方式。
- CBFC 384/160/4/1；RTP 65536/4096/2048；timeout-driven GBN。

## Observability
- custom minimal：TaskTrace 只写任务起止事件用于 task_statistics；逐 WQE-segment、packet/port/queue/CBFC/congestion/lifecycle/record-packet trace 全关。

## Execution Record
- command 由根目录 command-manifest.yaml 固定；16 MTP threads；状态见 run-ledger.md。

## Validation Notes
- task_statistics 行数和 taskId 必须与 traffic.csv 一致，起止时间必须完整且有限。
