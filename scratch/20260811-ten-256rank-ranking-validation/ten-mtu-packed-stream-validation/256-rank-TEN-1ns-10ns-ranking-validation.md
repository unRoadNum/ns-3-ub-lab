# 256-rank TEN 1ns/10ns 排序验证结果

## 实验范围与口径

- Rank 数：256
- 拓扑：`clos32l8s`、`dragonfly256-custom`、`fullmesh256`、`ndfm16x16`、`ring256`
- 算法：`ar_fullmesh`、`ar_ring`、`ar_nhr`、`ar_nhr_oneshot`、`ar_rhd`
- Payload：`64KB`、`256KB`、`4MB`、`16MB`
- 每个拓扑和 Payload 组成一个排序组，共 20 个组。
- TEN 时间取各 case 的 `ten_summary.json` 中的 `timing.total_time_ns`，下表转换为 us 后作为 TEN 排序分数。该分数用于序数排序，不表示经过 UB 校准的绝对仿真完成时间。
- UB 真实时间取对应 `task_statistics.csv` 中的 `max(taskCompletesTime(us))`。
- TEN 使用相同的当前模型和参数：MTU `4096 Byte`、`ub_hash_per_flow` 路由、`round-robin` rank mapping、`capacity_slots=1`、endpoint selection/injection seed 均为 `0`。
- 100 个计划 case 中，93 个 UB case 成功并有完整任务统计；7 个 UB 超时 case 不进入配对排序和 wallclock 汇总。
- 排序精度按同一排序组内算法两两相对关系统计；TEN 与 UB 的关系相同计为一致。

## 排序对比

### 1ns

| 排序组 | TEN 排序（分数，us） | UB 真实排序（完成时间，us） | 两两关系一致性 |
|---|---|---|---:|
| clos32l8s / 64KB | ar_fullmesh (4.356) < ar_nhr (17.693) < ar_rhd (21.894) < ar_nhr_oneshot (31.664) < ar_ring (338.640) | ar_fullmesh (7.753) < ar_nhr (28.247) < ar_rhd (29.998) < ar_nhr_oneshot (39.927) < ar_ring (670.914) | 10/10 |
| clos32l8s / 256KB | ar_fullmesh (13.515) < ar_nhr (33.536) < ar_rhd (57.988) < ar_nhr_oneshot (94.596) < ar_ring (369.240) | ar_fullmesh (17.483) < ar_nhr (44.508) < ar_rhd (66.992) < ar_nhr_oneshot (104.087) < ar_ring (702.248) | 10/10 |
| clos32l8s / 4MB | ar_fullmesh (193.406) < ar_nhr (333.572) < ar_ring (619.140) < ar_rhd (770.976) < ar_nhr_oneshot (1352.884) | ar_fullmesh (205.355) < ar_nhr (353.071) < ar_rhd (803.186) < ar_ring (955.353) < ar_nhr_oneshot (1387.530) | 9/10 |
| clos32l8s / 16MB | ar_fullmesh (767.506) < ar_ring (1120.980) < ar_nhr (1291.580) < ar_rhd (3051.434) < ar_nhr_oneshot (5379.412) | ar_fullmesh (797.510) < ar_nhr (1338.932) < ar_ring (1475.868) < ar_rhd (3165.882) < ar_nhr_oneshot (5494.548) | 9/10 |
| dragonfly256-custom / 64KB | ar_fullmesh (6.201) < ar_nhr (23.336) < ar_rhd (28.598) < ar_nhr_oneshot (32.248) < ar_ring (448.800) | ar_fullmesh (12.658) < ar_nhr (36.977) < ar_rhd (37.669) < ar_nhr_oneshot (40.936) < ar_ring (889.856) | 10/10 |
| dragonfly256-custom / 256KB | ar_fullmesh (20.884) < ar_nhr (56.305) < ar_rhd (88.570) < ar_nhr_oneshot (95.182) < ar_ring (487.050) | ar_fullmesh (27.832) < ar_nhr (70.194) < ar_rhd (98.838) < ar_nhr_oneshot (105.098) < ar_ring (928.495) | 10/10 |
| dragonfly256-custom / 4MB | ar_fullmesh (317.908) < ar_nhr (715.446) < ar_ring (768.060) < ar_rhd (1280.106) < ar_nhr_oneshot (1353.470) | ar_fullmesh (335.576) < ar_nhr (742.407) < ar_ring (1214.795) < ar_nhr_oneshot (1388.541) < ar_rhd (1388.847) | 9/10 |
| dragonfly256-custom / 16MB | ar_ring (1771.740) < ar_nhr (2827.662) < ar_nhr_oneshot (5379.998)<br>缺少：ar_fullmesh、ar_rhd | ar_ring (2234.686) < ar_nhr (2962.226) < ar_nhr_oneshot (5495.559)<br>缺少：ar_fullmesh、ar_rhd | 3/3（不完整） |
| fullmesh256 / 64KB | ar_fullmesh (0.032) < ar_nhr (2.778) = ar_rhd (2.778) < ar_ring (8.160) < ar_nhr_oneshot (21.136) | ar_fullmesh (0.060) < ar_nhr (3.037) < ar_rhd (3.057) < ar_ring (15.676) < ar_nhr_oneshot (21.736) | 9/10 |
| fullmesh256 / 256KB | ar_fullmesh (0.062) < ar_nhr (10.610) = ar_rhd (10.610) < ar_ring (15.810) < ar_nhr_oneshot (84.048) | ar_fullmesh (0.091) < ar_nhr (11.016) < ar_rhd (11.144) < ar_ring (23.510) < ar_nhr_oneshot (85.908) | 9/10 |
| fullmesh256 / 4MB | ar_fullmesh (0.676) < ar_nhr (167.284) = ar_rhd (167.284) < ar_ring (172.380) < ar_nhr_oneshot (1342.352) | ar_fullmesh (0.720) < ar_nhr (170.812) < ar_rhd (173.424) < ar_ring (182.586) < ar_nhr_oneshot (1369.351) | 9/10 |
| fullmesh256 / 16MB | ar_fullmesh (2.642) < ar_nhr (668.636) = ar_rhd (668.636) < ar_ring (673.710) < ar_nhr_oneshot (5368.880) | ar_fullmesh (2.753) < ar_nhr (682.210) < ar_rhd (693.037) < ar_ring (693.475) < ar_nhr_oneshot (5476.370) | 9/10 |
| ndfm16x16 / 64KB | ar_fullmesh (0.289) < ar_rhd (2.778) < ar_nhr (5.258) < ar_ring (16.320) < ar_nhr_oneshot (21.136) | ar_fullmesh (0.564) < ar_rhd (3.057) < ar_nhr (5.661) < ar_nhr_oneshot (21.736) < ar_ring (29.976) | 9/10 |
| ndfm16x16 / 256KB | ar_fullmesh (1.108) < ar_rhd (10.610) < ar_nhr (20.444) < ar_ring (31.620) < ar_nhr_oneshot (84.048) | ar_fullmesh (1.396) < ar_rhd (11.144) < ar_nhr (21.137) < ar_ring (45.643) < ar_nhr_oneshot (85.908) | 10/10 |
| ndfm16x16 / 4MB | ar_fullmesh (16.734) < ar_rhd (167.284) < ar_nhr (324.574) < ar_ring (339.660) < ar_nhr_oneshot (1342.352) | ar_fullmesh (18.449) < ar_rhd (173.424) < ar_nhr (332.040) < ar_ring (358.614) < ar_nhr_oneshot (1369.351) | 10/10 |
| ndfm16x16 / 16MB | ar_fullmesh (68.180) < ar_rhd (668.636) < ar_nhr (1297.788) < ar_ring (1342.320) < ar_nhr_oneshot (5368.880) | ar_fullmesh (73.117) < ar_rhd (693.037) < ar_nhr (1325.414) < ar_ring (1380.381) < ar_nhr_oneshot (5476.370) | 10/10 |
| ring256 / 64KB | ar_ring (8.160) < ar_nhr (15.868) < ar_nhr_oneshot (66.598) < ar_fullmesh (84.164) < ar_rhd (158.568) | ar_ring (15.676) < ar_nhr (22.307) < ar_nhr_oneshot (73.644) < ar_rhd (163.233) < ar_fullmesh (172.798) | 9/10 |
| ring256 / 256KB | ar_ring (15.810) < ar_nhr (46.684) < ar_nhr_oneshot (129.554) < ar_fullmesh (336.072) < ar_rhd (625.362) | ar_ring (23.510) < ar_nhr (53.721) < ar_nhr_oneshot (137.794) < ar_fullmesh (424.774) < ar_rhd (633.656) | 10/10 |
| ring256 / 4MB | ar_ring (172.380) < ar_nhr (634.174) < ar_nhr_oneshot (1388.190)<br>缺少：ar_fullmesh、ar_rhd | ar_ring (182.586) < ar_nhr (653.866) < ar_nhr_oneshot (1421.215)<br>缺少：ar_fullmesh、ar_rhd | 3/3（不完整） |
| ring256 / 16MB | ar_ring (673.710) < ar_nhr_oneshot (5414.808)<br>缺少：ar_fullmesh、ar_nhr、ar_rhd | ar_ring (693.475) < ar_nhr_oneshot (5528.233)<br>缺少：ar_fullmesh、ar_nhr、ar_rhd | 1/1（不完整） |

1ns 汇总：两两关系一致 `168/177 = 94.92%`；完整排序组 `17` 个，其中 Top-1 一致 `17/17 = 100%`，完整顺序全部一致 `12/17 = 70.59%`。

### 10ns

| 排序组 | TEN 排序（分数，us） | UB 真实排序（完成时间，us） | 两两关系一致性 |
|---|---|---|---:|
| clos32l8s / 64KB | ar_fullmesh (4.640) < ar_nhr (18.600) < ar_rhd (23.060) < ar_nhr_oneshot (32.080) < ar_ring (346.800) | ar_fullmesh (7.753) < ar_nhr (28.247) < ar_rhd (29.998) < ar_nhr_oneshot (39.927) < ar_ring (670.914) | 10/10 |
| clos32l8s / 256KB | ar_fullmesh (13.890) < ar_nhr (34.870) < ar_rhd (59.940) < ar_nhr_oneshot (94.960) < ar_ring (387.600) | ar_fullmesh (17.483) < ar_nhr (44.508) < ar_rhd (66.992) < ar_nhr_oneshot (104.087) < ar_ring (702.248) | 10/10 |
| clos32l8s / 4MB | ar_fullmesh (193.700) < ar_nhr (336.390) < ar_ring (632.400) < ar_rhd (775.760) < ar_nhr_oneshot (1353.300) | ar_fullmesh (205.355) < ar_nhr (353.071) < ar_rhd (803.186) < ar_ring (955.353) < ar_nhr_oneshot (1387.530) | 9/10 |
| clos32l8s / 16MB | ar_fullmesh (767.870) < ar_ring (1137.300) < ar_nhr (1295.250) < ar_rhd (3059.030) < ar_nhr_oneshot (5379.760) | ar_fullmesh (797.510) < ar_nhr (1338.932) < ar_ring (1475.868) < ar_rhd (3165.882) < ar_nhr_oneshot (5494.548) | 9/10 |
| dragonfly256-custom / 64KB | ar_fullmesh (6.290) < ar_nhr (24.040) < ar_rhd (29.020) < ar_nhr_oneshot (32.680) < ar_ring (459.000) | ar_fullmesh (12.658) < ar_nhr (36.977) < ar_rhd (37.669) < ar_nhr_oneshot (40.936) < ar_ring (889.856) | 10/10 |
| dragonfly256-custom / 256KB | ar_fullmesh (21.080) < ar_nhr (56.830) < ar_rhd (89.000) < ar_nhr_oneshot (95.560) < ar_ring (510.000) | ar_fullmesh (27.832) < ar_nhr (70.194) < ar_rhd (98.838) < ar_nhr_oneshot (105.098) < ar_ring (928.495) | 10/10 |
| dragonfly256-custom / 4MB | ar_fullmesh (318.130) < ar_nhr (716.480) < ar_ring (785.400) < ar_rhd (1280.520) < ar_nhr_oneshot (1353.920) | ar_fullmesh (335.576) < ar_nhr (742.407) < ar_ring (1214.795) < ar_nhr_oneshot (1388.541) < ar_rhd (1388.847) | 9/10 |
| dragonfly256-custom / 16MB | ar_ring (1657.500) < ar_nhr (2829.000) < ar_nhr_oneshot (5380.360)<br>缺少：ar_fullmesh、ar_rhd | ar_ring (2234.686) < ar_nhr (2962.226) < ar_nhr_oneshot (5495.559)<br>缺少：ar_fullmesh、ar_rhd | 3/3（不完整） |
| fullmesh256 / 64KB | ar_fullmesh (0.040) < ar_nhr (2.880) = ar_rhd (2.880) < ar_ring (10.200) < ar_nhr_oneshot (21.280) | ar_fullmesh (0.060) < ar_nhr (3.037) < ar_rhd (3.057) < ar_ring (15.676) < ar_nhr_oneshot (21.736) | 9/10 |
| fullmesh256 / 256KB | ar_fullmesh (0.080) < ar_nhr (10.720) = ar_rhd (10.720) < ar_ring (20.400) < ar_nhr_oneshot (84.160) | ar_fullmesh (0.091) < ar_nhr (11.016) < ar_rhd (11.144) < ar_ring (23.510) < ar_nhr_oneshot (85.908) | 9/10 |
| fullmesh256 / 4MB | ar_fullmesh (0.680) < ar_nhr (167.380) = ar_rhd (167.380) < ar_ring (173.400) < ar_nhr_oneshot (1342.400) | ar_fullmesh (0.720) < ar_nhr (170.812) < ar_rhd (173.424) < ar_ring (182.586) < ar_nhr_oneshot (1369.351) | 9/10 |
| fullmesh256 / 16MB | ar_fullmesh (2.660) < ar_nhr (668.740) = ar_rhd (668.740) < ar_ring (678.300) < ar_nhr_oneshot (5368.960) | ar_fullmesh (2.753) < ar_nhr (682.210) < ar_rhd (693.037) < ar_ring (693.475) < ar_nhr_oneshot (5476.370) | 9/10 |
| ndfm16x16 / 64KB | ar_fullmesh (0.310) < ar_rhd (2.880) < ar_nhr (5.400) < ar_ring (20.400) < ar_nhr_oneshot (21.280) | ar_fullmesh (0.564) < ar_rhd (3.057) < ar_nhr (5.661) < ar_nhr_oneshot (21.736) < ar_ring (29.976) | 9/10 |
| ndfm16x16 / 256KB | ar_fullmesh (1.120) < ar_rhd (10.720) < ar_nhr (20.600) < ar_ring (40.800) < ar_nhr_oneshot (84.160) | ar_fullmesh (1.396) < ar_rhd (11.144) < ar_nhr (21.137) < ar_ring (45.643) < ar_nhr_oneshot (85.908) | 10/10 |
| ndfm16x16 / 4MB | ar_fullmesh (16.750) < ar_rhd (167.380) < ar_nhr (324.720) < ar_ring (341.700) < ar_nhr_oneshot (1342.400) | ar_fullmesh (18.449) < ar_rhd (173.424) < ar_nhr (332.040) < ar_ring (358.614) < ar_nhr_oneshot (1369.351) | 10/10 |
| ndfm16x16 / 16MB | ar_fullmesh (68.190) < ar_rhd (668.740) < ar_nhr (1297.940) < ar_ring (1351.500) < ar_nhr_oneshot (5368.960) | ar_fullmesh (73.117) < ar_rhd (693.037) < ar_nhr (1325.414) < ar_ring (1380.381) < ar_nhr_oneshot (5476.370) | 10/10 |
| ring256 / 64KB | ar_ring (10.200) < ar_nhr (19.100) < ar_nhr_oneshot (70.680) < ar_fullmesh (85.490) < ar_rhd (160.660) | ar_ring (15.676) < ar_nhr (22.307) < ar_nhr_oneshot (73.644) < ar_rhd (163.233) < ar_fullmesh (172.798) | 9/10 |
| ring256 / 256KB | ar_ring (20.400) < ar_nhr (50.960) < ar_nhr_oneshot (133.560) < ar_fullmesh (337.320) < ar_rhd (628.330) | ar_ring (23.510) < ar_nhr (53.721) < ar_nhr_oneshot (137.794) < ar_fullmesh (424.774) < ar_rhd (633.656) | 10/10 |
| ring256 / 4MB | ar_ring (173.400) < ar_nhr (635.990) < ar_nhr_oneshot (1392.360)<br>缺少：ar_fullmesh、ar_rhd | ar_ring (182.586) < ar_nhr (653.866) < ar_nhr_oneshot (1421.215)<br>缺少：ar_fullmesh、ar_rhd | 3/3（不完整） |
| ring256 / 16MB | ar_ring (678.300) < ar_nhr_oneshot (5418.360)<br>缺少：ar_fullmesh、ar_nhr、ar_rhd | ar_ring (693.475) < ar_nhr_oneshot (5528.233)<br>缺少：ar_fullmesh、ar_nhr、ar_rhd | 1/1（不完整） |

10ns 汇总：两两关系一致 `168/177 = 94.92%`；完整排序组 `17` 个，其中 Top-1 一致 `17/17 = 100%`，完整顺序全部一致 `12/17 = 70.59%`。

## Wallclock 对比

TEN wallclock 取各 `ten_summary.json` 的 `runtime.wallclock_ms`，UB wallclock 取对应 status 文件中的 `ub_run_wallclock_seconds`。两者都是工具运行成本，不是网络通信完成时间。

| 时间步长 | 配对 case | TEN wallclock 总计 | TEN 平均/case | UB wallclock 总计 | UB 平均/case | UB/TEN 加速比 |
|---:|---:|---:|---:|---:|---:|---:|
| 1ns | 93 | 2150.495s | 23.124s | 5219.332s | 56.122s | 2.43x |
| 10ns | 93 | 619.332s | 6.659s | 5219.332s | 56.122s | 8.43x |

## 结果文件

- TEN 1ns：`1ns/<case-id>/ten_summary.json`
- TEN 10ns：`10ns/<case-id>/ten_summary.json`
- UB 任务完成时间：`../cases/<case-id>/output/task_statistics.csv`
- UB wallclock/status：`../simulation/ub-run-results-mtp1/<case-id>/status.json`
