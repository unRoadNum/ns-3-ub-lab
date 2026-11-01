# 数值 trace 格式与 schema 演进调研

调研日期：2026-10-30。设计边界更新：2026-11-01。用户已选择可选 Protobuf trace 方向，第一版保留当前 trace 方法；没有 Protobuf 的环境仍能使用旧方式。**当前分支是唯一实现与性能基线，其他分支的实验不纳入本次设计。** 新版工具读取当前正式支持的历史 trace，旧工具遇到不支持的新格式可以明确报错。用户已确认整体架构；正式规格位于 `.scratch/protobuf-trace/design.md`，配套 `format-contract.md`、`validation.md` 和 `tickets.md`，访谈归档为 `interview-notes.md`。已拆分 12 张本地任务，尚未开始实现或新性能实验。

协作方式更新：用户要求常规工程细节由代理自行收口，仅在有必要的产品或架构取舍时再提问。下文调研过程中的接口、命名、字段和具体机制“待确认/待设计”是当时的工程待办；现已由正式规格收口或分配验证票据，不再逐项访谈。`.scratch/protobuf-trace/architecture-review.md` 已获用户整体确认。

已确认的分析方式：运行时只写选中的格式，需要人工查看时按需还原原有 CSV；常规任务与吞吐统计直接读取 Protobuf，不生成完整原始 CSV 中间文件，统计口径和 CSV 报表保持现状。迁移只改变存储表示，不增加或删减采集信息。

已确认导出范围：首版支持指定 trace 文件、时间范围和最大导出记录数，也可不加筛选完整导出。筛选只作用于离线可读视图，具体参数语义待细化。

已确认局部导出检查范围：显式选择一个或几个文件时，只检查选中文件与匹配的 schema，不要求未选文件或完整运行清单。每个选中文件仍须通过版本、schema、结构与结束标记检查；时间/条数筛选后继续检查其余部分。输出只说明选中文件的检查和导出范围，不声称整个 case 完整。任一所选文件失败则本次普通导出不发布，截断输入仍需显式恢复；普通整套分析及整套导出的清单与整套输入检查保持。CLI、schema 定位及输出状态形式待确认。

已确认导出位置与基本布局：通过必填 `--output-dir` 显式指定独立目录，不采用固定 case 内默认路径；整套和显式文件导出使用同一规则。保留原文件基名，将 `.pbtrace` 改为 `.csv`；本地单进程平铺，MPI 保留 `rank_0/` 等子目录，不自动合并分片。导出视图与原始 trace 分开存放。映射重名及其余 CLI 参数待确认，恢复结果的额外命名见下文。

已确认重复导出策略：新增 CSV 导出第一版要求目标目录不存在或为空，非空则在导出前报错并提示另选目录。不追加、不提供导出覆盖选项、不自动清空目录，使每个目录对应一次命令的结果。重复导出需换目录或由用户处理旧结果；既有统计命令覆盖选项不变。先准备、检查通过后再发布的边界保持，目录发布方式见下文，并发目标冲突处理待细化。

已确认导出发布方式：普通和显式恢复导出都在目标旁的同文件系统临时目录准备全部 CSV 与 `export-info.json`，所需输入检查及输出写入、flush、close 成功后，整体重命名到目标目录，不逐文件发布。预期的 partial 恢复结果可以发布，无法解码或准备失败则不发布。目标须不存在或为空；空目录处理、发布竞争、临时清理和精确错误路径待细化，并需验证支持的文件系统。此选择不增加 fsync、断电持久化或跨文件系统事务保证。

已确认导出说明：目录根部保存 `export-info.json`，与 CSV 一起准备和发布，记录来源、筛选条件、导出条数、检查范围及恢复状态/停止原因。普通完整、筛选及恢复导出均带说明，区分输出覆盖范围与输入验证状态。CSV 保持原有表头和数据行，不加说明行或业务列；迁移结果需携带 JSON 才能保留上下文。它不代替原始 manifest，也不证明未检查的整套输入完整。精确字段、状态值和说明版本待细化。

已确认恢复结果命名：未正常结束的 trace 恢复出的结构完整前缀使用 `.partial.csv`，保留基名和 rank 子目录，并在 `export-info.json` 中记录输入状态与停止原因。正常文件只做时间、条数或文件筛选仍用 `.csv`；恢复入口实际验证文件正常结束时也用 `.csv`。后缀只作可读提示，不代替说明或正式输入检查，也不保证旧脚本会自动排除这类文件。

已确认多文件恢复失败边界：任一选中文件因不支持版本、缺失/不匹配 schema 或无法识别文件头等原因而无法解码，整条恢复命令报错，不发布本次任何结果，也不跳过它后保留其他输出；可明确缩小文件范围重跑。受支持结构中的可识别记录截断或结构错误仍允许恢复前缀并输出 `.partial.csv`，不属于上述失败。不绕过解码前置条件，具体错误分类、退出码和输出 I/O 故障处理待细化。

设计推进约束已满足：用户已就脚本位置、代码结构和整体架构达成共识，并同意产出 spec 和 tickets。当前文档保存研究依据与已选方向，精确工程合同和实施顺序见正式规格；本次不进入实现。

已确认 Python 位置与布局：新增读取、导出、恢复代码继续放在工具子模块的 `scratch/ns-3-ub-tools/trace_analysis/`，通过 `ub_tools.py trace` 提供入口，与既有统计共享读取逻辑。新增 `records.py`、`reader.py`、`legacy_reader.py`、`protobuf_reader.py`、`export_trace.py`，分别负责共用记录、格式分派、旧格式读取、新格式读取、筛选与导出；保留并适配 `api.py`、`task_statistics.py`、`cal_throughput.py`、`parse_trace.py`。恢复复用同一读取器。

已确认首版提供公开 Python 读取 API 和示例，并维护接口兼容性。自定义分析脚本与 CLI、现有统计共用读取层，版本检查与解码由读取层处理，不要求调用方操作 Protobuf 消息类型。记录采用统一对象加字段字典，流归属元数据与事件字段分开；CSV 与 Protobuf 提供相同记录形式，沿用字段名，保留数值、标签、数组、缺失值及原有时间精度和单位。

已确认读取采用边读边检查，不默认完整预扫描后再重读。版本与 schema 在业务记录前检查；Protobuf 文件读到末尾并通过结构与结束标记检查后，才确认正常收尾，正式统计在输入检查通过后输出。提前停止标为“未检查完”，关闭读取器不隐式扫描剩余数据。旧 CSV / 文本保留原有读取行为，EOF 不能证明正常收尾。

已确认提供显式 `validate_remaining()` 方法，从当前位置继续检查到末尾并返回状态，不重读前面记录，也不向分析代码交付剩余记录。正常完整遍历已自动执行检查；该方法不会补齐部分分析的计算，文件完成状态与分析覆盖范围分别表达。

已确认普通 Python 读取失败通过明确异常通知调用方，CLI 显示出错文件与原因并按失败退出。不支持的版本、schema 不匹配、结构错误和缺少结束标记不能被伪装为正常迭代结束。主动提前停止不作为损坏错误，恢复仍需显式启用。具体接口、状态与异常类型和命令语法待确认。

已确认恢复读取提供独立公开入口（示意为 `open_recovery_trace`），不在普通读取入口上增加恢复开关；内部共用同一解码器和版本检查。恢复仅返回结构完整前缀及不完整状态/停止原因，不跳过损坏区，也不绕过版本和 schema 要求。

已确认统计和普通导出以整条命令作为结果发布边界：先在临时位置准备，本次所需输入全部检查通过且结果准备成功后再发布；读取或准备失败不发布本次正式结果，也不覆盖已有报表。发布阶段自身的 I/O 故障或崩溃处理仍待设计，不宣称多个文件替换天然具有原子性。

已确认 C++ 职责与布局：在现有 unified-bus 模块的 `src/unified-bus/model/trace/` 集中放置 `ub-trace-records`、`ub-trace-recorder`、`ub-trace-csv`、`ub-trace-protobuf`、`ub-trace-writer` 对应记录类型、统一入口、两种编码和共用缓冲写入。schema 放在 `src/unified-bus/proto/ub-trace.proto`，生成代码与 descriptor 放在构建目录。新路径在拼 CSV 字符串之前分流，Protobuf 依赖隔离在其实现内。用户已选择提交时同步编码、writer 只缓冲编码后的字节，返回后可释放原记录，仍按缓冲额度批量写文件；具体接口、并发和收尾细节待确认。

已确认 C++ 持有关系：`UbUtils` 持有每个进程本次仿真的独立 recorder，沿用现有初始化、回调和收尾接入点作薄转发；实际编码、缓冲和文件状态迁入新模块。收尾清理本次状态，recorder 可独立创建供测试使用，首版不把 recorder 引用逐层传入所有协议对象。

已确认配置传递：由 UbUtils 读取现有配置，初始化时一次向 recorder 显式传入输出目录、选定格式、缓冲额度和文件数量限制，配置对象暂称 `TraceConfig`。recorder 和 writer 不自行读取 GlobalValue 获取这些配置，独立测试可直接提供路径和额度。现有采集开关语义不变；配置字段、声明位置及具体初始化接口待汇总。

已确认 C++ 采集接口采用先取得流句柄、再提交具名记录的形式。按 trace 类型及已有节点/端口等归属字段取得目标，由 recorder 管理具体文件路径和格式，调用点可缓存句柄，通过 `Record(handle, record)` 提交；句柄不意味着文件一直打开。没有句柄保存位置的现有回调可通过 UbUtils 薄转发解析结构化键，不承诺消除所有查找。句柄携带记录类别约束，误将任务记录传给端口流等错误在编译时拒绝；这套约束不依赖 Protobuf，两种格式共用。运行时仍需检查句柄归属和有效性，接口精确名称与失效机制仍待细化。

已确认正常结束标记只在显式最终收尾时写入：`UbUtils` 生成最后一批收尾记录后调用 recorder 的 `Finalize()`（名称暂定），写完缓冲和结束标记，再关闭文件。普通刷盘、临时关文件、析构及异常清理不自动补结束标记。正常运行仍允许并发记录，但最终收尾要求调用方先停止新事件、等待所有提交完成，再产生最后收尾记录并独占 Finalize；不允许记录或获取新流与 Finalize 并发。首版不增加 recorder 接管并发停写的机制。成功完成后允许顺序重复 Finalize，直接返回，不再操作文件或产生收尾记录；首次失败仍保持失败，不能通过再次调用改记成功或自动补结束标记。具体错误类型、未初始化清理及生命周期接入仍待细化。

已确认 C++ I/O 错误责任边界：recorder/writer 返回明确错误并进入失败状态，由 UbUtils/runner 报错、终止本次运行，底层不直接决定进程退出。目录创建、打开、写入、flush、close 失败不可忽略或改记成功，不发布完成清单。UbUtils 薄转发可靠检查结果，无需把错误处理逐层传入所有协议对象；独立模块可直接验证失败状态，MPI 终止策略归接入层。返回类型、并发失败处理、MTP/MPI 通知与终止机制及失败清理仍待细化。

已确认失败缓冲策略：recorder 因 I/O 错误失败后，不再主动刷出剩余应用层缓冲，也不抢救其他文件的这类缓冲。安全释放资源时丢弃未提交数据并尽力关闭文件，不补结束标记或成功清单；未提交记录会丢失，已落盘前缀可按恢复规则检查。标准流关闭可能涉及自身缓冲写出，不承诺清理绝对零 I/O；不得销毁在途提交引用的状态，急停不保证清理完成。

已确认运行中 I/O 错误快速失败退出：单进程按失败退出，MPI 下由上层触发本次仿真作业失败退出，不等待正常 Finalize，不发布成功清单或启动普通自动分析，不保证完成全部资源清理或抢救缓冲。底层只报告错误，正常收尾与全 rank 成功后分析规则保持。处理函数由现有 `ub-case-runner.cc` 提供，在 trace 使用前注册给 UbUtils；UbUtils 检查底层返回后调用，注册/薄转发留在现有 `ub-utils.h/.cc`，不新增专门源文件。真实退出机制和准备/收尾阶段错误路径由工程设计细化。

退出路径调研：本地 `ProbeMpiWorld` 在多 MTP 线程时请求 `MPI_THREAD_SERIALIZED`，hybrid 主循环存在 MPI 集体通信。官方线程规则要求 SERIALIZED 下同一时刻至多一个线程调用 MPI，因此不能直接假定工作线程里的 MPI 失败退出调用安全。`MPI_Abort` 文档将其描述为尽力终止 communicator 进程组；不能据此承诺任意错误现场都能完整清理或及时退出。设计推论是：具体调用线程、通知路径及启动器行为需验证；已选快速失败退出不自动提高线程支持要求。现有 runner 已识别四种运行模式，UbUtils 尚无 trace 失败处理注册接口；已选 runner 提供并注册的依赖方向，具体机制尚未实现或验证。[Open MPI 线程规则](https://docs.open-mpi.org/en/main/man-openmpi/man3/MPI_Init_thread.3.html)、[MPI_Abort](https://docs.open-mpi.org/en/main/man-openmpi/man3/MPI_Abort.3.html)。

已确认中断处理：第一版提供显式恢复模式。普通分析报告 trace 未正常写完，恢复模式可导出通过结构检查的完整数据前缀并明确标记“不完整”，供排错查看；不将其作为完整统计结果。用户已选择只检查长度、结构与正常结束标记，不计算 trace 内容校验值；这不保证发现仍可正常解码的字段内容损坏。具体布局和不完整状态的交付方式仍待设计。

已确认压缩范围：第一版不增加 Protobuf 编码之外的额外压缩，不新增压缩库依赖，先测编码与写入路径变化本身的收益。后续是否加入压缩由实际测量决定；现有历史 `.csv.gz` / `.tr.gz` 的读取支持保留。

已确认的首版范围：全部现有结构化原始 trace，含 `runlog/` 之外的结构化事件文件；普通文本日志、统计报表和原有采集条件保持不变。

已确认消息与文件的对应方式：每类 trace 定义独立 Protobuf 记录消息，文件头声明类型，文件内直接写该消息，不逐条套通用 Event/oneof 外壳。沿用现有按类别、节点和端口的文件划分；Port Tx / Port Rx 等原有事件值仍保留在记录中，具体类型标识和记录分界待设计。

已确认输出布局：新格式的所有原始 trace 集中到 case 的 `runlog/protobuf/`，沿用现有基名并使用 `.pbtrace` 后缀，共享快照为同目录的 `schema.pb`。当前在 output 下的两类重路由原始事件也集中到这里。CSV 模式、普通日志、canonical 输出和统计报表仍沿用各自旧路径；输入发现细节和 MPI 协调待细化。

已确认新运行的清理范围：先通过配置与格式能力检查，再沿用 runlog 删除重建，并额外定点清理 `output/reliable_rerouting.csv`、`output/reliable_rerouting_occupancy_events.csv`，两种格式均适用。统计报表、汇总文件、canonical 输出及其他文件保留，不清空整个 output；离线分析不执行这种清理。MPI 协调和准备失败传播仍待设计，当前未执行清理。

已确认首版 MPI 新格式要求所有 rank 共享结果目录：rank 0 统一准备目录、清理旧 trace 并写共享 schema，其他进程确认准备成功后才开始写，准备失败时统一停止。各进程仍分别编码、写自己负责的记录文件；首版不增加独立本地目录和事后收集流程。共享目录验证、跨 rank 配置/schema 一致性和收尾分析协调的具体机制待设计。

已确认 MPI 文件隔离：各 rank 的原始文件分别放在 `runlog/protobuf/rank_0/`、`rank_1/` 等子目录，内部沿用已有基名及流划分，根目录只保留一份共享 `schema.pb`；分析器读取各 rank 分片。单进程仍用平铺布局，旧 CSV 路径不变。具体文件头归属、lifecycle 原有后缀处理及跨分片导出/统计细节待明确。

已确认 MPI 自动分析：沿用现有开关，开启时在所有 rank 成功收尾后只由 rank 0 启动一次整套分析，读取全部 rank 分片并输出一套统计报表；任一 rank 收尾失败就不启动普通完整分析。关闭开关时只采集，之后可手动分析；恢复仍需显式请求。全体收尾状态需在 communicator 释放前确认，具体调用位置与失败退出传播待明确。

已确认增加运行级文件清单：正常收尾时记录参与的 rank 和应有的 trace 文件，包括无事件 rank 的表达，供离线分析发现整份文件或 rank 分片缺失。由已有流/文件状态生成，MPI 下汇集后由 rank 0 写出，不逐事件更新。普通整套新格式分析须核对清单和文件集合，并检查各文件；缺失清单或所列文件不能当作完整 case。单文件 API 只证明该文件，显式恢复不要求或补造成功清单，旧 CSV/.tr 不新增此要求。清单不引入 payload 校验值，不证明任务完成或介质持久化，成本随文件数量增长并计入验收。具体字段、schema 快照标识及部分导出规则待确认。

已确认清单外文件处理：普通整套 Protobuf 分析发现未列入清单的 `.pbtrace` 就报错并列明路径，不自动并入或提示后忽略；所列文件缺失仍报错。说明文档、导出 CSV、清单临时文件等不因未列入原始 trace 清单而报错，不自动删除或修复输入。单文件 API 保留只验证该文件的边界，精确目录枚举范围待细化；显式局部导出按前述选中文件范围检查。

已确认第一版不增加独立 run_id：不生成、分发或写入每次运行标识。保留文件集合、版本、schema、结构和结束标记检查，接受无法可靠识别另一轮格式相同且结构正常的同名文件被误替换的限制。schema 快照标识继续保留用于字段定义匹配，不代表文件来自同一次执行。

已确认清单编码与位置：使用 JSON，保存为 `runlog/protobuf/manifest.json`，与 `schema.pb` 并列，方便直接检查 rank 和文件列表。Python 可用标准库读取；业务记录仍用 Protobuf。清单仅在正常收尾时生成一次，成本随文件数量增长。当前 C++ 固定 JSON 元数据输出不是通用 JSON 转义实现，新写出路径需正确处理字符串转义。清单精确字段待设计，当前未创建实现或输出文件。

已确认清单版本归属：清单公开结构和整套完整性规则纳入已有 container 版本，不另设 manifest 版本。修改这些约定时升级 container，即使单个 `.pbtrace` 字节布局未变；每次运行的 rank、文件名、文件数量等值变化不升级格式版本。首版仍为 schema=1、container=1，读取器继续维护明确验证的版本组合。此选择减少版本维度，但将清单演进与容器版本关联；清单和文件头的精确版本字段及一致性检查待细化。

已确认清单发布：所有参与进程的 trace 成功收尾并汇总文件信息后，先写同目录临时文件，检查写入、flush 和 close 成功，再重命名为正式 `manifest.json`。发布成功后才报告整套 trace 收尾成功并允许普通自动分析；任一步失败须报错，临时文件不充当正式清单。正式文件仍需内容、版本和文件集合检查；此规则不构成跨文件事务，也不增加 fsync 或断电持久化保证。临时文件名、失败清理和 MPI 结果传播待完整生命周期细化。

已确认 case 级格式选择：一种原始来源时自动识别，两种格式原始 trace 并存时报歧义并要求显式指定，整次分析只读选中的一套，不跨格式补缺或合并。统计报表、traffic.csv 和普通日志不参与这个判断，标准 runner 可直接传入本次格式。新格式错误不触发旧格式回退，历史 CSV/.tr/gzip 内部优先级保持；参数名称和空/缺失输入的具体判定待汇总。

已确认磁盘容器首版采用文件头、逐条带长度的 Protobuf 记录、显式结束信息，不再增加外层批次数据块。内存仍有按字节额度限制的缓冲并批量写盘，恢复以完整记录的连续前缀为单位；长度与结束信息的具体编码仍待设计。

已确认的依赖边界：Protobuf 在编译时可选；未安装它的环境仍可构建并运行旧 trace。第一版不要求启用 Protobuf 的同一二进制在缺少其运行库的另一环境中启动。不支持 Protobuf 的构建遇到显式请求新格式时，在仿真开始前明确报错，提示切换旧格式或重新构建，不自动回退。参见 [ADR 0033](../adr/0033-add-optional-protobuf-trace-output.md)。

已确认启用策略：Protobuf 构建能力初次配置默认关闭，必须显式开启；关闭时本功能不查找/链接 Protobuf 或生成相关代码与快照，开启后依赖缺失或不配套则配置失败。即使构建包含新能力，运行仍默认旧 CSV，显式选择后才写新格式。具体选项与参数名称待确认。

构建依赖使用环境中已安装或指定路径的 Protobuf，构建时生成代码并检查 `protoc` 与 C++ 库配套；默认不自动下载依赖，支持版本范围需要明确并验证。

已确认 C++ 写入端采用 `libprotobuf-lite` 及对应生成模式，依靠具名字段访问和序列化；快照写出使用构建时嵌入的字节，不需要 C++ 运行时反射。Python 分析方案保持已确认的 protobuf 包加归档 descriptor。此选择针对 C++ 库体积，不代表已证实编码更快或 trace 更小。

Python 分析端同样按需依赖 protobuf 包：旧 CSV/文本 trace 的读取不需要它；读取新格式或导出其 CSV 视图时才要求安装，缺少时明确提示。

已确认版本可追溯要求：Protobuf trace 输出随附实际使用的 schema 快照及版本信息，与仿真结果一起归档；快照保留结构解释依据，历史统计语义仍由分析工具维护。每次仿真共享一份快照，各 trace 文件记录对应 schema 标识，避免逐文件重复内嵌；归档或迁移结果时须带上匹配的快照。

已确认 schema 来源：`.proto` 唯一源定义由仿真主仓库维护，与生产者一起审查，从同一份定义生成代码和快照。第一版不独立发布 schema 包，也不在分析工具中手工复制维护字段定义。Python 读取端已选择根据结果目录的 schema 快照动态解码，继续由工具维护版本检查、历史统计语义和 CSV 还原规则；分析环境不要求 `protoc` 或同版仿真源码。

已确认快照随程序的交付方式：构建时从 `.proto` 自动生成并嵌入启用 Protobuf 的程序/模块库，启用新格式时向 `runlog/protobuf/schema.pb` 写出共享的一份，MPI 下由 rank 0 统一写出。部署程序不另带 descriptor 文件；仿真时不读取源码 `.proto` 或调用 `protoc`。生成消息与快照必须同源，生成物留在构建目录。嵌入脚本已选择模块内 CMake 脚本，见下文；标识算法及准备状态同步细节仍待确认。

已确认版本组织：字段定义版本与文件容器版本分别管理，各用独立递增整数，首版为 schema=1、container=1。字段定义或解释约定的对外变更升级 schema，文件组织、记录分界或结束规则变更升级容器；两者都变则分别升级。仅新增字段不要求升级未变化的容器版本；修改注释、同契约重新构建或仅 Protobuf 库版本变化不升级格式版本。实际 schema 快照标识和 Protobuf 库版本另行区分。第一版只读取明确验证支持的 schema / 容器版本组合，未支持的版本明确报错并提示升级工具，不因快照可解码就继续分析。新 schema 发布时同步更新工具支持，并保留正式历史版本的读取能力；具体支持列表和容器布局仍待设计。

已确认历史回归样本位置：工具子模块的 `scratch/ns-3-ub-tools/trace_analysis/testdata/protobuf/`，按 schema / 容器版本组合保留少量 trace、匹配快照、预期 CSV/相关统计结果与来源说明。历史输入固定保留，不在每次测试时由当前写入器重新生成；读取器兼容检查无需构建历史模拟器。快照仅作历史测试输入，主仓库的 `.proto` 仍是唯一权威定义。具体样本和生成流程待格式细节确定后设计。

已确认嵌入辅助脚本使用主仓库模块内的 `src/unified-bus/cmake/embed-trace-schema.cmake`，由现有模块构建文件在启用 Protobuf 时调用。它将 protoc 已生成的 descriptor 原始字节转成构建目录里的 C++ 字节数组资源，不承担 schema 解析。仓库最低 CMake 版本所对应的 3.13 文档已提供二进制十六进制读取和脚本执行模式，支持这类转换；具体实现尚未编写或验证。未选择的替代方案是模块内 Python 标准库脚本；本仓库构建已经要求 Python，不能把该替代方案说成新增解释器依赖。两者都无需 Python protobuf 包或分析工具子模块。[CMake 3.13 file 文档](https://cmake.org/cmake/help/v3.13/command/file.html)、[CMake 3.13 脚本模式](https://cmake.org/cmake/help/v3.13/manual/cmake.1.html)。

## 结论

用户已选择 **Protobuf 的声明式 schema**方向，具体文件容器仍待设计，以**当前分支现有 trace 方法**作为性能参照。对照应保持事件覆盖和字段语义一致。Protobuf 的主要吸引力是字段定义、跨语言工具和演进规则，并非已经证明它在本项目写入最快。

“字段在代码中固定下来”本身不是问题：高频 trace 的字段通常应在编译期确定。要改善的是：字段号、字段顺序、字段类型和枚举由人维护多份，或通过裸数字与位置参数传递，编译器无法发现错位。独立 schema、生成的具名接口、兼容规则和跨版本样本可以解决这些问题；没有必要让热路径每次读取 YAML/JSON。

若普通 Protobuf 的对象构建和编码成本超出预算，可进一步评估 Perfetto 的 **ProtoZero**：它仍使用 `.proto`，但采用面向 trace 的直接写入生成器。采用 Protobuf schema、采用 `libprotobuf`、采用完整 Perfetto SDK，是三个可以分别选择的决定。[ProtoZero 设计](https://perfetto.dev/docs/design-docs/protozero)

## 当前分支基线

- 当前正式探索起点为 `c7f3253ed3f26232702ab40f7991d5879a3794d0`，主路径为带固定表头的 CSV trace。
- 当前 writer 已有缓冲、按内部缓冲额度写出和文件管理；Protobuf 容器的结构检查与完成标记尚待独立设计，首版已选择不计算内容校验值。
- 用户已明确本次只改变存储表示，不改变现有 trace 记录的事件和字段；逐包端口比较仅是可读性需求的例子，不构成新的采集或比较功能范围。格式转换应完整保留已有证据，并提供可读视图和分析入口。
- 其他分支实验的私有格式、代码和测量不作为本次方案的依赖或对照。

本地资料：[当前 trace writer](../../src/unified-bus/model/ub-utils.cc)、[当前输出格式](../trace-runlog-format.md)、[领域定义](../../CONTEXT.md)、[trace 语义](../../.agents/skills/openusim-references/trace-observability.md)、[ADR 0020](../adr/0020-use-owner-local-explicit-resource-lifecycles.md)。其中 `Trace schema metadata` 已要求从模拟器相同定义产生，避免解析器独立维护语义表；trace 不应成为协议正确性账本。优化指标是宿主机执行/解析成本，不是模拟网络吞吐能力。

## 方案比较

下表“适配判断”为针对本仓库的工程判断；性能均待本地测量。

| 方案 | C++ 写入与 Python 读取 | schema 与版本 | 适配判断 |
| --- | --- | --- | --- |
| Protobuf | `protoc` 生成 C++ 代码与 descriptor；Python 从快照解码；可复用 message 与输出 buffer，按有界块写入 | 字段号稳定；增加字段可兼容；删除需保留编号；容器另定义 | 已选择：通用生态、类型接口、维护成本较可控 |
| Protobuf schema + ProtoZero | 生成直接编码接口；离线可继续使用 protobuf wire decoder | 沿用 protobuf wire 规则，但须核对所选生成器支持的 schema 子集 | 普通 Protobuf 热路径不达标时的重点后备 |
| FlatBuffers | C++ builder 建 buffer；读取通过生成的 accessor；Python 支持 scalar vector 的 NumPy 访问 | `table` 可按规则增加字段；`struct` 布局不可演进 | 随机访问、批量向量读取需求强时再提高优先级 |
| CTF + barectf | YAML 生成 C writer 与 metadata；Babeltrace 2 提供 Python 接口 | 每个 trace 带类型描述；分析语义仍需应用约定 | 适合采用现成 tracing 生态，但需接入平台输出与现有分析链 |
| 自定义紧凑二进制 + schema 生成 | 自行生成具名 writer、metadata 与 reader/schema 接口 | 演进、跳过未知记录、完整性均自行设计 | 调研备选，长期维护和验证责任最大；当前未选择 |

依据：[Protobuf 语言指南](https://protobuf.dev/programming-guides/proto3/)、[ProtoZero](https://perfetto.dev/docs/design-docs/protozero)、[FlatBuffers C++](https://flatbuffers.dev/languages/cpp/)、[FlatBuffers Python](https://flatbuffers.dev/languages/python/)、[FlatBuffers 演进](https://flatbuffers.dev/evolution/)、[barectf 入门源码](https://github.com/efficios/barectf/blob/stable-3.1/docs/modules/ROOT/pages/getting-started.adoc)、[Babeltrace 2](https://github.com/efficios/babeltrace/blob/master/README.adoc)。

### Protobuf 的版本控制需要分开理解

1. **schema 的 Git 历史**：`.proto` 作为可审查源文件进入 Git；编号一经发布不改、不复用。删除字段保留 `reserved` 编号和名称；新字段使用新编号。改变单位或意义时新增字段，不在原编号上悄悄把 ps 改成 ns。前两项是官方兼容规则，单位规则是本项目应增加的语义约束。[更新消息类型](https://protobuf.dev/programming-guides/proto3/#updating)
2. **数据文件兼容**：二进制消息可跳过未知字段；这允许旧 reader 读取认识的部分，却不保证旧统计逻辑理解新事件。若新事件影响完整性或统计含义，必须明确报告不支持，不能静默忽略并宣称结果完整。需要表达空值的字段使用显式 presence，例如 proto3 `optional`；默认隐式 presence 会把“未提供”与数值零混同。[未知字段](https://protobuf.dev/programming-guides/proto3/#unknowns)、[presence 说明](https://protobuf.dev/programming-guides/field_presence/)
3. **工具链版本**：官方 C++ 规则要求 generated code 与 protobuf runtime 版本精确匹配，且不保证跨版本 ABI 稳定。因此应锁定 `protoc`、生成代码和 C++ runtime，升级时一起重生成/重构建。Python 有自己的兼容窗口，不能把它套到 C++。这与“旧文件仍可读”是不同问题。[运行时版本保证](https://protobuf.dev/support/cross-version-runtime-guarantee/)
4. **文件容器版本**：用户已确认它与字段定义版本分开，二者各用独立递增整数，从 1 开始。魔数、记录分界、结束语义及未来可能引入的压缩属于容器设计范畴；首版不设外层批次数据块，只做结构与完成检查，不增加内容校验值或额外压缩。仅新增字段不要求更新未变化的容器版本；修改注释、同契约重编译和仅工具链版本变化不升级格式版本。schema hash 用来识别和追溯实际快照，不应要求历史文件的 schema hash 必须等于当前源码的 hash；它也不能替代分析工具的版本支持判断。已选择只接受明确验证支持的版本组合，不支持则报错。

按已确认边界，保留历史格式 reader，以版本分派到相应 adapter。`reserved` 只防止编号被复用，不会自动保留已删除字段的分析能力；历史分析仍需要的字段应保留 deprecated 定义或版本专用 reader/schema。旧文件中缺失的新字段表示“没有采集”，不能伪填为测得的零；依赖它的指标应报告不可计算。兼容验收要检查历史指标一致，而不止检查消息解析成功。

建议同一次提交协调 schema、生成规则、decoder 的相应语义和旧样本测试，涉及工具子模块时更新其固定 revision。已确认主仓库管理唯一 schema 源定义，Python 端读取随结果归档的 descriptor 快照；无需向工具子模块同步项目生成的 Python 绑定，但语义适配与版本支持仍需协调。

Python 读取端可以从 descriptor 建立消息类型：官方 `message_factory.GetMessages` 接收文件描述并解析依赖，`GetMessageClass` 可复用已创建的类型。用户已选择把输出快照作为读取来源，每个 schema 加载、缓存类型一次；这样不必在两个仓库之间分发每次生成的 Python 绑定，但仍须维护版本检查、统计和 CSV 还原适配。官方动态消息接口面向可信 descriptor，本项目用途是读取自身仿真输出；不能据此承诺任意来源、任意版本 schema 都受支持。读取端依赖受支持的 Python protobuf runtime，具体性能需验证。[官方消息工厂实现](https://github.com/protocolbuffers/protobuf/blob/main/python/google/protobuf/message_factory.py)、[Python 生成代码指南](https://protobuf.dev/reference/python/python-generated/)

### 编码与落盘是两层

Protobuf 只定义字段如何编码，不自动给连续多条 message 加边界；官方建议每条前置长度。整场仿真不应累积为一个巨大 message；可以把有界小块作为持久化单位。[多消息流与大数据集](https://protobuf.dev/programming-guides/techniques/)

容器形态草图如下（按已确认的共享 schema、无外层批次块、不加内容校验更新，具体字节布局尚未定）：

```text
run-level metadata: shared schema snapshot + completed-run file inventory
file header: magic / schema version / container version / schema identity / record type / stream identity
repeated record: length / typed protobuf message
normal-close footer: completed marker / other final metadata to be specified
```

用户已选择逐记录编码、磁盘不再套外层批次块，内存仍缓冲编码字节。标准 wire format 提供 varint、固定宽度数字和 packed repeated 标量，各自适用范围不同。具体字段编码仍需按当前记录核对；时间差分或字符串字典不由采用 Protobuf 自动引入，也不是已确认的首版能力。[Protobuf 编码](https://protobuf.dev/programming-guides/encoding/)

结束标记、损坏处理、截断恢复、最大记录长度、未知必需特性处理以及计数验证属于容器设计。用户已明确选择第一版只检查长度、结构和正常结束标记，不计算 CRC 或其他 trace payload 内容校验值。显式恢复仅导出结构完整的前缀并标注 partial，在第一处可检测的结构错误或截断停止，不跨过损坏区拼接，也不承诺发现结构仍合法的字段内容损坏。普通分析不将未完成 trace 作为完整统计结果。恢复仍要求受支持版本和匹配的 schema，不承诺找回未写出的内存缓冲。具体结构和状态交付方式仍待设计，新增机制成本需计入性能对照。记录正常收尾不等于所有模拟任务完成。已选择每次仿真共享 schema 快照并与 trace 一起归档；只有 hash、却找不到 schema 的文件，不具备独立可解码性。

具名生成接口减少位置错位，例如 `event.set_port_id(...)`；但编译器仍不能识别把逻辑上错误的 port id 传给正确 setter。字段取值来源和统计意义仍需验证。若把业务 payload 塞进 `bytes` 并自行定义内容，只是给旧私有协议套了一层 protobuf，核心演进问题仍在。

Protobuf 序列化不是 canonical；即使启用 deterministic，跨库/构建版本也不能承诺相同二进制字节。回归应比较解码记录、字段/空值/顺序以及约定的 CSV 与 summary，而不是要求不同版本 protobuf 文件 SHA256 一致。离线对某个既有文件计算 hash 可用于归档比对或实验溯源，这不属于首版 writer 的必需工作，也不能证明计算 hash 前文件未损坏。[官方非规范序列化说明](https://protobuf.dev/programming-guides/serialization-not-canonical/)

### C++ 轻量运行库补充调研（2026-11-01，用户已选择 Lite）

官方 C++ 文档说明，`.proto` 的 `option optimize_for = LITE_RUNTIME` 保留快速生成方法，但让消息实现 `MessageLite`，不提供 C++ descriptor 和反射接口，可以链接体积较小的 `libprotobuf-lite`。默认完整运行库也使用快速生成实现；不能把 Lite 等同于更快编码，也不要与以性能换代码体积的 `CODE_SIZE` 模式混淆。[C++ 生成代码指南](https://protobuf.dev/reference/cpp/cpp-generated/)

`protoc` 可以在构建时生成 `FileDescriptorSet`。既然本设计已选择嵌入该快照，写入程序只需输出已有字节，无须在运行时借 C++ 反射重建 descriptor。Python 官方文档同时说明，其生成代码不受 `optimize_for` 选项影响。基于这些能力边界，用户已选择 C++ 写入侧使用 Lite，Python 继续根据归档 descriptor 解码；适配可行性仍需用本项目 schema、选定版本和实际动态读取器做端到端验证。[descriptor 输出](https://protobuf.dev/programming-guides/techniques/)、[Python 生成代码指南](https://protobuf.dev/reference/python/python-generated/)

Lite 的直接取舍是减少 C++ 库体积并放弃运行时反射，不应被列为 trace 文件变小或仿真更快的已验证来源。C++ 生成代码与运行库的严格版本配套要求仍成立，安装包可用性、版本范围、链接方式及测量待落实。[运行时版本保证](https://protobuf.dev/support/cross-version-runtime-guarantee/)

### C++ 热路径不宜只看库名

普通 protobuf 可以用有界批次、复用对象和 buffer，避免每条事件创建临时字符串；Arena 提供按生命周期成批分配/释放的工具，但是否必要取决于消息形状。不能把“所有 message 每次都分配堆内存”当作前提，也不能把启用 Arena 当成性能保证。[C++ Arena 指南](https://protobuf.dev/reference/cpp/arenas/)

ProtoZero 的官方设计强调直接写 protobuf、缩小热路径工作集，并把序列化与解析分开；生成代码不依赖 `libprotobuf` runtime，但代码生成阶段依赖 `protoc`/插件。它省略部分通用库检查与功能，因此正式采用前需验证所选 schema、presence、嵌套、未知字段和错误行为；不能假设普通 protobuf 所有特性无条件可迁移。本仓库实际 wall time、CPU、RSS、bytes/event 尚未测量。[ProtoZero 设计](https://perfetto.dev/docs/design-docs/protozero)

### FlatBuffers：读取方式有吸引力，写入优势尚未成立

FlatBuffers 的 `table` 通过 offset/vtable 访问可选字段，`struct` 则是固定内联布局；后者不提供字段扩展能力。不能一边选择紧凑固定 `struct`，一边期待 `table` 的版本演进能力。[内部布局](https://flatbuffers.dev/internals/)

`table` 新字段应追加，或为全部字段显式指定 ID；旧字段应标记 deprecated，避免删除/重排，默认值也不能随意改变。官方 `flatc --conform` 可检查 schema 演进；多分支并行分配字段时显式 ID 有助于暴露冲突。[演进规则](https://flatbuffers.dev/evolution/)

其 C++ 读取不需要先展开为普通对象，但写入仍需 builder 工作；Python scalar vector 可转 NumPy，不代表逐行混合事件的 Python 统计一定更快。文件仍需要块边界和完整性协议。对于当前连续追加、离线顺序汇总的场景，尚无足够证据把它排在 Protobuf 前。[C++ 使用](https://flatbuffers.dev/languages/cpp/)、[Python 使用](https://flatbuffers.dev/languages/python/)

### Perfetto 与 CTF：格式工具之外还有 tracing 生态

Perfetto 原生文件是一串包在根 `Trace` 中的 `TracePacket`；TrackEvent 提供 slice、counter、flow，配有 UI 和 Trace Processor。应用自定义类型可通过 proto 扩展携带，并交付 descriptor。它适合未来想直接浏览时间线、关联事件或用 SQL 分析的方向；本项目仍需验证模拟时间、整数 ps 精度、同一时刻顺序及完整性要求如何映射。先把现有数值 trace 离线导出到 Perfetto，也是可独立评估的选择。[转换指南](https://perfetto.dev/docs/getting-started/converting)、[TrackEvent](https://perfetto.dev/docs/instrumentation/track-events)、[自定义扩展](https://perfetto.dev/docs/instrumentation/extensions)

CTF 1.8.3 是专门的 trace 格式，其 metadata 描述 event 类型、ID、字段与时钟，数据组织成 stream/packet。barectf 从 YAML 生成 C writer 和匹配 metadata；它通常需要应用提供平台输出适配。Babeltrace 2 有 Python 绑定，能读 CTF。相比继续维护完全私有的 wire format，这是值得了解的标准化替代；但不能把“有 metadata”理解成业务统计自动兼容。[CTF 规范源码](https://github.com/efficios/ctf/blob/master/common-trace-format-specification.md)、[barectf 入门源码](https://github.com/efficios/barectf/blob/stable-3.1/docs/modules/ROOT/pages/getting-started.adoc)、[Babeltrace 2](https://github.com/efficios/babeltrace/blob/master/README.adoc)

LTTng-UST 则是完整采集方案：应用链接 tracing 库，使用 LTTng-tools 控制采集，输出可由 Babeltrace 读取；依赖和运行模型比一个 case 自带的文件 writer 更广。当前目标若只是替换数值记录编码，先评估 barectf 比直接引入完整 LTTng 更贴合。此优先级是本项目的工程判断，不是性能排名。[LTTng-UST 官方源码说明](https://github.com/lttng/lttng-ust/blob/master/README.md)

### 自定义二进制：可以改进，但维护成本要显式计入

作为调研中的备选，可以设计“唯一声明式 schema → 具名 C++ 写入接口 + metadata + Python 解码契约”，采用固定宽度或 varint。固定宽度与 varint 的空间/CPU 取舍取决于数值分布；直接 `write(sizeof(struct))` 会引入 padding、端序和 ABI 依赖，应使用明确的 wire 布局。用户当前已选择 Protobuf，这个备选不是当前实施路线。

生成器只能减少重复劳动，不能自动带来兼容性。仍需定义字段 ID/类型/单位稳定规则，未知事件与新字段的跳过机制，以及不兼容变化的拒绝策略。它的收益必须大到值得长期承担生成器、decoder、文档和兼容样本维护；这也是不能仅凭当前已有手写实现就默认继续采用的原因。

## 后续工程验证

兼容方向、采集范围、可读视图、直接分析、可选依赖、schema 来源和交付、独立版本编号及历史样本策略、CSV 导出和完整性边界均已确认。整体架构及验收方向已获批准，精确接口/格式由工程规格定义，未验证事项明确归入对应任务。相同信息和代表性高 trace 负载下耗时、目录总字节均改善是目标，具体降幅由测量支持；若出现时间与空间冲突或需要改变既有边界，再交用户决策。当前未测量，也未进入实现或实验执行。

后续比较两条主路线，并增加候选 CSV 路径以归因共用 writer 重构影响，按规格验证计划具体化后执行：

1. 当前分支现有 trace，作为基线。
2. 相同事件覆盖与字段语义下的新 Protobuf trace，作为候选。
3. 同一候选实现的 CSV 路径，作为重构控制，不替换原始基线。

如果标准 Protobuf 写入成本不能满足目标，可重新讨论 ProtoZero；不据此预先扩展当前实现范围。

测量应覆盖真实事件形状与 trace 量：写入 CPU/墙钟、完整仿真墙钟、离线汇总时间、RSS、总字节和每事件字节。对照固定事件覆盖和字段语义；记录缓冲、校验及落盘策略的差异，把新机制的成本计入候选整体开销，不能修改当前基线后仍称它为原始基线。格式编码与 I/O 成本需要进一步归因时另做有界测量。需要校验空值与零、现有时间精度、流内事件顺序、所有保留字段/枚举、版本兼容（新版读历史并保持指标一致；旧版读新允许明确拒绝）以及 canonical 输出和 summary 不变；损坏和中断测试随容器合同确定。此处只列后续研究要求，本次没有执行 benchmark、构建或测试。
