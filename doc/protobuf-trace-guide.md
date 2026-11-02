# 使用可选 Protobuf trace

默认仍为 CSV，不需要 Protobuf。Protobuf 将同一批原始观察写成二进制，不改变 trace
preset、协议、采样或统计口径，也不会自动生成一套 CSV 副本。支持的 18 个原始家族见
[字段登记](protobuf-trace-fields.md)，精确格式和 API 合同见
[trace 格式说明](trace-runlog-format.md#optional-protobuf-trace-frozen-v1)。

在已测的两组高 trace Clos 负载中，采集耗时中位数减少 7.6–10.2%，原始空间减少
21.8–22.2%；直接离线分析却慢了 16.7–19.1 倍，小流量 MPI/hybrid 文件也略大。
这是采集阶段的收益，不是端到端加速承诺；参见[完整实验](benchmarks/protobuf-trace/README.md)。

## 1. 构建与依赖

以下命令均在主仓库根目录执行。先完成 [Quick Start](../QUICK_START.md) 的普通依赖安装。
从 Git 取得主仓库和其固定的工具子模块：

```sh
git submodule update --init --recursive
```

默认 CSV 构建（显式 OFF 也能清除先前 CMake 缓存中的 ON）：

```sh
python3.12 ./ns3 configure --enable-modules=unified-bus --disable-examples --disable-tests --disable-mpi --disable-mtp --disable-werror -d release -G Ninja -- -DNS3_UB_PROTOBUF_TRACE=OFF
python3.12 ./ns3 build -j 4 ub-quick-example
```

启用 PB 前，安装配套的 `protoc`、C++ headers 和 Protobuf Lite 库。实际验证过的组合是
3.21.12 / GCC 13.3 / CMake 3.28.3；其他组合需通过配置时的生成、编译、链接和执行检查。
配置不会下载依赖，目前不支持交叉编译探针。已有配套安装后执行：

```sh
python3.12 ./ns3 configure --enable-modules=unified-bus --disable-examples --disable-tests --disable-mpi --disable-mtp --disable-werror -d release -G Ninja -- -DNS3_UB_PROTOBUF_TRACE=ON
python3.12 ./ns3 build -j 4 ub-quick-example
python3.12 -m pip install -r scratch/ns-3-ub-tools/trace_analysis/requirements-protobuf.txt
```

非标准安装可在 `--` 后加 `-DCMAKE_PREFIX_PATH=/absolute/prefix` 和
`-DProtobuf_PROTOC_EXECUTABLE=/absolute/protoc`；配置日志会显示实际选择。
Python 依赖只供 PB 读取，当前固定安装版本与实测支持矩阵见
[工具兼容说明](../scratch/ns-3-ub-tools/testdata/protobuf/README.md)。旧 CSV/text/gzip
分析 API 和 `parse_trace.py` 仍只需标准库；统一 `ub_tools.py` CLI 还需普通工具依赖。

## 2. 创建独立示例并选择格式

以下示例复制两节点输入，并通过当前运行时参数目录写出完整 resolved 配置。
`csv` 是默认值；改为 `protobuf` 前需先完成上面的 ON 构建。每次运行这段命令都创建新目录：

```sh
mkdir -p .scratch
TRACE_DEMO_CASE=$(mktemp -d "$PWD/.scratch/trace-demo.XXXXXX")
TRACE_DEMO_FORMAT=csv
export TRACE_DEMO_CASE TRACE_DEMO_FORMAT
python3.12 - <<'PY'
import os, shlex, shutil, sys
from pathlib import Path
sys.path.insert(0, '.agents/skills/openusim-run-experiment/scripts')
from openusim_run_experiment.network_attribute_writer import (
    observability_preset, write_network_attributes,
)
source = Path('scratch/2nodes_single-tp')
case = Path(os.environ['TRACE_DEMO_CASE'])
for name in ('node.csv', 'topology.csv', 'routing_table.csv', 'traffic.csv', 'transport_channel.csv'):
    if (source / name).is_file():
        shutil.copy2(source / name, case / name)
overrides = {}
for line in (source / 'network_attribute.txt').read_text().splitlines():
    parts = shlex.split(line, comments=True)
    if len(parts) == 3 and parts[0] in ('global', 'default'):
        key = parts[1].replace('::InitialRTO', '::BaseRTO')  # Existing runtime alias.
        overrides[key] = parts[2]
overrides.update(observability_preset('balanced'))
overrides.update(UB_TRACE_FORMAT=os.environ['TRACE_DEMO_FORMAT'], UB_PARSE_TRACE_ENABLE='false')
write_network_attributes(case, explicit_overrides=overrides)
print(case)
PY
python3.12 ./ns3 run --no-build "scratch/ub-quick-example --case-path=$TRACE_DEMO_CASE"
```

运行时通过 `global UB_TRACE_FORMAT "csv"` 或 `"protobuf"` 选择格式，格式与
minimal/balanced/detailed 的采集开关相互独立。参数目录由 `--PrintTypeIds`、各组件
`--ClassName` 和 `--PrintUbGlobals` 查询产生，缓存于 `.openusim/project/parameter-catalog.json`；
换构建后如需强制刷新，可先移走该缓存再调用 writer。不要从本文复制一份静态默认参数表。

未知格式、缺少已编译的 PB 能力、非法缓冲/FD 配额在清理旧输出前报错，不会静默切回 CSV。
正常开始新运行会重建 `runlog/`，并清理 `output/` 中两类旧 rerouting 原始 CSV；已有派生报表、
summary 和其他用户文件保留。因此示例使用独立目录，归档完成的 case 后再复用目录。

## 3. 直接统计与可读导出

```sh
python3.12 scratch/ns-3-ub-tools/ub_tools.py trace parse "$TRACE_DEMO_CASE" --output-dir "$TRACE_DEMO_CASE/reports" --format auto --json
```

这会直接读取原始格式生成 `task_statistics.csv` 和 `throughput.csv`；PB 不经原始 CSV 中间文件。
已有报表需要明确加 `--overwrite`。`auto` 遇到新旧原始格式并存时报歧义；可显式选
`--format csv` 或 `--format protobuf`，但不能借此补齐不完整 PB 归档。
旧入口 `python3.12 scratch/ns-3-ub-tools/trace_analysis/parse_trace.py CASE false --format protobuf`
也可用，保留其覆盖报表行为。若需要运行结束后自动分析，将 resolved 配置中的
`UB_PARSE_TRACE_ENABLE` 设为 true，并正确设置 `UB_PYTHON_SCRIPT_PATH`。

对 PB case 导出人工可读视图，目的目录必须不存在或为空：

```sh
python3.12 scratch/ns-3-ub-tools/ub_tools.py trace export "$TRACE_DEMO_CASE" --output-dir "$TRACE_DEMO_CASE/view" --json
python3.12 scratch/ns-3-ub-tools/ub_tools.py trace export "$TRACE_DEMO_CASE" --output-dir "$TRACE_DEMO_CASE/selected-view" --start-ps 1000 --end-ps 2000 --max-records 100 --json
```

时间是整数 ps、区间 `[start,end)`；条数上限作用于整条命令。遍历按 rank、相对路径、文件内顺序，
不是全局时间排序。达到筛选上限后仍验证输入的剩余部分。零匹配文件仍有表头；过滤不等于 partial。
显式 `--file FILE.pbtrace` 可重复使用，必要时加 `--schema ARCHIVED_SCHEMA.pb`，且不能同时提供 CASE。
CASE export 检查清单和全部流；显式文件只证明所选文件，不证明整套 case 完整。

## 4. 自定义 Python 分析

从主仓库执行 `PYTHONPATH="$PWD/scratch/ns-3-ub-tools" python3.12 your_analysis.py`。
接口返回普通 Python 值及 None，不要求操作 protobuf 对象。下面示例统计一个端口流中的观察字节，
不是链路线速或吞吐率；它在完整验证所选流后才发布派生 JSON：

```python
import json, os, tempfile
from pathlib import Path
from trace_analysis.api import open_trace

case = Path(os.environ['TRACE_DEMO_CASE'])
source = next((case / 'runlog/protobuf').rglob('PortTrace_*.pbtrace'))
total = 0
with open_trace(source) as reader:
    for record in reader:
        total += record.fields['packet_size_bytes']
    assert reader.status.state == 'complete'
target = case / 'port-observed-bytes.json'
temporary = None
try:
    with tempfile.NamedTemporaryFile(mode='w', dir=case, delete=False) as output:
        temporary = Path(output.name)
        json.dump({'observed_bytes': total}, output)
    os.replace(temporary, target)
finally:
    if temporary is not None:
        temporary.unlink(missing_ok=True)
```

单流 `open_trace` 不验证整个 case 清单。提前 break 后状态仍是 `unchecked`；可在关闭前调用
`validate_remaining()` 验证后缀，close 本身不扫描。旧格式遍历成功为 `legacy_eof`。

Protobuf reader 还提供 `iter_field_batches()`，按顺序返回已验证字段字典的 list，通常对应一个
完整帧；若已逐行读过该帧，则返回剩余部分。它与行 API 共用读取位置和校验逻辑，一批暴露前
已验证其中全部记录，读尽后才验证 footer。提前停止仍为 `unchecked`；`validate_remaining()`
继续验证后缀。旧 CSV/文本 reader 仍使用逐行 API。分析和导出会复用这条批量路径，统计口径、
CSV 字节、筛选/quota 及发布规则保持一致。
`TraceError` 的子类区分依赖、版本、schema、格式、截断、I/O、选择与发布错误，失败不是正常 EOF。

## 5. 中断结果与归档

```sh
python3.12 scratch/ns-3-ub-tools/ub_tools.py trace recover "$TRACE_DEMO_CASE" --output-dir "$TRACE_DEMO_CASE/recovered-view" --json
```

恢复只取第一个坏记录或坏 footer 前的连续合法前缀，不跨损坏区拼接，也不修改源文件。
不完整流输出 `.partial.csv`；完整流仍为 `.csv`。未知版本、坏 schema/header 和系统读取错误仍失败。
预期的 partial 恢复退出码可以为 0，因此必须看 `export-info.json` 中的状态、停止原因和偏移。
`open_recovery_trace` / `recover_trace` 提供相同 API 合同。恢复不制造成功 manifest，不证明 case 完整。

一起保存整个 `runlog/protobuf/`（包括 `schema.pb`、`manifest.json` 和所有 rank 子目录），以及
case 输入、resolved 配置和版本信息。直接统计还需要 `traffic.csv`。CSV 视图应连同
`export-info.json` 保存。历史读取不依赖模拟器源码、protoc 或 generated bindings；冻结的 1/1
样本和适配器必须保留，新版工具对未支持的版本明确拒绝。

footer/manifest 证明记录集正常收尾，不证明全部任务完成。v1 没有 payload CRC、run_id，不能保证
检出所有内容翻转或同格式文件替换，也不保证断电持久化。报表发布失败会尽量回滚；若留下
`.trace-analysis-publish.json` 和备份，应先检查其中路径与原报表，不能盲删标记后宣称成功。

## 6. MPI 与 hybrid

安装 MPI 后，用 `--enable-mpi --enable-mtp` 替换 configure 中的两个 disable 参数并重新构建。
对已准备的共享绝对 case 路径执行（`MPI_CASE` 应指向适合分区的 case，所有 rank 可见）：

```sh
MPI_CASE=/absolute/shared/case
mpiexec --oversubscribe --bind-to none -n 2 ./build/scratch/ns3.44-ub-quick-example --case-path="$MPI_CASE" --mtp-threads=1
# hybrid: same command with --mtp-threads=2
```

各 rank 在 `runlog/protobuf/rank_N/` 写独立流，rank 0 在所有 rank 正常收尾后发布清单，并至多
自动分析一次。无事件 rank 也必须在清单中。Local/MTP 的目录保持平铺。已验证 Linux/Open MPI
4.1.6 的错误退出，包括 worker I/O 失败；其他启动器不能据此直接宣称同样的故障传播保证。
跨线程/跨 rank 不新增全局事件排序；并发任务的旧 Packet UID 也可能受宿主线程顺序影响。

## 7. 版本与验收

使用主仓库提交固定的 gitlink，不要任意混配 tools 分支。历史兼容冻结的主实现是 `6fb2b5537`，
配套工具为 `09a382bdccfeaebeae07acd8e5cc44363a82f9d8`；最终文档交付的精确配对记录在
[实施与验收索引](implementation/protobuf-trace.md)。唯一可编辑 wire schema 是
`src/unified-bus/proto/ub-trace.proto`。生成的 C++/Python bindings 不进入源码版本控制；
随归档分发的 descriptor 和冻结测试 contract 是必要产物。

[验收映射](protobuf-trace-acceptance.md)逐项对应 R01–R18，保留已知失败和未重跑项，
不将更广泛的 Clos DAG canonical 差异或缺失 pcap 测试输入标为通过。
