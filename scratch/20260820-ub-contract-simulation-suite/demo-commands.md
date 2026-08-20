# UB Contract Simulation Demo Commands

这些命令都从当前 clean checkout 的仓库根目录执行：

```bash
cd /Users/ytxing/workspace/ns-3-ub-contract-simulation-suite-clean
```

每条仿真命令都复用已构建的 `ub-quick-example`，不会触发重新构建；结果会写回对应 case 的 `results/` 目录。不要并行执行多条命令。

也可以从任意目录直接调用 launcher；它会定位本 package 和同一 checkout 的 `ns3`：

```bash
bash /Users/ytxing/workspace/ns-3-ub-contract-simulation-suite-clean/scratch/20260820-ub-contract-simulation-suite/run_demo.sh network-per-packet
```

需要在终端查看 `ub-quick-example` 的完整控制台输出时，加 `--verbose`：

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh --verbose topology-3dtorus
```

## Package Checks and Figures

检查 25 个 case、matrix、contract coverage、manifest 以及所有声明工件：

```bash
.venv/bin/python scratch/20260820-ub-contract-simulation-suite/verify_package.py
```

根据当前 raw trace 重建 DCQCN、CAQM、PFC、CBFC 的 CSV/PDF/PNG 证据图：

```bash
.venv/bin/python scratch/20260820-ub-contract-simulation-suite/plot_algorithm_evidence.py
```

## 01 Topology

4-NPU FullMesh：6 条直连链路，验证所有有向 host pair 的直连传输。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh topology-fullmesh
```

16-NPU Clos：4 leaf、4 spine，验证跨 leaf 的多跳可达性。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh topology-clos
```

2x2x2 3D Torus：验证 X/Y/Z 六邻接和 wraparound 链路。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh topology-3dtorus
```

混合拓扑：组内 FullMesh 加组间交换平面，验证同组直连和跨组路径。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh topology-hybrid
```

## 02 Collective Traffic

AllReduce：16-NPU recursive halving/doubling，验证 phase 依赖和完成。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh traffic-allreduce
```

AllGather：16-NPU recursive doubling，验证分阶段聚合和完成。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh traffic-allgather
```

ReduceScatter：16-NPU recursive halving，验证分阶段规约和完成。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh traffic-reducescatter
```

AllToAll：16-NPU 的 240 个远端 rank pair 全部传输完成。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh traffic-alltoall
```

AllToAllV：16x16 非均匀矩阵，验证逐项字节映射和零对角约束。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh traffic-alltoallv
```

## 03 Protocol

Protocol WRITE：NPU 0 -> NPU 4 的 WRITE 报文、header stack 和逐跳身份。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh protocol-write
```

Protocol READ：READ request/response、反向数据和 header identity 关联。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh protocol-read
```

## 04 Network Algorithms

### Transaction Layer

LDST WRITE：`MEM_STORE` transaction 从 NPU 0 到 NPU 4 完成。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh transaction-ldst-write
```

LDST READ：`MEM_LOAD` request 到达目标并收到 response。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh transaction-ldst-read
```

### Transport Congestion Control

DCQCN：四条 16MiB 流，观察 MARK -> CNP -> sender 降速 -> recovery。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh transport-dcqcn
```

CAQM：四条 16MiB 流，观察 ACK feedback、sender window 和交换机队列调控。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh transport-caqm
```

### Transport Load Balancing

逐包 RR：单条 NPU 0 -> NPU 4 流，四条等价 spine 按 round-robin 轮转。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh transport-packet-rr
```

逐包 AR：四条流，Leaf 16 -> Spine 20 缩为 100Gbps，观察慢路径份额降低。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh transport-packet-ar
```

逐包 ECMP：单条流启用 `HASH64`，观察每个 packet 在四条等价 spine 上分散。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh transport-packet-ecmp
```

逐流 ECMP：四条流分别固定到等价 spine，观察每条 flow 的 next hop 不变。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh transport-flow-ecmp
```

### Network Layer Routing

网络层逐包路由：单条流在四个候选 next hop 间逐包切换。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh network-per-packet
```

网络层逐流路由：四条流各自保持一个 next hop。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh network-per-flow
```

### Data-Link Flow Control

PFC：固定上/下水线触发 priority-7 的 PAUSE/RESUME。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh datalink-pfc
```

CBFC：观察 credit consume、credit 不足阻塞、credit restore 和 resume。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh datalink-cbfc
```

### Data-Link Arbitration

Strict Priority：priority 7 > 8 > 9，观察高优先级持续 backlog 时的服务顺序。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh datalink-sp
```

DWRR：priority 7、8、9 按约 1:2:4 获得服务。

```bash
bash scratch/20260820-ub-contract-simulation-suite/run_demo.sh datalink-dwrr
```

## Restore The Archived Baseline

演示时重复运行会覆盖对应 case 的运行产物。要恢复当前已经验收的结果基线，在仓库根目录执行：

```bash
tar -xzf scratch/20260820-ub-contract-simulation-suite/archive/ub-contract-simulation-suite-complete-20260820.tar.gz -C .
```

归档身份、来源 commit、校验和和恢复说明见 `BASELINE-20260820.md`。
