# RoCE Task 13：专用 demo 与 quick runner 收尾

完成日期：2026-10-30。分支：`feat/rocev2`。
实现提交：`46a95bbfb9294fe25ddfc4954389876f34a22688`。
抽取前提交：`4a757bf2a6c509222456bd7ce57577c8c23e5e18`。

## 实现范围

`scratch/roce-quick-example.cc` 提供固定 RoCE 的薄入口，调用从原正式入口抽取的 `RunRoceCaseRunner`。共享 runner 读取 `roce.conf` 和 `workload.txt`，复用既有配置解析、拓扑、驱动、报告和 QP 清理路径。`openusim-network-example` 继续在默认情况下调用 UB runner，并通过 `--NetworkProtocol=ROCE_V2` 分发到共享 RoCE runner。

`PORT` 报告追加 `rate_bps`、`first_tx_ns`、`last_tx_end_ns`。末时刻包括末帧完整序列化时间，空端口两个时间戳均为 `-1`。busy ratio 为 `wire_time_ns / (last_tx_end_ns - first_tx_ns)`，包括帧头、控制包、重传和发送间隙。payload goodput 为成功操作的 `completed_bytes` 总和 ×8 /（最后完成时刻 − 首次提交时刻），单位为 Gbps；仅在所有操作成功时报告。`StopTimeNs` 用于有限观察和资源排空。

四个 demo 位于 [scratch/20261029-roce-demos](../../scratch/20261029-roce-demos/README.md)，均为 5 端点、单交换机、预配置 RC QP。`run.py` 使用 Python 标准库顺序运行已构建的二进制，保存原始报告和 `summary.json`；全部预期匹配时退出 0，否则退出 1。每例默认 120 秒超时，超时输出及解析错误均写入失败结果，后续场景继续运行。运行及指标说明见 [RESULTS.md](../../scratch/20261029-roce-demos/RESULTS.md) 和 [模型指南](../../src/roce/doc/roce-model.rst)。

## 预测与实测

预测在首次运行前写入各例 `experiment-spec.md`。下表 busy ratio 均取 PORT9，即交换机发往端点 4 的 100 Gbps 发送口；混合场景的聚合 goodput 包含多个流量方向。

| Case | 预测 | 实测 | 结论 |
| --- | --- | --- | --- |
| `01-line-rate` | 4×25 Gbps 汇聚到 100 Gbps；16 次 Write 成功及执行；busy ratio ≥0.98，goodput 95–100 Gbps，无交换机丢包 | 16/16 成功，执行 16 次；busy ratio 0.9993，97.50 Gbps；交换机丢包 0，释放 32 个本地 QP | 匹配 |
| `02-incast` | 4×100 Gbps 竞争 100 Gbps；4 次 Write 成功及执行；ECN/CNP/低于线速更新/PFC 均出现；busy ratio ≥0.50，goodput ≤100 Gbps | 4/4 成功，执行 4 次；busy ratio 0.5497，53.86 Gbps；ECN 338、接收 CNP 16、低于线速更新 80、PFC 暂停 20；释放 8 个本地 QP | 最终配置匹配 |
| `03-mixed-bidirectional` | Write/Send/Read/CAS/FAA 各成功 8 次；执行 40 次，完成字节与请求一致；80 个本地 QP 释放，owner 错误 0 | 40/40 成功，执行 40 次，各操作 8 次；字节相等，80 个本地 QP 释放，owner 错误 0；busy ratio 0.3222，62.99 Gbps | 匹配 |
| `04-loss-recovery` | 4 次成功及执行；丢包注入命中一次；PORT0 frames >256；3 个背景操作先完成；8 个本地 QP 释放，owner 错误 0 | 4/4 成功，执行 4 次；hits=1，PORT0 frames=384；背景操作于 87336、44589、12581 ns 完成，丢包操作于 1065962 ns 完成；8 个本地 QP 释放，owner 错误 0；busy ratio 0.1203，12.80 Gbps | 匹配 |

Incast 首轮使用 PFC quanta 65535、CNP 间隔 10 µs，得到 busy ratio 0.2716、goodput 26.63 Gbps，未达到利用率预测；4 次操作与执行、反馈及暂停检查均通过。最终 demo 配置显式设置 quanta 4096、CNP 间隔 50 µs，达到上表结果。两项参数同时变化，因此只说明最终配置满足本场景预测；两次运行不构成单变量因果实验。协议算法、PFC 语义和协议默认值沿用现有实现。

## 最终验证

2026-10-30 09:16（UTC+08:00）在 `/Users/ytxing/workspace/ns-3-ub-gitcode/ns-3-ub` 的 macOS/arm64 工作区完成以下串行验收。使用现有 Python 3.12、Ninja 和 default 构建，无额外 Python 包依赖。

```sh
python3.12 ./ns3 build -j6 roce-quick-example
python3.12 scratch/20261029-roce-demos/run.py
./build/utils/ns3.44-test-runner-default --test-name=roce-network-example
ninja -C cmake-cache -j6
```

| 检查 | 结果 |
| --- | --- |
| quick 目标构建 | 退出 0 |
| 四个 demo 顺序运行 | 退出 0，4/4 `prediction_matched=true`，指标与前轮一致 |
| `roce-network-example` 系统套件 | PASS，退出 0；覆盖 SERIAL、MTP、MPI、HYBRID，套件耗时 9.577 s |
| 全量构建 | 退出 0 |
| 新旧入口混合用例输出 | 两入口均退出 0，stdout/stderr 逐字节一致 |
| CLI/入口检查 | 9/9 退出码符合预期：帮助、缺失 case、quick 拒绝 UB、旧入口默认 UB 帮助及非法协议、四例经 `./ns3 run --no-build` 启动 |
| 截断报告超时 | 临时程序 flush 半条 RESULT 及 stderr 后等待；四例均保存失败汇总和 `parse_error`，部分 stdout/stderr 留存，整轮按预期退出 1 |
| 最终独立只读复审 | Spec 0、Standards 0 项剩余 finding |
| 差异空白检查 | `git diff --cached --check` 通过 |

独立复审以抽取前提交为基线，审查稳定差异，覆盖机械抽取、旧入口分支、PORT 时间语义、指标计算、配置与预测、runner 退出码和超时，以及仓库命名、复用和文档规范。最终复审期间未修改被审查文件。

本地证据目录为 `.scratch/roce-rc/validation/demo-20261029/`，按仓库任务跟踪约定存于开发工作区：

- `closeout-validation-runs.json`、`closeout-quick-build.log`、`closeout-demos.log`、`closeout-network.log`、`closeout-full-build.log`：本轮四条命令、退出状态及输出。
- `closeout-entry-runs.json`、`closeout-<入口检查名>.log`：9 项入口检查。
- `closeout-old-mixed.log`、`closeout-quick-mixed.log`：最终入口等价对照。抽取阶段及前轮等价证据存于 `extract-*-mixed.log` 和 `final-*-mixed.log`。
- `initial-demo-results/`、`incast-feedback-50us/`：incast 首轮未匹配及最终配置的定向运行结果。
- `timeout-control/`、`closeout-timeout-truncated/`、`closeout-timeout-validation.json`：空输出及截断输出的超时失败路径。
- `final-readonly-review.md`：最终两路独立只读复审结论。

四例最终原始报告及机器可读指标位于 `scratch/20261029-roce-demos/results/`；提交中的 RESULTS.md 保存了指标和证据路径。

## 剩余限制

四个 demo 验证单交换机的小规模功能和模型内传输表现，demo 自身运行 SERIAL；四模式验收使用既有正式混合用例。当前结果不覆盖 leaf-spine、大规模稳态、每流公平性、外部 RNIC 互操作或真实硬件性能。满带宽结论限于 `01-line-rate` 的配置和指定指标。

ICRC/FCS、MR/RQ/CQ、verbs 和真实内存值沿用模型的抽象范围；CAS/FAA 成功完成不证明真实内存值。DCQCN 论文复现由暂缓的任务 11 承接。runner 默认二进制路径对应本仓库的 default 构建，其他构建可通过 `--binary` 指定。本轮完成任务 13 的约定验收，全仓库单元测试未重跑。
