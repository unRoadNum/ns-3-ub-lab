# RoCE Task 13：专用 demo 与 quick runner 收尾

完成日期：2026-10-30。分支：`feat/rocev2`。
实现提交：`46a95bbfb9294fe25ddfc4954389876f34a22688`。
抽取前提交：`4a757bf2a6c509222456bd7ce57577c8c23e5e18`。

以下原验收记录截至2026-10-30。2026-11-02的水线与恢复参数补充见本文末节；当前demo实测以[scratch结果](../../scratch/20261029-roce-demos/RESULTS.md)为准。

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

## 2026-11-02：ECN/PFC 与恢复参数补充收尾

状态：已完成。实现提交：`c135ddfa8bfd73cfe85f94add8d128e0dce272df`。分支`feat/rocev2`，本机macOS/arm64。

`02-incast`当前实例配置为ECN `Kmin/Kmax=32/64 KiB`、固定PFC `XOFF/XON=256/128 KiB`、CNP间隔10 µs、增速timer 5 µs、RateAi40 Mbps，alpha增益1/16、更新5 µs、PFC quanta4096和refresh10 µs。ECN与PFC水线分别为此前8/16、64/32 KiB的4倍。其余三个demo的输入沿用原值。

共享runner通过既有PfcState和IngressQueueOccupancyBytes trace报告独立暂停区间、按优先级累计暂停时间及单入口队列峰值；TIMELINE记录首次ECN/CNP/低于线速更新/PFC生效时刻。观测回调只更新统计，协议算法、PFC状态机、UB实现和默认值沿用原实现。非零PFC更新含refresh，暂停时间不等于应用阻塞时间。MPI的首次端点事件仅覆盖报告rank的本地端点；参数扫描均使用SERIAL。

### 当前实测

| 场景 | goodput或稳定payload Gbps | 稳定Jain | PFC非零更新 | 独立pause区间 | 完整性 |
| --- | ---: | ---: | ---: | ---: | --- |
| 原1 MiB短demo，各QP一条Write，三个RngRun | 操作97.8686 | 不据短窗口声称稳态 | 20/21/20 | 各4段 | 4/4成功及执行；零丢包 |
| 128 MiB/流、16个流水Write、2 ms错峰，三个RngRun | 稳定98.104–98.107；操作94.663–95.310 | 0.999147–0.999801 | 各5次 | 各1段 | 64/64成功及执行；字节相等；8个QP释放；零丢包 |
| 32/64/128 MiB同步，各16个Write、各三个RngRun | 稳定97.991–98.107 | 0.998275–0.999890 | 20–21 | 各4段 | 全部无损成功 |
| 8 MiB同步，16个Write、三个RngRun | 稳定83.740–83.777 | 0.999982–0.999999 | 20–21 | 各4段 | 无损成功；未达到吞吐目标 |

选中长流的100 µs分箱Jain p10为0.991538–0.992683；累计源端口/优先级暂停43.010–43.229 µs，入口单队列峰值266112 B（259.875 KiB）。每入口队列默认1 MiB reserve，shared/headroom为0；最终XOFF距上限有768 KiB尚未使用的reserve。该余量不是额外headroom。

非零PFC更新均值相对原8/16 KiB ECN、64/32 KiB PFC组合的5080.7次减少99.90%。同最终水线、AI400 Mbps/timer2 µs对照约5916.3次；最终为5次。稳定聚合吞吐基本相同，完整操作窗口goodput存在启动和尾部代价。

实验包共135次登记运行：132次完整无损成功，3次旧PFC-off诊断失败；116次达到原吞吐/公平性目标，16次成功但性能不匹配。另完成6次单次短流交叉检查和最终短demo的3个RngRun。全部输入、状态、负结果及数值见[水线报告](../../scratch/20261102-roce-pfc-waterlines/RESULTS.md)、[逐例数据](../../scratch/20261102-roce-pfc-waterlines/all-runs.csv)和[选择记录](../../scratch/20261102-roce-pfc-waterlines/selection.json)。[实时图](../../scratch/20261102-roce-pfc-waterlines/selected-flow-throughput.png)展示四流、25 Gbps线路公平份额、聚合吞吐和分箱Jain；[流长图](../../scratch/20261102-roce-pfc-waterlines/length-response.png)展示三个重复的均值和观察范围。

### 验证和复审

以下构建和套件串行执行，均退出0；全量构建也以单次`-j6`运行。

```sh
python3.12 ./ns3 build -j6 roce-quick-example
python3.12 scratch/20261029-roce-demos/run.py
./build/utils/ns3.44-test-runner-default --test-name=roce-pfc
./build/utils/ns3.44-test-runner-default --test-name=roce-dcqcn
./build/utils/ns3.44-test-runner-default --test-name=roce-switch-fabric
./build/utils/ns3.44-test-runner-default --test-name=roce-network-example
ninja -C cmake-cache -j6
python3.12 -m unittest discover -s scratch/20261102-roce-pfc-waterlines -p test_recovery.py
```

四demo全部预测匹配，goodput分别为97.50、97.87、62.99、12.80 Gbps；四模式系统套件通过，格式化后最后一次耗时9.242s。新旧入口正式mixed输出逐字节一致，5项CLI检查符合预期。三个仅增加observer的对照在原有吞吐、公平性、字节、ECN/CNP/PFC和丢包指标上精确相等。

五项恢复/失败测试覆盖逐例结果恢复、残留目录存档重试、截断汇总恢复、worker异常继续，以及短流超时/启动异常输出留存。真实6个短流重放数值一致。汇总通过临时文件替换写入，未完成旧输出存入results/attempts。

独立Spec/数值与Standards/代码只读复审均为0项剩余finding；数值审查独立重算选中三个重复与8/128 MiB代表CSV。PNG文字、图例、参考线和数据范围已检查；SVG导出规范行尾空白。clang-format、Python语法和暂存diff空白检查通过。

原始证据位于本地`scratch/20261102-roce-pfc-waterlines/results/`：`validation.json`、`format-validation.json`、`data-validation.json`、`cli-validation.json`、`recovery-tests.log`、`final-readonly-review.md`和逐例日志/CSV/JSON。实验输入及派生表/图随实现提交，原始results按仓库约定忽略。

### 本次补充的限制

验证覆盖四条Write流、单交换机、当前低延迟和固定PFC；未覆盖更大incast、其他RTT、动态PFC、多优先级或真实RNIC。8 MiB同步档未达吞吐目标；稳定窗口与完整操作goodput分开报告。100 µs箱不能证明微秒级平滑，未保存连续队列或完整alpha轨迹。PSN去重限单周期，本次最大128 MiB/流。全仓库单元测试和DCQCN论文复现未执行。

## 2026-11-02：固定2 µs增速间隔的RateAi补充

实现提交：`c0c89361ac39e5ad8c0e7cfb0ce343b05ed0a7d0`。

在原逐流图左侧的ECN32/64 KiB、PFC256/128 KiB、CNP10 µs、增速2 µs条件下，仅改变RateAi。10/20/40/100/200/400 Mbps各运行RngSeed1/RngRun1/2/3；四流128 MiB、16个流水Write、2 ms错峰。18次均64操作/执行成功、每流134217728唯一字节、8个本地QP释放、交换机零丢包。三次AI400重新观测，旧指标与对应历史对照精确相同。

| RateAi Mbps | 稳定payload Gbps均值 | 稳定Jain均值 | PFC更新均值 | 四源累计暂停ms均值 |
| ---: | ---: | ---: | ---: | ---: |
| 400 | 98.109 | 1.000000 | 5916.3 | 48.347 |
| 200 | 98.108 | 0.999705 | 485.0 | 3.936 |
| 100 | 98.107 | 0.999732 | 344.3 | 2.782 |
| 40 | 98.107 | 0.999801 | 282.0 | 2.280 |
| 20 | 98.108 | 0.999782 | 261.7 | 2.105 |
| 10 | 98.107 | 0.999495 | 244.3 | 1.956 |

AI400→10使PFC更新减少95.87%、累计暂停减少95.95%；完整操作goodput为96.703 Gbps，对照97.974 Gbps。AI10仍有65–66段pause；六档入口单队列峰值均为270270 B。降低AI减少暂停，对本次最高入口峰值无改善。

原1 MiB同步四Write补跑AI10/40/400各3次，九次均完整无损、97.8686 Gbps、80次PFC更新/16段pause，累计暂停约712 µs。按性能合格且尽量少PFC的目标，当前最终demo继续采用同水线/CNP的**5 µs、AI40 Mbps**：长流5次更新/1段pause、累计43.010–43.229 µs；原短流20/21/20次更新/4段pause。这是跨timer的补充选择依据，单因素效应只由本轮2 µs矩阵计算。

主矩阵现153次：150完整无损、134性能匹配、16性能不匹配、3次旧PFC-off诊断失败；九次新短流单独登记。输入、原始口径、全部重复、每流吞吐及Jain/p10、范围和负结果见[单因素报告](../../scratch/20261102-roce-pfc-waterlines/ai-only-analysis.md)。[六档实时曲线](../../scratch/20261102-roce-pfc-waterlines/ai-only-flow-throughput.png)展示25 Gbps线路fair share，[响应图](../../scratch/20261102-roce-pfc-waterlines/ai-only-response.png)展示均值和三个重复的观察范围。

本轮quick和全量构建串行退出0（no work），8项恢复/异常测试、Python语法、prepare幂等及完成后零重跑、暂存diff空白检查通过。18份flow.csv独立复算相等，长短流同组配置仅RateAi不同；9个AI短流及原6个短流筛选真实重放的指标一致。两PNG已检查中文、单位、图例、窗口和数据范围，SVG同步导出。Spec/数值和Standards最终独立只读复审均为0项剩余finding。

分析CSV记录每指标有效n、失败和缺少的RngRun；完整三次图在重复或指标不全时明确报错。短流observer截断/缺失字段留存解析错误和日志、继续后续case，整轮返回非零。本地证据为`scratch/20261102-roce-pfc-waterlines/results/ai-only-validation.json`、`ai-only-readonly-review.md`、`ai-default-regression/validation.json`及逐例输出。

本轮只改实验脚本、输入和结果文档，协议源码、默认值和现有demo输入沿用前一实现，先前四demo及系统套件证据继续适用。仍限于四流单交换机与当前RTT；每档3次，100 µs箱看不到微秒级振荡，pause累计时间不等于应用阻塞时间。未记录每次内部恢复阶段，不能断言HyperAI从未触发，也未验证低于10 Mbps或更大incast的最优点。
