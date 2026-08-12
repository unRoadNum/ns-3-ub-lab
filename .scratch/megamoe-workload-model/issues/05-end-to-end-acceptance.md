# 05 — 端到端 case smoke、兼容字段和文档验收

**What to build:** 将生成器、phase DAG、计算资源和硬件估算串成一个可运行的最小 MegaMoE case，并完成接口兼容收口。

**Blocked by:** 02, 03, 04。

**Status:** completed

- [x] 小规模任意-ranks case 可由生成器创建并由 `ub-quick-example` 运行
- [x] traffic CSV 的现有必需字段保持兼容；新增 opType/phase 字段同步更新 reference 文档
- [x] 运行结果能观察 Dispatch、block L1、wave L2、Combine 和 compute queue 行为
- [x] 生成器 README、OpenUSim workload reference 和上下文 glossary 与实现一致
- [x] 运行 focused tests、case smoke 和必要的模块构建，记录命令及结果

验证命令：

- `python3.12 scratch/dsv4-megamoe/test_generate_traffic.py`
- `ninja -C cmake-cache unified-bus-test`
- `./build/utils/ns3.44-test-runner --test-name=unified-bus`
- `python3.12 ./ns3 build -j 4 ub-quick-example`
- `python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=/tmp/dsv4-megamoe-smoke-20260812'`
