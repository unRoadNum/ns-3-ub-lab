# 04 — 接入硬件 roofline 计算时间与利用率/HBM 参数

**What to build:** 使用 950DT/950PR hardware profile 估算 L1/L2/combine 的 COMPUTE 时间，并能反映计算受 TFLOPS 或 HBM 带宽限制。

**Blocked by:** 01, 02 — 需要 COMPUTE 资源语义和生成器的工作量元数据。

**Status:** completed

- [x] 从 `950DT.json` 和 `950PR.json` 读取 BF16 compute 与 HBM 参数
- [x] L1/L2 使用 token-expert pair FLOPs，HBM bytes 使用明确的 activation-only 读写 accounting
- [x] 计算时间遵循 `max(FLOPs/throughput, HBM_bytes/bandwidth)`，支持利用率系数
- [x] profile 缺字段、单位错误和非正值有明确错误
- [x] 覆盖 compute-bound 与 HBM-bound 两类测试，并记录输入 profile provenance

验证：generator roofline tests；`generator.json` 中的 profile、provenance、公式和 bottleneck。
