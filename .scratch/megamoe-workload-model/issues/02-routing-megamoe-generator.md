# 02 — 重写任意 ranks 的 routing-derived MegaMoE 生成器

**What to build:** 用显式参数生成任意 rank 数量和 expert 数量都可运行的 MegaMoE traffic case，不再复制固定节点模板。

**Blocked by:** 01 — 给生成的计算任务提供正确的执行语义。

**Status:** completed

- [x] CLI 支持 ranks、experts、tokens-per-rank、top-k、token-block-size、seed 和三种 routing distribution
- [x] 支持 `uniform-random`、`power-law`、`lognormal`，拒绝 `balanced`
- [x] 每个 token 的 top-k expert 不重复，专家跨 rank 均匀且确定性分配
- [x] Dispatch/Combine 根据 routing counts 生成 variable-size All-to-All-V 任务
- [x] 生成结果满足 token、expert、字节守恒，并可被现有 case loader 读取
- [x] README 用小例子解释参数、路由和 CSV 字段

验证：`python3.12 scratch/dsv4-megamoe/test_generate_traffic.py`（11 tests passed）。
