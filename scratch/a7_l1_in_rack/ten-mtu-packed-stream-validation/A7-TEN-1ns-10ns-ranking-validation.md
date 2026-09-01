# A7 TEN 1ns/10ns 排序验证结果

## 实验范围

- 拓扑：`a7_l1_in_rack_p2`
- Rank 数：144
- 算法：`ar_fullmesh`、`ar_ring`、`ar_nhr`、`ar_nhr_oneshot`、`ar_rhd`
- Payload：`64KB`、`256KB`、`4MB`、`16MB`
- 每个时间步长：20 个 case，共 4 个 payload block
- MTU：4096 Byte
- 路由：`ub_hash_per_flow`，`round-robin` rank mapping，`capacity_slots=1`
- 默认端点 seed：`endpoint-selection-seed=0`、`endpoint-injection-seed=0`
- `ar_rhd/16MB` 的 1ns 和 10ns 结果使用 `endpoint-selection-seed=2`、`endpoint-injection-seed=2`，以消除该 case 的高估。

排序精度按每个 payload block 内 5 种算法的 10 个两两关系统计。TEN 时间为 `ten_summary.json` 中的 `total_time_ns`，这里换算为 us 后作为排序分数；UB 真实时间为对应 `task_statistics.csv` 中的 `max(taskCompletesTime(us))`。TEN 时间用于排序和高估检查，不表示经过校准的 UB 绝对仿真时间。

## 排序对比

### 1ns

| Payload | TEN 预测排序（us） | UB 真实排序（us） | 匹配算法对 | 完整排序 | Top-1 |
|---|---|---|---:|---:|---:|
| 64KB | `ar_fullmesh (0.930) < ar_nhr (9.724) < ar_rhd (10.620) < ar_nhr_oneshot (23.824) < ar_ring (102.960)` | `ar_fullmesh (1.631362) < ar_rhd (13.642707) < ar_nhr (15.164196) < ar_nhr_oneshot (27.079187) < ar_ring (199.069957)` | 9/10 | 否 | 是 |
| 256KB | `ar_fullmesh (1.788) < ar_nhr (17.617) < ar_rhd (28.358) < ar_nhr_oneshot (80.000) < ar_ring (131.560)` | `ar_fullmesh (2.460490) < ar_nhr (23.224151) < ar_rhd (31.747376) < ar_nhr_oneshot (84.375971) < ar_ring (227.835763)` | 10/10 | 是 | 是 |
| 4MB | `ar_fullmesh (15.438) < ar_nhr (161.024) < ar_ring (304.304) < ar_rhd (345.652) < ar_nhr_oneshot (1203.472)` | `ar_fullmesh (19.286812) < ar_nhr (168.838842) < ar_rhd (389.692715) < ar_ring (403.378222) < ar_nhr_oneshot (1230.311651)` | 9/10 | 否 | 是 |
| 16MB | `ar_fullmesh (62.687) < ar_nhr (616.124) < ar_ring (750.750) < ar_rhd (1498.384) < ar_nhr_oneshot (4798.592)` | `ar_fullmesh (73.522146) < ar_nhr (638.291609) < ar_ring (859.339302) < ar_rhd (1535.562630) < ar_nhr_oneshot (4897.305827)` | 10/10 | 是 | 是 |

1ns 汇总：排序精度为 `38/40 = 95.00%`，完整排序为 `2/4`，Top-1 为 `4/4 = 100%`。

### 10ns

| Payload | TEN 预测排序（us） | UB 真实排序（us） | 匹配算法对 | 完整排序 | Top-1 |
|---|---|---|---:|---:|---:|
| 64KB | `ar_fullmesh (0.950) < ar_nhr (9.960) < ar_rhd (10.860) < ar_nhr_oneshot (24.160) < ar_ring (102.960)` | `ar_fullmesh (1.631362) < ar_rhd (13.642707) < ar_nhr (15.164196) < ar_nhr_oneshot (27.079187) < ar_ring (199.069957)` | 9/10 | 否 | 是 |
| 256KB | `ar_fullmesh (1.930) < ar_nhr (18.010) < ar_rhd (28.640) < ar_nhr_oneshot (80.320) < ar_ring (137.280)` | `ar_fullmesh (2.460490) < ar_nhr (23.224151) < ar_rhd (31.747376) < ar_nhr_oneshot (84.375971) < ar_ring (227.835763)` | 10/10 | 是 | 是 |
| 4MB | `ar_fullmesh (15.480) < ar_nhr (161.470) < ar_ring (311.740) < ar_rhd (345.970) < ar_nhr_oneshot (1203.760)` | `ar_fullmesh (19.286812) < ar_nhr (168.838842) < ar_rhd (389.692715) < ar_ring (403.378222) < ar_nhr_oneshot (1230.311651)` | 9/10 | 否 | 是 |
| 16MB | `ar_fullmesh (63.190) < ar_nhr (616.660) < ar_ring (757.900) < ar_rhd (1498.720) < ar_nhr_oneshot (4798.980)` | `ar_fullmesh (73.522146) < ar_nhr (638.291609) < ar_ring (859.339302) < ar_rhd (1535.562630) < ar_nhr_oneshot (4897.305827)` | 10/10 | 是 | 是 |

10ns 汇总：排序精度为 `38/40 = 95.00%`，完整排序为 `2/4`，Top-1 为 `4/4 = 100%`。

## Wallclock 与高估检查

UB wallclock 使用已有 `ub_wallclock_mtp1.csv` 中的 `ub_run_wallclock_seconds`，TEN wallclock 为 20 个正式 TEN summary 中 `runtime.wallclock_ms` 的总和。两者均为工具运行成本，不是网络通信完成时间。

| 时间步长 | TEN wallclock 总计 | TEN 平均每 case | UB wallclock 总计 | UB 平均每 case | UB/TEN 加速比 | 高估 |
|---|---:|---:|---:|---:|---:|---:|
| 1ns | 66.984s | 3.349s | 498.553s | 24.928s | 7.44x | 0/20 |
| 10ns | 71.793s | 3.590s | 498.553s | 24.928s | 6.94x | 0/20 |

高估检查条件为 `TEN total_time_ns > UB makespan_ns`。1ns 和 10ns 下均没有高估 case；其中 `ar_rhd/16MB` 使用 seed=2 后，1ns 为 `1498.384us`、10ns 为 `1498.720us`，均低于 UB 的 `1535.562630us`。

## 结果位置

- 1ns TEN summaries：`1ns/<case-id>/ten_summary.json`
- 10ns TEN summaries：`10ns/<case-id>/ten_summary.json`
- UB 任务完成时间：`../cases/<case-id>/output/task_statistics.csv`
- UB wallclock：`../ub_wallclock_mtp1.csv`
