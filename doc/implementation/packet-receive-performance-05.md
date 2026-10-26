# 接收与 CBFC 集成及性能验收

> Historical source evidence imported from `d1eb3a967`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

01–04实现和集成正确性验收完成。性能按用户后续指令提前结束，只报告三版各一次预热的
初步观测：C相对B wall降低0.587%、CPU降低0.576%，相对A wall增加2.834%、CPU增加2.816%。
没有完成任何正式轮次，不能确认稳定提速；原五轮要求已由用户明确缩减，未执行项不记通过。

本轮只实施已确认的终点接收连续消费和同步 ModifyLink 模板。发送格式、owner 请求查找、
校验顺序、观察解析恢复、payload 所有权副本及五个 CBFC/switch 调用体均保留。
最初工作区的九个提前修改文件已完整备份并按 ticket 分离，未被当作固定 B 或既有验收证据。

## 固定源码与实施记录

| 版本 | 准确 commit | 角色 |
|---|---|---|
| A | `b9da61208aeb44975ee4177879d6f454599e1a0b` | 封装前性能对照 |
| B | `7d569d914b64040644de8e378d94a5c2143b4f1d` | 优化前行为及性能对照 |
| C | `2e1c70c50c43c54b2d7a9639a5035ee438397fea` | 完成01–04、集成正确性验收后固定的优化版 |

| Ticket | Implementation | Closeout |
|---|---|---|
| 01 RTP | `633a6f1c774d3d206b3b51a9d3c46a8ecde76b0f` | `4ef8f196951ed47c565b56033f03bbc2bfe9afdb` |
| 02 LDST | `084c4c74737d8ec876d01338b2360fd8292e36d0` | `6cd5354b0f3da44360d3988423ebe1c1d6141bd3` |
| 03 CTP | `3aa09af4b81eceefad6ca90a4520fa0dc55e46e2` | `67f89a16a16b9102eb347659d148c99e5fd74aa6` |
| 04 CBFC | `b90c481419852fa9f8a9d0aa32e41643e913869f` | `2e1c70c50c43c54b2d7a9639a5035ee438397fea` |

各项复用、旧路径表征、增补断言、独立复查及定向验证详见
[01 RTP](packet-receive-performance-01.md)、[02 LDST](packet-receive-performance-02.md)、
[03 CTP](packet-receive-performance-03.md)、[04 CBFC](packet-receive-performance-04.md)。
05 不修改生产源码；后续报告及closeout提交不改变上述C的源码身份。

## 集成正确性

执行 `python3.12 ./ns3 build -j2`，全部已配置目标构建通过。
执行 `python3.12 ./test.py --no-build --jobs=1 --retain --verbose-failed --nocolor`
（附 `--xml` / `--text` 输出到新包 integration/full），完整 QUICK 结果为181 PASS、1 FAIL。
01–04要求的22个 suite 均在最终代码上通过；未运行 MPI/MTP/EXTENSIVE。

唯一失败 `pcap-file` 无法打开 `src/network/test/known.pcap`。在独立 worktree
`/home/luosichen/.codex/worktrees/receive-b-validation/packet-header-encapsulation` 的固定 B 上，
以相同 release 编译器、tests ON、network 模块构建 test-runner，实际运行
`python3.12 ./ns3 run --no-build 'test-runner --test-name=pcap-file --verbose'`，
重现同一首个失败（pcap-file-test-suite.cc:1249）。B/C实现和测试文件 SHA256 相同，
两边均缺少该 fixture。这是已核实的既有失败，未记为 PASS，也未扩大范围修补。

复用原 `capture-case.cc` 和未变更的 `ub-wire-evidence.h`，在现有端口发送 trace 上记录
序列化 bytes、整数模拟时间、节点和端口；不创建 Link 层协议 oracle。B/C使用隔离输入/输出：

| 场景 | 一致的 wire 记录数 |
|---|---:|
| 2nodes_single-tp | 3456 |
| retrans/SELE_fast/non_first_tp_packet_loss_markpsn | 38 |
| 2nodes_atomic_ctp | 208 |
| 2nodes_ldst-cfg7 | 128 |
| 2nodes_single-tp_cbfc-credit-small | 9716 |
| reliable-rerouting/2nodes_reliable-rerouting | 13438 |
| 总计 | 26984 |

六场景的输入、wire bytes 和全部确定性任务/trace/parser输出哈希完全一致；仿真与解析均退出0。
源、编译、运行命令和哈希见新包 `integration/capture-provenance.json`、`capture-manifest.json`、
`commands.jsonl`、`milestone-comparison.json`，完整测试见 `full-result-summary.json`。

独立集成源码复查核对了固定 B 与所有 ticket diff：旧 Parse 后 Consume*Headers 接口已删除；
消费路径共享旧机械 helper/TA codec；观察路径保留恢复顺序。RTP请求查找仍在base与扩展间；
CTP仍先carrier/Entity/port/CNP，再padding/base、精确owner校验、扩展及payload/taskId；
LDST trace长度保留旧阶段。现有 transfer/payload Copy、tag、回调、状态、计时和信用顺序未变。
没有发现新增规则/parser副本、未声明行为变化或无法解释的协议差异。

## 性能实验合同

新包：`scratch/packet-receive-performance-runtime/`；未修改或重启旧包驱动。
复制并核对旧包 inputs/frozen 的5个 SHA256，不重新标定。
64主机、8 leaf、8 spine，128条400Gbps/20ns链路，allocation=1ns、forward=0ns。
RTP URMA_WRITE AllToAll + CBFC，4032任务、8 phase、19267584 bytes/pair，
总payload 77686898688 bytes；on-demand TP，per-flow shortest/HASH64；CC/fault/rerouting关闭。
最小task trace，lifecycle/自动解析关闭，完整 network_attribute.txt 字节不变。

三版独立干净构建根：`/home/luosichen/.codex/worktrees/receive-perf-{a,b,c}/packet-header-encapsulation`。
tools固定 `0fec3aedb7fe778b8282a5a1257a262a80d3029d`，compiler为Ubuntu GCC13.3.0，
三版均为release、`-O3 -DNDEBUG`、C++20，native optimizations/assert/log关闭；
tests/examples/MPI/MTP关闭；每次构建最多-j2，build/test/simulation全部串行。
运行前固定二进制、加载库、配置、命令和输入哈希。

原计划每版一次完整预热；五轮正式次序ABC/BCA/CAB/ACB/BAC，共18次。
该合同在运行前冻结，后续用户缩减执行范围见下文，原合同和哈希没有改写。
直接 `/usr/bin/time -v -o <case>/resources.txt /usr/bin/taskset -c 15 <binary>`，
附准确case路径、structured-topology-file、compressed-routing-file、
`--route-runtime-mode=compressed-table-lookup --RngSeed=1 --RngRun=1`。
每行1800秒超时。主wall取GNU time，外部monotonic另存，CPU为user+system，RSS为进程峰值。
生成、构建、校验、解析、报告在计时外。完整argv/cwd/env见包内command-manifest.yaml。

预测是C相对B减少wall/CPU，任务身份、完成及整数模拟起止时间一致；不预设C快于A，
不设固定提速比例。原checkpoint约定平坦或回退仍完成矩阵；退出非零、超时、任务证据缺失/重复/不一致、
资源故障则停止后续行，保留所有结果，不自动挑选或重跑。

## 性能结果

用户在三次预热完成、第一轮A运行中要求“别运行了，跑一轮就行”，随后明确选择
“现在结束，用已有三版预热结果收口（仅作初步比较）”。该指令仅替代正式五轮执行要求，
实现和正确性标准保持不变。新包中保存了
[amendment-01.md](../../scratch/packet-receive-performance-runtime/amendment-01.md) 与JSON记录。

2026-10-22T23:30:22.793287Z对当前time/模拟器进程组发送SIGTERM；驱动记录exit=-15并停止。
驱动及其time/模拟器进程均已确认退出，未继续启动其他行，没有重跑。`round-01-A`的
外部计时266.92秒仅记录中止时点，不是完整运行耗时，完全排除性能比较。
原始退出信息、部分输出与驱动最终状态保存在包内；当前ledger补充用户中止原因。

| 计划部分 | 实际结果 | 有效正式样本 |
|---|---|---:|
| 预热A/B/C | 各一次成功，按ABC次序 | 0 |
| 正式第1轮A | 用户中止，exit=-15 | 0 |
| 正式第1轮B/C | 未启动，用户取消 | 0 |
| 正式第2–5轮 | 全部12行未启动，用户取消 | 0 |

以下均是预热观测，每版n=1，未重新标为正式样本。wall以GNU time为准，CPU合计为user+system。

| 版本 | Wall秒 | User秒 | System秒 | CPU合计秒 | Max RSS KiB |
|---|---:|---:|---:|---:|---:|
| A 封装前 | 809.09 | 800.47 | 0.42 | 800.89 | 174816 |
| B 优化前 | 836.93 | 827.80 | 0.41 | 828.21 | 174760 |
| C 优化后 | 832.02 | 823.01 | 0.43 | 823.44 | 174772 |

| 比较 | Wall比值 | Wall变化 | CPU比值 | CPU变化 | RSS变化 |
|---|---:|---:|---:|---:|---:|
| C/B | 0.994133 | -0.587% | 0.994241 | -0.576% | +0.007% |
| C/A | 1.028340 | +2.834% | 1.028156 | +2.816% | -0.025% |
| B/A | 1.034409 | +3.441% | 1.034112 | +3.411% | -0.032% |

比值为分子/分母，低于1表示对应开销较低。原预测是C低于B，当前观测方向符合；
但差异很小且每版只有一次预热，正式预测结论仍为 **inconclusive**。
不能把这些值解释为可重复收益，也不能确认C/A回退的稳定幅度。
各版本重复测量分布、正式每轮配对比值及配对中位数均不可取得，不用单点伪造分布。

三版均退出0，4032个任务身份、完成数和整数模拟起止时间完全一致；最晚完成49220668200ps。
任务时间摘要SHA256为
`c422174ecb290d9b82cf5db754488ab128a5bfd165a9dd752489e087fc626367`。
这说明本负载的任务级结果一致；逐字节证据来自前述B/C六场景，不能把任务摘要当成全事件对比。

环境为VMware客体，Linux7.0.0-38-generic、x86_64，报告CPU为Intel Core Ultra7 270K Plus，
内存12195188KiB。模拟器绑CPU15；51次环境采样中48次捕获到模拟器，均为单线程、VmSwap=0。
各版首个采样点发生在子进程启动阶段，没有模拟器观测；GNU time的swaps均为0。
频率/调频控制接口不可用，未锁频；客体有其他活动，约3GiB既有swap占用。
A/B/C运行期全局swap-in分别1211/58/135页、swap-out均0；1分钟load范围分别
1.64–3.67、1.54–3.03、1.39–2.41。监测不能排除宿主调度、频率和客体其他进程干扰。
ABC预热没有轮换，冷缓存和时间漂移也未被正式重复控制；0.59%的观测差异不能据此归因。

## 原始证据与复现定位

原始大日志、新旧实验包均留在本地，不随本报告提交。新包入口及数据：

- [完整初步报告及18行状态](../../scratch/packet-receive-performance-runtime/analysis/report.md)
- [机器可读结果](../../scratch/packet-receive-performance-runtime/analysis/results.json) 与
  [测量表](../../scratch/packet-receive-performance-runtime/analysis/measurements.csv)
- [冻结精确命令](../../scratch/packet-receive-performance-runtime/command-manifest.yaml)、
  [输入哈希](../../scratch/packet-receive-performance-runtime/inputs/frozen/input-hashes.json)、
  [实际执行ledger](../../scratch/packet-receive-performance-runtime/run-ledger.md)
- [集成QUICK摘要](../../scratch/packet-receive-performance-runtime/integration/full-result-summary.json)、
  [B/C字节及输出对比](../../scratch/packet-receive-performance-runtime/integration/milestone-comparison.json)
- [构建匹配设置](../../scratch/packet-receive-performance-runtime/build-logs/matched-settings.json)，
  同目录A/B/C-build-info.json保存准确commit、executable及每个加载库的SHA256。

五个冻结输入的SHA256也保存在版本化报告内，便于原始包身份核对：

| 文件 | SHA256 |
|---|---|
| compressed_routing.bin | `3174ee3172c2b57fad8995abae391cc6147c1d2d8da79483b96bb966135bc685` |
| network_attribute.txt | `263ceac62cda9d871f9b6c463e19a629262dda861109a160aac5c7b48dd6c841` |
| structured_summary.json | `5e2367ab5136c7618d71314c2caefc0c7977933f1cb3999cc91010aa36f53f45` |
| structured_topology.txt | `164bf923f1cba0bd1a9c5fb3f168b879bdf4475f14cd3acd9195c202a751cb9b` |
| traffic.csv | `8fbc5bde4c338f9e485578130fd7c3d1e4a33acd78829ba99dd3456d36951fb0` |

仅分析已有数据的实际命令为：
`python3.12 scratch/packet-receive-performance-runtime/analysis-amended.py`。
它没有调用构建、测试或模拟器。复核原冻结合同12项和三次预热产物231项SHA256通过；
逐项核对GNU time数值、任务时间摘要、51次环境采样（48次模拟器观测）和18行完整状态。
原`analyze.py`仍原样保留，但未用于把提前结束伪装为五轮完成。

## 结构证据与边界

普通RTP WRITE终点解析由13 Remove+13 Add+2 Peek+1 RemoveAtStart降为7 Remove+1 Peek；
不包括switch观察和业务payload保存。B的TryAttachPiggybackCredit有24字节std::function
捕获包装new/delete，优化后对应路径消失。结构证据不等于整程耗时收益。

本轮只测该RTP+CBFC组合负载，不声称CTP/LDST实测提速、各优化独立贡献、逐事件完全一致
或硬件吞吐提升。正式轮换未执行；当前只是预热级初步比较。

## 单独复查

实现/分析结束后另行核对了固定源码身份、原始资源记录、比值方向、全部18行状态、
任务摘要与集成证据、报告链接和限制措辞。复查修正了环境采样数与模拟器观测数的区分，
其余未发现问题。12项冻结合同和231项产物哈希通过，
提交中的所有源码commit均准确解析，tools commit在其子模块内核验。
当前生产源码与固定C无差异；只增加完成证据，不重新构建或运行仿真。
原始复查记录为新包`analysis/review.json`。五轮正式验收未完成这一事实保留，
ticket05按用户缩减后的初步比较范围收尾。

## Knowledge Sources

已确认的receive-performance spec/tickets、AGENTS.md、doc/agents/implementation-workflow.md、
CONTEXT.md、ADRs0023/0029/0030/0031/0032，固定B生产路径和已有测试/场景/capture边界。
实验方法依据仓库controlled-experiment-method与throughput-evidence；冻结输入来源与helper
复用见新包provenance。未把不可取得的dev-knowledge/specification PDF当作已查阅依据。


## Closeout

Implementation/acceptance记录提交：`af20c59de42674509b765e2cbe1a4a8fed5cdcbf`。
01–05按序完成实现、定向验证、单独复查和独立closeout；05性能范围按用户明确指令缩减。
正确性证据已验收，原五轮性能矩阵未完成，报告仅给出三版各一次预热的初步结果。
未完成正式样本不记通过，不补跑；当前无运行中的本任务测量驱动或模拟器。
C仍固定为`2e1c70c50c43c54b2d7a9639a5035ee438397fea`，本项提交只包含文档。
原始备份、新旧实验包、准确构建根与日志保留在本地。未push。
