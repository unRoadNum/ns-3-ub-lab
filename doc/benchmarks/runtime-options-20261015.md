# 仿真运行优化：构建选项与实测边界

2026-10-15。耗时指宿主机运行仿真器的时间；FCT/makespan 指模拟应用时间。

当前 next 的入端口摊销清理在普通构建中自动使用，见 [已有运行与内存优化](runtime-memory-20261012.md)。MTP 和 LTO 都是既有构建选项，默认 OFF。下面的命令说明如何使用它们，并记录本轮实验的适用边界。

| 配置 | 开启方式 | 适用场景 |
| --- | --- | --- |
| 单线程、MTP OFF | 默认；`--disable-mtp` 可显式覆盖旧配置缓存 | 单线程仿真，避免启用 MTP 后的引用计数、复用策略和锁等额外成本 |
| LTO | configure 时加 `-- -DNS3_LINK_TIME_OPTIMIZATION=ON` | 支持 LTO 的工具链；愿意承担额外链接时间/内存，按实际负载测量收益 |
| MTP | configure 加 `--enable-mtp`，运行时设 `--mtp-threads=N`，N≥2 | 可分区并行的负载；需评估同步开销，并核对模拟结果 |

单线程默认已关闭 MTP，不需要再通过 `--disable-mtp` 获得一次额外收益。编译启用 MTP 后设 `--mtp-threads=1`，仍是启用 MTP 的构建，不能替代关闭构建选项。关闭 MTP 的效果涉及 Buffer free list、Hasher 复用、Ptr 引用计数和 metadata 锁等路径，不能全部归因于原子计数。

LTO（链接时优化）让编译器在链接时跨编译单元优化，例如扩大内联和消除冗余代码。它是编译选项，不改变仿真应用的调度 API。配置日志应出现 `Link-time optimization (LTO) is supported.`；仅看到缓存参数为 ON 不能证明工具链已启用 LTO。

使用 Python 3.12，按可用资源设置构建并行度。默认单线程：

```bash
BUILD_JOBS=4
python3.12 ./ns3 configure --build-profile=release \
  --enable-modules=unified-bus --disable-mtp --disable-werror \
  -- -DNS3_LINK_TIME_OPTIMIZATION=OFF
python3.12 ./ns3 build -j "$BUILD_JOBS" ub-quick-example
python3.12 ./ns3 run --no-build \
  'scratch/ub-quick-example --case-path=scratch/2nodes_single-tp'
```

单线程加 LTO，重新配置并构建：

```bash
python3.12 ./ns3 configure --build-profile=release \
  --enable-modules=unified-bus --disable-mtp --disable-werror \
  -- -DNS3_LINK_TIME_OPTIMIZATION=ON
python3.12 ./ns3 build -j "$BUILD_JOBS" ub-quick-example
```

实际多线程示例，LTO 可独立选择：

```bash
python3.12 ./ns3 configure --build-profile=release \
  --enable-modules=unified-bus --enable-mtp --disable-werror \
  -- -DNS3_LINK_TIME_OPTIMIZATION=OFF
python3.12 ./ns3 build -j "$BUILD_JOBS" ub-quick-example
python3.12 ./ns3 run --no-build \
  'scratch/ub-quick-example --case-path=scratch/clos_32hosts-4leafs-8spines_pod2pod --mtp-threads=4'
```

实际工作线程数还受逻辑分区数限制；LocalMtp 是单进程多线程，MPI 多进程另见 [Unison 使用说明](../../UNISON_README.md)。历史同输入比较中，LocalSingle 与 MTP 的部分任务时间不同，不能把切换执行模式当作结果等价的提速开关。相同线程数下的优化等价检查不证明不同执行模式彼此等价。

本轮评估了 typed-event 原型：用具体成员函数、对象和参数 tuple 替代成员事件的 `std::function/std::bind` 包装。它没有合入 next；以下数据用于说明评估结论，当前 next 没有 typed-event 开关。

源码起点是已含入端口摊销清理的 `7c57d26b`。六套 release 构建保持 MPI ON，固定 MTP/LTO/线程数成对比较：N/NT 为 MTP OFF、LTO OFF；NL/NTL 为 MTP OFF、LTO ON；B/T 为 MTP ON、LTO OFF、运行4线程。T 表示加入原型。运行不使用 MPI launcher。功能/诊断共52次，性能共48次，每个性能点每臂3次独立进程，成对次序按 seed 20261015 打乱。

hw-server 为 Ubuntu 24.04、GCC 13.3、16逻辑CPU、60GiB内存。构建、测试和仿真串行，使用 `prio high`；服务器非独占，运行时1分钟负载为14.68–19.42。工作负载输入逐字节沿用，普通 Clos 的 DEVICE allocation/forwarding 为1ns/0ns，SWITCH 为10ns/150ns；MTU4096B、依赖可见延迟100ns、初始与链路偏移0ps。诊断用例保持各自既有参数。集合通信采用独立32-rank组，512主机的ring不是一次全域512-rank collective。

| 固定配置 | case | 端到端中位秒：对照 → 原型 | 端到端速比 | 原生run阶段速比 | 峰值RSS降幅 |
| --- | --- | ---: | ---: | ---: | ---: |
| MTP OFF，LTO OFF | 128 permutation 1MiB | 3.0515 → 2.8266 | 1.0796× | 1.0929× | −0.01% |
| MTP OFF，LTO OFF | 512 ring AllReduce 1MiB | 17.5003 → 16.3433 | 1.0708× | 1.0729× | 0.22% |
| MTP OFF，LTO OFF | 512 all-to-all 1MiB | 13.5644 → 14.3873 | 0.9428× | 0.9406× | −0.22% |
| MTP OFF，LTO OFF | 16384 permutation 64KiB | 39.8004 → 37.0022 | 1.0756× | 1.0813× | 0.62% |
| MTP OFF，LTO ON | 512 ring AllReduce 1MiB | 17.8133 → 15.6805 | 1.1360× | 1.1390× | 0.97% |
| MTP OFF，LTO ON | 16384 permutation 64KiB | 38.3190 → 36.0761 | 1.0622× | 1.0675× | 0.68% |
| MTP ON，4线程 | 512 all-to-all 1MiB | 19.2713 → 18.5879 | 1.0368× | 1.0375× | −0.03% |
| MTP ON，4线程 | 16384 permutation 64KiB | 57.6536 → 66.6635 | 0.8648× | 0.8588× | 0.95% |

速比为对照耗时/原型耗时，大于1表示更快；每行只表示加入T的增量，不能用于断言LTO或MTP自身的收益。原生run阶段包含建场景、激活任务和 `Simulator::Run()`，不同于纯 `Simulator::Run()`。端到端覆盖进程启动至退出，构建耗时不计入；RSS为GNU time的峰值，正降幅表示减小。逐点三次min/median/max及RSS见 [实测数据](runtime-options-20261015.csv)。

7/8组的三次端到端及原生run范围重叠；这些范围不是置信区间。4线程16K点的对照范围为57.392–59.173秒，原型为60.823–68.011秒，完全更慢，中位耗时增加15.63%。默认单线程512 all-to-all中位耗时增加6.07%，范围重叠。当前证据支持收益依赖负载，尚未定位多线程回退原因；峰值RSS改善均不足1%。

独立审计重算全部100次运行的882,220个任务实例：50组配对与32组重复比较，原始输出逐字节一致，无排序归一化；完整eligible FCT/makespan差异均为0ps。100份原生阶段计时和GNU time记录一致。逐包/端口/CBFC/TP-debug仅在对应诊断用例启用，性能用例按原配置输出任务trace。

六套构建各8个目标测试suite通过。原型完整构建覆盖41个可用模块及examples，构建成功；426个QUICK suite逐项运行，在源码目录重跑受目录影响的失败后，415个通过、11个失败。10个依赖Git树缺失的参考数据：AODV、mesh dot11s/flame、mobility、3个hybrid例子、pcap-file、TCP loss/state（`.pcap`/`.mob`/`.reflog`）；`unified-bus-examples` 在对照和原型均因任务统计CSV空字段触发 `std::stod` 异常。本轮未获得完整QUICK全通过结论。

原始工件位于 hw-server `/home/xingyitao/runs/ns3-ub-next-typed-event-20261015/`，包括 `command-manifest.yaml`、`blocks/`、`results/`、构建与逐suite日志。工作区 `experiments/ns3-ub-next-typed-event-20261015/` 保存 `audit-RESULT.md`、`audit-performance-independent.csv`、`audit-final-audit.json` 及结论。后续中止的构建不计入上述已完成的100次运行。
