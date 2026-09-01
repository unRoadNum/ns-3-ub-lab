# 32-rank TEN 1ns/10ns 排序验证结果

## 实验范围与统计口径

- Rank 数：32。
- 拓扑：`fullmesh32`、`ring32`、`ndfm4x8`、`clos8l4s`、`dragonfly32`。
- 算法：`ar_fullmesh`、`ar_ring`、`ar_nhr`、`ar_nhr_oneshot`、`ar_rhd`。
- Payload：`64KB`、`256KB`、`1MB`、`4MB`。每个拓扑和 Payload 组成一个排序组，共 20 组。
- TEN 使用当前 `ten_mtu_packed_stream` 实现，MTU 为 `4096 Byte`，路由模式为 `ub_hash_per_flow`，端点选择和注入 seed 均为 `0`，交换机队列模型为 `coarse_aggregate`。
- TEN 排序分数取对应 `ten_summary.json` 中的 `timing.total_time_ns`，表中换算为 us。该分数用于序数排序，不表示经过 UB 标定的绝对仿真完成时间。
- UB 真实时间取对应 `task_statistics.csv` 中的 `max(taskCompletesTime(us))`，表中单位为 us。
- 1ns 和 10ns 各有 100 个已完成的 TEN case。UB 有 98 个完成 case；`ring32 / 4MB` 下的 `ar_fullmesh`、`ar_rhd` 为 UB 超时，因此该组只用剩余 3 个算法进行配对排序和 wallclock 统计。
- 排序精度同时给出组内两两关系一致率；完整排序组另外给出 Top-1 和完整顺序一致率。等分数使用 `=` 表示。

## 排序对比

### 1ns

| 排序组 | TEN 排序（分数，us） | UB 真实排序（完成时间，us） | 两两关系一致性 |
|---|---|---|---:|
| fullmesh32 / 64KB | ar_fullmesh (0.102) < ar_nhr (2.642) = ar_rhd (2.642) < ar_ring (3.162) < ar_nhr_oneshot (13.210) | ar_fullmesh (0.132) < ar_nhr (2.819) < ar_rhd (2.839) < ar_ring (4.127) < ar_nhr_oneshot (13.585) | 9/10 |
| fullmesh32 / 256KB | ar_fullmesh (0.348) < ar_nhr (10.262) = ar_rhd (10.262) < ar_ring (10.788) < ar_nhr_oneshot (52.530) | ar_fullmesh (0.381) < ar_nhr (10.583) < ar_rhd (10.711) < ar_ring (11.843) < ar_nhr_oneshot (53.693) | 9/10 |
| fullmesh32 / 1MB | ar_fullmesh (1.332) < ar_nhr (40.736) = ar_rhd (40.736) < ar_ring (41.292) < ar_nhr_oneshot (209.820) | ar_fullmesh (1.397) < ar_nhr (41.678) < ar_rhd (42.251) < ar_ring (42.897) < ar_nhr_oneshot (214.123) | 9/10 |
| fullmesh32 / 4MB | ar_fullmesh (5.264) < ar_nhr (162.634) = ar_rhd (162.634) < ar_ring (163.184) < ar_nhr_oneshot (838.970) | ar_fullmesh (5.465) < ar_nhr (166.068) < ar_ring (167.192) < ar_rhd (168.558) < ar_nhr_oneshot (855.845) | 8/10 |
| ring32 / 64KB | ar_ring (3.162) < ar_nhr (7.100) < ar_fullmesh (10.915) < ar_nhr_oneshot (18.002) < ar_rhd (21.080) | ar_ring (4.127) < ar_nhr (7.992) < ar_fullmesh (12.329) < ar_nhr_oneshot (19.053) < ar_rhd (23.711) | 10/10 |
| ring32 / 256KB | ar_ring (10.788) < ar_nhr (25.100) < ar_fullmesh (43.144) < ar_nhr_oneshot (57.342) < ar_rhd (88.579) | ar_ring (11.843) < ar_nhr (26.238) < ar_fullmesh (45.646) < ar_nhr_oneshot (59.158) < ar_rhd (91.785) | 10/10 |
| ring32 / 1MB | ar_ring (41.292) < ar_nhr (98.806) < ar_fullmesh (173.065) < ar_nhr_oneshot (214.654) < ar_rhd (353.165) | ar_ring (42.897) < ar_nhr (101.858) < ar_fullmesh (180.275) < ar_nhr_oneshot (219.589) < ar_rhd (365.130) | 10/10 |
| ring32 / 4MB | ar_ring (163.184) < ar_nhr (396.407) < ar_fullmesh (689.472) < ar_nhr_oneshot (843.798) < ar_rhd (1495.142) | ar_ring (167.192) < ar_nhr (404.940) < ar_nhr_oneshot (861.310)<br>缺少：ar_fullmesh、ar_rhd | 3/3（不完整） |
| ndfm4x8 / 64KB | ar_fullmesh (1.045) < ar_rhd (2.642) < ar_nhr (4.374) < ar_ring (6.324) < ar_nhr_oneshot (13.210) | ar_fullmesh (1.232) < ar_rhd (2.839) < ar_nhr (5.232) < ar_ring (8.079) < ar_nhr_oneshot (13.585) | 10/10 |
| ndfm4x8 / 256KB | ar_fullmesh (3.956) < ar_rhd (10.262) < ar_nhr (16.910) < ar_ring (20.524) < ar_nhr_oneshot (52.530) | ar_fullmesh (4.328) < ar_rhd (10.711) < ar_nhr (20.023) < ar_ring (22.280) < ar_nhr_oneshot (53.693) | 10/10 |
| ndfm4x8 / 1MB | ar_fullmesh (15.751) < ar_rhd (40.736) < ar_ring (75.760) < ar_nhr (77.438) < ar_nhr_oneshot (209.820) | ar_fullmesh (16.491) < ar_rhd (42.251) < ar_nhr (79.444) < ar_ring (80.385) < ar_nhr_oneshot (214.123) | 9/10 |
| ndfm4x8 / 4MB | ar_fullmesh (62.937) < ar_rhd (162.634) < ar_ring (302.978) < ar_nhr (309.438) < ar_nhr_oneshot (838.970) | ar_fullmesh (65.184) < ar_rhd (168.558) < ar_ring (312.869) < ar_nhr (316.737) < ar_nhr_oneshot (855.845) | 10/10 |
| clos8l4s / 64KB | ar_fullmesh (4.970) < ar_rhd (12.264) < ar_nhr (12.714) < ar_nhr_oneshot (19.644) < ar_ring (49.848) | ar_fullmesh (6.486) < ar_rhd (17.192) < ar_nhr (19.333) < ar_nhr_oneshot (24.701) < ar_ring (90.449) | 10/10 |
| clos8l4s / 256KB | ar_fullmesh (14.807) < ar_nhr (25.260) < ar_rhd (29.812) < ar_nhr_oneshot (58.976) < ar_ring (65.100) | ar_fullmesh (16.844) < ar_nhr (32.207) < ar_rhd (35.186) < ar_nhr_oneshot (64.801) < ar_ring (105.786) | 10/10 |
| clos8l4s / 1MB | ar_fullmesh (53.148) < ar_nhr (74.446) < ar_ring (95.604) < ar_rhd (99.676) < ar_nhr_oneshot (216.264) | ar_fullmesh (56.541) < ar_nhr (82.798) < ar_rhd (107.292) < ar_ring (137.392) < ar_nhr_oneshot (225.232) | 9/10 |
| clos8l4s / 4MB | ar_fullmesh (206.508) < ar_ring (217.620) < ar_nhr (271.184) < ar_rhd (379.120) < ar_nhr_oneshot (845.406) | ar_fullmesh (215.386) < ar_ring (263.475) < ar_nhr (285.251) < ar_rhd (396.241) < ar_nhr_oneshot (866.953) | 10/10 |
| dragonfly32 / 64KB | ar_fullmesh (4.929) < ar_nhr (15.378) < ar_rhd (16.886) < ar_nhr_oneshot (22.564) < ar_ring (65.410) | ar_fullmesh (7.023) < ar_rhd (24.004) < ar_nhr (24.047) < ar_nhr_oneshot (29.749) < ar_ring (119.224) | 9/10 |
| dragonfly32 / 256KB | ar_fullmesh (13.507) < ar_nhr (30.762) < ar_rhd (44.086) < ar_nhr_oneshot (61.906) < ar_ring (83.204) | ar_fullmesh (15.734) < ar_nhr (39.834) < ar_rhd (51.438) < ar_nhr_oneshot (69.850) < ar_ring (137.175) | 10/10 |
| dragonfly32 / 1MB | ar_fullmesh (44.011) < ar_nhr (95.404) < ar_ring (113.708) < ar_rhd (153.208) < ar_nhr_oneshot (219.194) | ar_fullmesh (48.767) < ar_nhr (105.916) < ar_rhd (163.637) < ar_ring (168.693) < ar_nhr_oneshot (230.280) | 9/10 |
| dragonfly32 / 4MB | ar_fullmesh (166.027) < ar_ring (235.724) < ar_nhr (354.936) < ar_rhd (589.682) < ar_nhr_oneshot (848.336) | ar_fullmesh (178.468) < ar_ring (294.720) < ar_nhr (371.398) < ar_rhd (613.784) < ar_nhr_oneshot (872.002) | 10/10 |

1ns 汇总：两两关系一致 `184/193 = 95.34%`；完整排序组 `19` 个，其中 Top-1 一致 `19/19 = 100.00%`，完整顺序一致 `14/19 = 73.68%`。

### 10ns

| 排序组 | TEN 排序（分数，us） | UB 真实排序（完成时间，us） | 两两关系一致性 |
|---|---|---|---:|
| fullmesh32 / 64KB | ar_fullmesh (0.120) < ar_nhr (2.700) = ar_rhd (2.700) < ar_ring (3.720) < ar_nhr_oneshot (13.300) | ar_fullmesh (0.132) < ar_nhr (2.819) < ar_rhd (2.839) < ar_ring (4.127) < ar_nhr_oneshot (13.585) | 9/10 |
| fullmesh32 / 256KB | ar_fullmesh (0.360) < ar_nhr (10.320) = ar_rhd (10.320) < ar_ring (11.160) < ar_nhr_oneshot (52.600) | ar_fullmesh (0.381) < ar_nhr (10.583) < ar_rhd (10.711) < ar_ring (11.843) < ar_nhr_oneshot (53.693) | 9/10 |
| fullmesh32 / 1MB | ar_fullmesh (1.340) < ar_nhr (40.800) = ar_rhd (40.800) < ar_ring (41.540) < ar_nhr_oneshot (209.900) | ar_fullmesh (1.397) < ar_nhr (41.678) < ar_rhd (42.251) < ar_ring (42.897) < ar_nhr_oneshot (214.123) | 9/10 |
| fullmesh32 / 4MB | ar_fullmesh (5.280) < ar_nhr (162.700) = ar_rhd (162.700) < ar_ring (163.680) < ar_nhr_oneshot (839.000) | ar_fullmesh (5.465) < ar_nhr (166.068) < ar_ring (167.192) < ar_rhd (168.558) < ar_nhr_oneshot (855.845) | 8/10 |
| ring32 / 64KB | ar_ring (3.720) < ar_nhr (7.580) < ar_fullmesh (11.130) < ar_nhr_oneshot (18.500) < ar_rhd (21.560) | ar_ring (4.127) < ar_nhr (7.992) < ar_fullmesh (12.329) < ar_nhr_oneshot (19.053) < ar_rhd (23.711) | 10/10 |
| ring32 / 256KB | ar_ring (11.160) < ar_nhr (25.400) < ar_fullmesh (43.280) < ar_nhr_oneshot (57.800) < ar_rhd (89.850) | ar_ring (11.843) < ar_nhr (26.238) < ar_fullmesh (45.646) < ar_nhr_oneshot (59.158) < ar_rhd (91.785) | 10/10 |
| ring32 / 1MB | ar_ring (41.540) < ar_nhr (99.330) < ar_fullmesh (173.210) < ar_nhr_oneshot (215.160) < ar_rhd (355.350) | ar_ring (42.897) < ar_nhr (101.858) < ar_fullmesh (180.275) < ar_nhr_oneshot (219.589) < ar_rhd (365.130) | 10/10 |
| ring32 / 4MB | ar_ring (163.680) < ar_nhr (396.620) < ar_fullmesh (689.620) < ar_nhr_oneshot (844.400) < ar_rhd (1500.210) | ar_ring (167.192) < ar_nhr (404.940) < ar_nhr_oneshot (861.310)<br>缺少：ar_fullmesh、ar_rhd | 3/3（不完整） |
| ndfm4x8 / 64KB | ar_fullmesh (1.060) < ar_rhd (2.700) < ar_nhr (4.460) < ar_ring (7.440) < ar_nhr_oneshot (13.300) | ar_fullmesh (1.232) < ar_rhd (2.839) < ar_nhr (5.232) < ar_ring (8.079) < ar_nhr_oneshot (13.585) | 10/10 |
| ndfm4x8 / 256KB | ar_fullmesh (3.980) < ar_rhd (10.320) < ar_nhr (17.010) < ar_ring (21.280) < ar_nhr_oneshot (52.600) | ar_fullmesh (4.328) < ar_rhd (10.711) < ar_nhr (20.023) < ar_ring (22.280) < ar_nhr_oneshot (53.693) | 10/10 |
| ndfm4x8 / 1MB | ar_fullmesh (15.770) < ar_rhd (40.800) < ar_ring (76.300) < ar_nhr (77.540) < ar_nhr_oneshot (209.900) | ar_fullmesh (16.491) < ar_rhd (42.251) < ar_nhr (79.444) < ar_ring (80.385) < ar_nhr_oneshot (214.123) | 9/10 |
| ndfm4x8 / 4MB | ar_fullmesh (62.950) < ar_rhd (162.700) < ar_ring (303.970) < ar_nhr (309.540) < ar_nhr_oneshot (839.000) | ar_fullmesh (65.184) < ar_rhd (168.558) < ar_ring (312.869) < ar_nhr (316.737) < ar_nhr_oneshot (855.845) | 10/10 |
| clos8l4s / 64KB | ar_fullmesh (5.170) < ar_rhd (12.920) < ar_nhr (13.260) < ar_nhr_oneshot (19.900) < ar_ring (52.080) | ar_fullmesh (6.486) < ar_rhd (17.192) < ar_nhr (19.333) < ar_nhr_oneshot (24.701) < ar_ring (90.449) | 10/10 |
| clos8l4s / 256KB | ar_fullmesh (14.970) < ar_nhr (26.110) < ar_rhd (30.640) < ar_nhr_oneshot (59.200) < ar_ring (66.960) | ar_fullmesh (16.844) < ar_nhr (32.207) < ar_rhd (35.186) < ar_nhr_oneshot (64.801) < ar_ring (105.786) | 10/10 |
| clos8l4s / 1MB | ar_fullmesh (53.350) < ar_nhr (75.520) < ar_ring (97.340) < ar_rhd (100.640) < ar_nhr_oneshot (216.560) | ar_fullmesh (56.541) < ar_nhr (82.798) < ar_rhd (107.292) < ar_ring (137.392) < ar_nhr_oneshot (225.232) | 9/10 |
| clos8l4s / 4MB | ar_fullmesh (206.730) < ar_ring (219.480) < ar_nhr (272.210) < ar_rhd (379.820) < ar_nhr_oneshot (845.660) | ar_fullmesh (215.386) < ar_ring (263.475) < ar_nhr (285.251) < ar_rhd (396.241) < ar_nhr_oneshot (866.953) | 10/10 |
| dragonfly32 / 64KB | ar_fullmesh (5.070) < ar_nhr (15.750) < ar_rhd (17.200) < ar_nhr_oneshot (22.900) < ar_ring (68.200) | ar_fullmesh (7.023) < ar_rhd (24.004) < ar_nhr (24.047) < ar_nhr_oneshot (29.749) < ar_ring (119.224) | 9/10 |
| dragonfly32 / 256KB | ar_fullmesh (13.730) < ar_nhr (31.130) < ar_rhd (44.380) < ar_nhr_oneshot (62.200) < ar_ring (85.560) | ar_fullmesh (15.734) < ar_nhr (39.834) < ar_rhd (51.438) < ar_nhr_oneshot (69.850) < ar_ring (137.175) | 10/10 |
| dragonfly32 / 1MB | ar_fullmesh (44.470) < ar_nhr (95.760) < ar_ring (115.940) < ar_rhd (153.520) < ar_nhr_oneshot (219.560) | ar_fullmesh (48.767) < ar_nhr (105.916) < ar_rhd (163.637) < ar_ring (168.693) < ar_nhr_oneshot (230.280) | 9/10 |
| dragonfly32 / 4MB | ar_fullmesh (167.070) < ar_ring (238.080) < ar_nhr (355.320) < ar_rhd (590.020) < ar_nhr_oneshot (848.700) | ar_fullmesh (178.468) < ar_ring (294.720) < ar_nhr (371.398) < ar_rhd (613.784) < ar_nhr_oneshot (872.002) | 10/10 |

10ns 汇总：两两关系一致 `184/193 = 95.34%`；完整排序组 `19` 个，其中 Top-1 一致 `19/19 = 100.00%`，完整顺序一致 `14/19 = 73.68%`。

## Wallclock 对比

TEN wallclock 取各 `ten_summary.json` 中的 `runtime.wallclock_ms`；UB wallclock 取 `analysis/ten-wallclock/wallclock_comparison.csv` 中的 `ub_run_wallclock_seconds`。两者都是工具运行 wallclock，不是网络任务完成时间。为保证配对公平，以下均只统计 98 个 UB 已完成且有对应 TEN 结果的 case。

| 时间步长 | 配对 case 数 | TEN wallclock 总计 | TEN 平均/case | UB wallclock 总计 | UB 平均/case | UB/TEN 加速比 |
|---:|---:|---:|---:|---:|---:|---:|
| 1ns | 98 | 20.222s | 0.206s | 512.963s | 5.234s | 25.37x |
| 10ns | 98 | 14.379s | 0.147s | 512.963s | 5.234s | 35.67x |

## 结果文件

- TEN 1ns：`1ns/<case-id>/ten_summary.json`
- TEN 10ns：`10ns/<case-id>/ten_summary.json`
- UB 任务完成时间：`../cases/<case-id>/output/task_statistics.csv`
- UB wallclock/status：`../analysis/ten-wallclock/wallclock_comparison.csv`
