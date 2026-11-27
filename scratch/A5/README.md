# A5 网络仿真

本项目用 OpenUSim（ns-3-UB）模拟规格 14–36 的 NPU 通信，查看网络耗时和端口带宽利用率。算子的网络收发用 `traffic.csv` 表示，计算阶段取零耗时。下文命令在 Linux 或 WSL 的 Bash 中执行。

## 1. 项目目录

```text
scratch/A5/
├── 32npu/                  32 NPU 拓扑、路由和网络配置
├── 512npu/                 512 NPU 拓扑、路由和网络配置
├── generate_topology.py    生成节点、链路和路由
├── generate_cases.py       从需求表生成各规格的 case
├── run_case.py             运行 case，支持路径中的空格
└── test/
    ├── Specification  14/
    │   ├── case01/
    │   └── ...
    └── Specification  36/
```

`Specification` 和编号之间有**两个空格**。命令行引用 case 目录时把整个路径放在引号里。

| 文件 | 用途 |
| --- | --- |
| `node.csv` | 仿真节点编号、类型、端口数及节点时延 |
| `topology.csv` | 两端的节点与端口、线速和传播时延，每行是一条物理链路 |
| `routing_table.csv` | 按目的 NPU 和目的端口给出等价最短路径的出端口 |
| `network_attribute.txt` | 传输、流控、选路和 trace 参数 |
| `traffic.csv` | 任务的源、目的、字节数、阶段和依赖 |
| `case.json` | 源表单元格、数据档位、通信域成员、算法、实际发送量和状态 |

## 2. 拓扑

每个计算节点有 16 个 NPU，分成两个 8P Full Mesh。每个 NPU 组内接 7 条直连，再连本 Pod 的全部 8 个 L1，共 15 个端口。仿真节点类型用 `DEVICE` 表示 NPU，用 `SWITCH` 表示互联芯片。一个 8P Mesh 由 28 条双向物理链路组成。

| 规模 | 计算节点 | 8P Mesh | L1 | L2 | Mesh 直连 | NPU–L1 | L1–L2 | 链路合计 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 32 NPU | 2 | 4 | 8 | 0 | 112 | 256 | 0 | 368 |
| 512 NPU | 32 | 64 | 32 | 128 | 1,792 | 4,096 | 4,096 | 9,984 |

- **32 NPU** 共用一组 L1。NPU ID 为 0–31，L1 ID 为 32–39。每个 L1 有 32 个端口。参见 [32 NPU 节点定义](32npu/node.csv)。
- **512 NPU** 划分成 4 个 Pod，每 Pod 128 个 NPU 和 8 个 L1。NPU ID 为 0–511，L1 ID 为 512–543，L2 ID 为 544–671。每个 L2 连全部 32 个 L1。每个 L1 有 128 个下行和 128 个上行端口，单向容量各为 57.344 Tbps，上下行容量比为 1:1。参见 [512 NPU 节点定义](512npu/node.csv)。
- **最短路径** 在同 Mesh 走直连，同 Pod 跨 Mesh 经过一个 L1，跨 Pod 经过源 L1、L2、目的 L1。跨 Pod 路由在源 L1 保留全部 128 个 L2 候选，逐包用 RR 选择下一跳。

| 时延和带宽 | 当前值 | 设置位置 |
| --- | --- | --- |
| 每条链路的单向线速 | 448 Gbps，双向合计 112 GB/s | `topology.csv` 的 `bandwidth` |
| 8P Mesh 直连 | 10 ns，暂定值 | `topology.csv` 的 `delay` |
| NPU–L1 | 500 ns，参考旧 A5 的 NIC–TOR | `topology.csv` 的 `delay` |
| L1–L2 | 5,000 ns，参考旧 A5 的 TOR–Spine | `topology.csv` 的 `delay` |
| 节点入端口转发处理 | 500 ns | `node.csv` 的 `forwardDelay` |
| 节点仲裁 | 0 ns | `node.csv` 的 `allocationDelay` |

加载时，每条链路的 CSV 值用于对应端口和链路。节点 CSV 值用于对应节点的 `InPortProcessingDelay` 和 `AllocationTime`。

## 3. 网络参数

32 和 512 NPU 使用同一份网络参数，源自旧 A5 对比 case `rr-original-p32000`，并按当前 GitCode main 的参数接口生成。完整值见 [network_attribute.txt](32npu/network_attribute.txt)。

| 参数 | 值 |
| --- | --- |
| 传输 | RTP，TP 按流量按需建立 |
| RTP 在途窗口 | `DefaultMaxInflightPacketSize = 1000` 包 |
| WQE 分段上限 | `DefaultMaxWqeSegNum = 1000` |
| TP 乱序窗口 | `TpOooThreshold = 2048` |
| 重传 | GBN，动态 RTO，基准 102.4 µs，最多重传 7 次 |
| 选路 | `PER_PACKET_SHORTEST_PATHS` + `ROUND_ROBIN` |
| 流控 | `CBFC_SHARED`，共享初始信用 4096 cell，每 VL 保留初始信用 28 cell |
| CBFC 返还 | 每 VL 的控制包触发阈值 346 cell，控制包、数据包的返还粒度分别为 32、4 cell |
| CBFC cell | 每 cell 8 flit，每 flit 20 B |
| 队列调度 | `SP`，16 个 VL，16 个优先级 |
| 拥塞控制和故障注入 | 关闭 |
| Trace | 任务和端口开启，逐包和队列关闭，结束后自动解析 |

改参数时编辑目标 case 自己的 `network_attribute.txt`。模板的改动在下次生成 case 时复制到各 case。

## 4. 规格和数据档位

共 23 个规格、51 个 case，其中 45 个有流量。每行的每卡数据按顺序对应 `case01` 起的各目录。表内用需求表的“数据/NPU”口径，实际发送字节可在 `case.json` 的 `traffic_send_min_bytes_per_npu`、`traffic_send_max_bytes_per_npu` 和 `traffic_job_send_bytes` 中核对。

| 规格 | 算子 | NPU | 域数 × 域大小 | case | 表内每 NPU 数据量（按 case 顺序） |
| --- | --- | ---: | ---: | --- | --- |
| 14 | `hcom_allGather_AicpuKernel` | 32 | 1 × 32 | 01–06 | 458,304 B / 807,252,896 B / 1,217,119,954 B / 2,268,142,962 B / 2,170 MiB / 2,275,423,808 B |
| 15 | `hcom_reduceScatter_AicpuKernel` | 32 | 1 × 32 | 01–08 | 27.125 KiB / 895.125 KiB / 124 MiB / 248 MiB / 1,614,505,792 B / 2,434,239,908 B / 4,536,285,924 B / 4,340 MiB |
| 16 | `hcom_allGather_AicpuKernel` | 32 | 8 × 4 | 01 | 330.75 MiB |
| 17 | `hcom_reduceScatter_AicpuKernel` | 32 | 8 × 4 | 01 | 661.5 MiB |
| 18 | `MoeEpDispatch` | 32 | 1 × 32 | 01 | 约 386.237 MiB |
| 19 | `MoeEpCombine` | 32 | 1 × 32 | 01 | 784 MiB |
| 20 | `MoeEpCombine`，Dispatch 反向 | 32 | 1 × 32 | 01 | 784 MiB 梯度 + 448 KiB 路由权重梯度 |
| 21 | AllGather | 512 | 1 × 512 | 01–03 | 14,308 B / 515,088 KiB / 2,235.625 MiB |
| 22 | ReduceScatter | 512 | 1 × 512 | 01–03 | 28,616 B / 1,030,176 KiB / 4,471.25 MiB |
| 23 | AllGather | 512 | 128 × 4 | 01 | 330.75 MiB |
| 24 | ReduceScatter | 512 | 128 × 4 | 01 | 661.5 MiB |
| 25 | AllGather | 512 | 1 × 512 | 01–03 | 27,432 KiB / 1,143 MiB / 1,524 MiB |
| 26 | ReduceScatter | 512 | 1 × 512 | 01–03 | 27,432 KiB / 1,143 MiB / 1,524 MiB |
| 27 | AllToAllV | 512 | 1 × 512 | 01–02 | 190.5 MiB / 285.75 MiB |
| 28 | `MoeEpDispatch` | 512 | 1 × 512 | 01 | 约 905.841 MiB |
| 29 | `MoeEpCombine` | 512 | 1 × 512 | 01 | 889 MiB |
| 30 | `MoeEpCombine`，Dispatch 反向 | 512 | 1 × 512 | 01 | 889 MiB 梯度 + 508 KiB 路由权重梯度 |
| 31 | AllGather | 32 | 1 × 32 | 01–04 | 784 KiB / 49 MiB / 1,680 KiB / 105 MiB |
| 32 | ReduceScatter | 32 | 1 × 32 | 01–04 | 784 KiB / 49 MiB / 1,680 KiB / 105 MiB，暂缓生成流量 |
| 33 | AllToAll | 32 | 1 × 32 | 01 | 180 KiB，含本卡分片 |
| 34 | MegaMoe | 32 | 1 × 32 | 01–02 | T112 18,445 KiB / T400 65,875 KiB，暂时不运行 |
| 35 | `MoeDistributeDispatchV3` | 32 | 1 × 32 | 01 | 496 KiB |
| 36 | `MoeDistributeCombineV3` | 32 | 1 × 32 | 01 | 930 KiB |

### 流量规则

- **分域**以需求表的“通信域 DP”为准。DP 单元格为空或为 `—` 时，所有 NPU 放进一个域。表中 EP、CP 或 TP 域大小保存在元数据中。整拓扑成域时按“数据/NPU”建模，仿真总发送量可与原表的组内总量不同。
- **卡位**有多域时按等间隔交错取卡，各域同时启动，阶段依赖在各自域内生效。规格 16 第一组的仿真节点 ID 为 0、8、16、24，按卡号从 1 数起就是 1、9、17、25。规格 23 第一组为 0、128、256、384。
- **AllGather / ReduceScatter**采用 Ring 基线。每个域有 `域大小 - 1` 轮，每轮向下一个 rank 发送。下一轮等待前一轮完成，仿真器默认的依赖可见时延为 100 ns。整字节分片后，个别档位的每卡发送量与表值最多相差 187 B。
- **AllToAll、AllToAllV、Dispatch 和 Combine**采用均匀 A2A 的 pairwise 基线，每轮与一个对端交换。非整除字节均匀分摊，规格 33 的本卡分片留在本卡，网络中每卡实发 174.375 KiB。规格 20、30 的两类梯度已合并进同一档位的发送量。
- **规格 32 和 34**保留目录、拓扑和配置。规格 32 暂缓生成 `traffic.csv`，规格 34 的目录有“暂时不运行”说明。[规格 34 说明](test/Specification%20%2034/README.md)

规格 14 的 `case01` 可用来验收安装。32 卡各发 31 轮，每轮 14,784 B，合计 992 条任务。

## 5. 安装与编译

进入仓库根目录。机器上需有 Git、Python 3.12、C++ 编译器、CMake、Ninja 和 Boost 头文件。Ubuntu 24.04 可用 `sudo apt install git g++ cmake ninja-build libboost-dev python3.12-venv` 安装这些依赖。

```bash
cd /home/lixian/branch/A5_1127
git submodule update --init --recursive
python3.12 -m venv .venv-a5
source .venv-a5/bin/activate
python -m pip install -r scratch/ns-3-ub-tools/requirements.txt
```

如果仓库在别处，把第一行替换为自己的仓库路径。工具子模块当前基于 `0fec3ae`，`git submodule update` 会检出主仓记录的版本。

编译时启用 MTP，可以用同一个可执行文件跑单线程或多线程。编译的 `-j8` 控制编译并发，运行的 `--mtp-threads=8` 控制仿真线程数。

```bash
python ./ns3 configure --enable-modules=unified-bus \
  --disable-examples --disable-tests --disable-mpi --enable-mtp \
  --disable-werror -d release -G Ninja
python ./ns3 build -j 8 ub-quick-example
```

## 6. 检查和运行 case

### 单线程

```bash
case_dir='scratch/A5/test/Specification  14/case01'
python scratch/ns-3-ub-tools/ub_tools.py case check "$case_dir" --json
python scratch/A5/run_case.py "$case_dir" --mtp-threads=0
ls "$case_dir/output"
```

`case check` 会检查运行文件和拓扑、路由、流量引用。示例应显示 `"valid": true` 和 `"trafficTasks": 992`。`run_case.py` 处理目录中的空格，自动把 trace 和统计写回原 case。重复运行同一个目录会重建 `runlog/` 和更新 `output/`，需要保留旧结果时先复制输入到新目录。

### 8 线程

在新目录运行同一组输入，便于保留单线程结果。

```bash
case_dir='scratch/A5/test/Specification  14/case01'
mtp_case="$(mktemp -d /tmp/a5-mtp-case-XXXXXX)"
cp "$case_dir"/{case.json,network_attribute.txt,node.csv,routing_table.csv,topology.csv,traffic.csv} "$mtp_case/"
python scratch/A5/run_case.py "$mtp_case" --mtp-threads=8
ls "$mtp_case/output"
```

看到 `MTP enabled with 8 threads` 表示已启用。若报 `MTP requested but not compiled`，按上一节用 `--enable-mtp` 重新配置并编译。多线程下同一时刻的事件处理顺序可能不同，对比时记录线程数和参数。详见 [Unison 多线程说明](../../UNISON_README.md)。

要换 case，替换 `case_dir` 的路径。运行大用例时可加 `--stop-ms=10` 做限时排查，检查是否仍有任务未完成。完整跑结束后再用任务完成数和耗时做比较。

### 重解析已有 trace

```bash
case_dir='scratch/A5/test/Specification  14/case01'
analysis_dir="$(mktemp -d /tmp/a5-analysis-XXXXXX)"
python scratch/ns-3-ub-tools/ub_tools.py trace parse "$case_dir" \
  --output-dir "$analysis_dir" --json
wc -l "$analysis_dir"/{task_statistics.csv,throughput.csv}
```

`trace parse` 读取 `runlog/` 与 `traffic.csv`，可在仿真结束后单独运行。输出目录已有同名统计文件时，换新目录，或使用 `--overwrite` 更新。

## 7. 查看统计

| 文件 | 看什么 |
| --- | --- |
| `output/task_statistics.csv` | 每个任务的开始和完成时刻。单任务耗时为 `taskCompletesTime(us) - taskStartTime(us)`。整批耗时为最后完成时刻减最早开始时刻。 |
| `output/throughput.csv` | 按节点、端口和方向给出吞吐。端口活跃窗口内的利用率为 `throughput(Gbps) / 448 × 100%`。要看整批窗口的利用率，用该窗口内端口 trace 的字节数和同一个时间区间计算。 |

当前关闭逐包 trace，因此 `firstPacketSends(us)` 和 `lastPacketACKs(us)` 可能为 0。任务耗时用任务起止列。端口吞吐取该方向首末事件间隔，工具会按 Tx/Rx 的时间戳定义扣除一个边界包。端口和链路的对应关系可查 `topology.csv`。

### 本次验证

| 验证项 | 结果 |
| --- | --- |
| `ub_tools.py case check` | 规格 14 `case01` 和规格 21 `case01` 均通过，分别识别 992 和 261,632 条任务 |
| `ub_tools.py topology build` / `traffic allgather` | 32 NPU 试例生成成功，8 个 4 卡域共 96 条任务 |
| 规格 14 `case01`，单线程 | 992 条任务完成，368 条端口方向统计，丢包 0，整批耗时 106.770299 µs |
| 同一档位，8 线程 MTP | 992 条任务完成，368 条端口方向统计，丢包 0，整批耗时 106.770299 µs |
| `ub_tools.py trace parse` | 两种线程模式分别重解析，两份 CSV 均与各自自动生成的结果逐字节一致 |

运行第 6 节的单线程命令后，规格 14 的 `case01/output/` 下会生成 `task_statistics.csv` 和 `throughput.csv`。

## 8. 重新生成配置

生成前在仓库根目录激活第 5 节的 Python 环境。`generate_topology.py` 支持 32、64、96、128 和 512 NPU。拓扑脚本生成节点、链路、路由三个 CSV。运行 case 还需要网络配置和流量。

```bash
python scratch/A5/generate_topology.py --npu-count 32
python scratch/A5/generate_topology.py --npu-count 512
```

拓扑脚本可用 `--bandwidth-gbps`、`--mesh-delay-ns`、`--uplink-delay-ns` 和 `--l2-delay-ns` 调整链路参数。默认写入 `scratch/A5/32npu` 或 `scratch/A5/512npu`。随后用需求表生成 case，命令中的路径可换成本机的表格路径。

```bash
workbook='/home/lixian/branch/gh-main/scratch/需求表格/通信与通算建模需求.xlsx'
python scratch/A5/generate_cases.py "$workbook"
```

只生成指定规格可加 `--spec 14 16`。要保留原有 case 输入，可以加 `--output-dir "$(mktemp -d /tmp/a5-cases-XXXXXX)"`，将本次生成结果放进独立目录。
