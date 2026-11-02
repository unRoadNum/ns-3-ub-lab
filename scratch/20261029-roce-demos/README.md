# RoCE 专用演示用例

RoCE demo 与实验目录总索引见 [scratch/roce-demos](../roce-demos/README.md)。
当前ECN/PFC水线、恢复参数、8/32/64/128 MiB流长确认和实时公平份额图见[水线联合扫描](../20261102-roce-pfc-waterlines/RESULTS.md)。此前的间隔调优见[联合扫描结果](../20261030-roce-dcqcn-timers/RESULTS.md)。本目录 `02-incast` 为1 MiB短负载。

更多流长和参数组合见 [256KiB–128MiB、稳定窗口Jain与逐流吞吐](../20261030-roce-dcqcn-lengths/RESULTS.md)，包含439次仿真与三随机运行范围。

四个用例均为 **5 个端点、一台交换机、预配置 RC QP**，使用 `RoceNetDevice`、`RoceSwitch` 和实际序列化链路。专用入口 `roce-quick-example` 直接读取 `roce.conf`、`workload.txt`，命令形式与 `ub-quick-example` 相同。

## 构建和运行

已有 RoCE 构建环境时：

```sh
python3.12 ./ns3 build -j 6 roce-quick-example
python3.12 ./ns3 run --no-build \
  'scratch/roce-quick-example --case-path=scratch/20261029-roce-demos/01-line-rate'
```

首次配置可使用：

```sh
python3.12 ./ns3 configure --enable-modules=roce --enable-examples \
  --disable-mpi --disable-mtp --disable-werror -d default -G Ninja
python3.12 ./ns3 build -j 6 roce-quick-example
```

将 `--case-path` 换为下表中的目录即可运行另外三个场景；每个目录都可独立复制和修改。入口固定运行 RoCE，无需 `--NetworkProtocol`。原 `ub-quick-example` 和 `openusim-network-example` 继续使用各自的入口与配置。

| 目录 | 场景 | 运行前的预期 |
| --- | --- | --- |
| `01-line-rate` | 四路 25 Gbps 汇聚到一个 100 Gbps 端点；16 个 QP，各发 256 KiB Write | 16 次成功和执行；目标出口利用率 ≥98%，聚合有效负载吞吐 ≥95 Gbps；无交换机丢包 |
| `02-incast` | 四路 100 Gbps 竞争一个 100 Gbps 出口；各发 1 MiB Write；开启 ECN/DCQCN/PFC | 4 次成功和执行；标记、CNP、低于线速的速率更新及 PFC 暂停均出现；目标出口利用率 ≥50%；聚合有效负载吞吐不超过 100 Gbps |
| `03-mixed-bidirectional` | 0..3 与端点 4 双向通信；三种优先级，Write/Send/Read/CAS/FAA 共 40 次操作 | 每类操作各成功 8 次，总执行数 40；完成字节与请求一致；80 个本地 QP 全部释放，owner_errors=0 |
| `04-loss-recovery` | 两个 QP 的 512 KiB Write 并发，另有独立 Write/Send；首个 QP 的首个数据帧丢失一次 | 4 次成功、4 次执行、注入命中 1 次；端点 0 发送帧数超过原始 256 帧，证明发生重放；3 个背景操作均先于丢包操作完成；8 个本地 QP 释放 |

这些是四个独立功能场景。第二个场景的输入峰值为 400 Gbps，出口最多 100 Gbps；PFC 暂停和 DCQCN 调速会产生空闲，因此它的目标是展示拥塞控制与完成，预期不同于第一个满带宽场景。

`02-incast` 使用ECN32/64 KiB、PFC256/128 KiB、CNP10 µs、增速5 µs、RateAi40 Mbps；1 MiB短流三个RngRun均为97.87 Gbps，PFC非零更新20/21/20次。配套[长流版本](../20261102-roce-pfc-waterlines/selected-incast/experiment-spec.md)的128 MiB错峰确认三次稳定吞吐98.104–98.107 Gbps、稳定Jain≥0.999147，每次5次PFC更新、1段pause。完整流长结果和限制见扫描报告。

第三个场景的每个通信方向提交 Write 256 KiB、Send 65539 B、Read 65539 B，随后在 200 µs 和 400 µs 分别提交 CAS/FAA。Read 的负载方向与提交方向相反。第四个场景中，其他 QP 可在丢包 QP 恢复之前完成；不把一次丢包预期为固定增加一个重试超时。

## 一次运行全部场景并检查预期

```sh
python3.12 scratch/20261029-roce-demos/run.py
```

该脚本仅使用 Python 标准库，按顺序运行已构建的 `build/scratch/ns3.44-roce-quick-example-default`，不执行编译。每个场景的控制台输出保存为 `results/<场景>.log`，汇总及每项预期检查保存为 `results/summary.json`。所有预期匹配时退出 0，否则退出 1，并保留不匹配结果。重复运行会更新同一路径；可用 `--output-dir` 保存另一轮结果。

每个场景的墙钟时间上限默认为 120 秒，可用 `--timeout-seconds` 调整。超时记录为失败，并保存已经捕获的标准输出和错误输出。
报告字段缺失或数值无法解析时，该例记录为失败，汇总中写入 `parse_error`，脚本继续运行后续场景；原始输出仍存于日志。

```sh
python3.12 scratch/20261029-roce-demos/run.py --case=02-incast
python3.12 scratch/20261029-roce-demos/run.py --output-dir=/tmp/roce-demo-results
python3.12 scratch/20261029-roce-demos/run.py --binary=/path/to/roce-quick-example
```

各目录的 `experiment-spec.md` 记录预测和证据定义；已验证的实测值见 [RESULTS.md](RESULTS.md)。

## 如何判断是否达到线速

模拟器直接输出 `RESULT`、`PORT`、`ENDPOINT`、`SWITCH` 和可选的 `FAULT`。脚本只解析这些报告，不另写报文解码器。

- **端口利用率** = `wire_time_ns / (last_tx_end_ns - first_tx_ns)`。分母是该发送端口从首帧开始到末帧序列化结束的时间，包含中间空闲；分子包含实际发送帧的序列化时间。它包含包头、控制包、重传、FCS 和每帧 20 B 的物理开销。
- **聚合有效负载吞吐（Gbps）** = 成功操作的 `completed_bytes` 总和 ×8 /（最后一次完成时刻 − 首次提交时刻），时间单位为 ns。只有所有操作成功时才给出这个数值。它是操作完成窗口的吞吐。
- `PORT index=2*i` 是端点 i 的发送口，`index=2*i+1` 是交换机发往端点 i 的口。前两个汇聚场景的 100 Gbps 目标出口为 **PORT9**。其余端口不与 PORT9 求和后宣称链路吞吐。
- `StopTimeNs=10000000` 用于有限观察及 QP 重放记录排空，不参与吞吐分母。第一个场景约在 0.35 ms 内完成负载；用整个 10 ms 作分母会低估活跃传输时段的吞吐。

满 PMTU 的 Write Middle 每 4096 B payload 约需 4178 B wire，协议效率约为 `4096/4178=98.04%`；首尾、ACK 和启动/排空还会占用时间。因此 100 Gbps 链路上的 payload 吞吐预期接近 98 Gbps，不能要求 payload 本身达到 100 Gbps。纳秒时间量化会给 wire 速率计算带来很小的舍入差异。

## 配置与范围

`roce.conf` 设置链路、PMTU、反馈和故障；`workload.txt` 的九列为：

```text
source peer qpn peerQpn wr operation bytes dscp start_ns
```

`SourceCount 4` 创建端点 0..4。`UplinkDataRate` 配置端点 0..3 的链路，`DataRate` 配置端点 4 的链路。端点间使用现有驱动的静态 IPv4 路由。同一端点内的 QPN 需要唯一对应 peer、peerQpn 和 DSCP；同一 QP 的 WR ID 不能重复。进一步说明见 [RoCE 模型指南](../../src/roce/doc/roce-model.rst)。

用例验证抽象执行、RC 可靠完成及网络反馈。CAS/FAA 不证明真实内存值，ICRC/FCS 使用模型占位抽象；DCQCN 的结果不代表论文复现或真实 RNIC 性能。这里的满带宽结论限于第一个用例的配置和指定指标。
