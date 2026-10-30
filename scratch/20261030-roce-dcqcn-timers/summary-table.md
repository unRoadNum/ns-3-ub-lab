# 全部58例实测数值

全部运行成功并通过正确性检查；54例满足原始性能目标，4例不满足。状态与目标匹配分开报告。窗口定义和适用范围见RESULTS.md，计数对应每次完整运行。

| Case | 阶段 | MiB/流 | 偏移间隔 ms | Run | CNP µs | 增速 µs | AI Mbps | 状态 | 操作goodput Gbps | 窗口 Gbps | Jain | 分箱p10 | PFC | CNP数 | 比较状态 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| [cnp50-timer55-ai40](cases/cnp50-timer55-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 50 | 55 | 40 | success | 95.495 | 97.361 | 0.999805 | 0.999112 | 52 | 257 | matched |
| [cnp50-timer55-ai400](cases/cnp50-timer55-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 50 | 55 | 400 | success | 93.266 | 95.585 | 0.999438 | 0.997960 | 52 | 607 | matched |
| [cnp50-timer25-ai40](cases/cnp50-timer25-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 50 | 25 | 40 | success | 96.638 | 97.898 | 0.999959 | 0.999733 | 2182 | 1069 | matched |
| [cnp50-timer25-ai400](cases/cnp50-timer25-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 50 | 25 | 400 | success | 96.841 | 97.636 | 0.999873 | 0.998537 | 2191 | 1416 | matched |
| [cnp50-timer10-ai40](cases/cnp50-timer10-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 50 | 10 | 40 | success | 98.103 | 98.109 | 1.000000 | 0.999966 | 8880 | 1752 | matched |
| [cnp50-timer10-ai400](cases/cnp50-timer10-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 50 | 10 | 400 | success | 98.103 | 98.109 | 1.000000 | 0.999966 | 9356 | 1752 | matched |
| [cnp50-timer5-ai40](cases/cnp50-timer5-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 50 | 5 | 40 | success | 98.103 | 98.109 | 1.000000 | 0.999966 | 9358 | 1752 | matched |
| [cnp50-timer5-ai400](cases/cnp50-timer5-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 50 | 5 | 400 | success | 98.103 | 98.109 | 1.000000 | 0.999966 | 9358 | 1752 | matched |
| [cnp50-timer2-ai40](cases/cnp50-timer2-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 50 | 2 | 40 | success | 98.103 | 98.109 | 1.000000 | 0.999966 | 9359 | 1752 | matched |
| [cnp50-timer2-ai400](cases/cnp50-timer2-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 50 | 2 | 400 | success | 98.103 | 98.109 | 1.000000 | 0.999966 | 9359 | 1752 | matched |
| [cnp25-timer55-ai40](cases/cnp25-timer55-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 25 | 55 | 40 | success | 89.045 | 95.316 | 0.999934 | 0.998448 | 16 | 170 | matched |
| [cnp25-timer55-ai400](cases/cnp25-timer55-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 25 | 55 | 400 | success | 91.334 | 94.667 | 0.997597 | 0.992030 | 16 | 580 | matched |
| [cnp25-timer25-ai40](cases/cnp25-timer25-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 25 | 25 | 40 | success | 94.015 | 97.769 | 0.999027 | 0.996722 | 84 | 671 | matched |
| [cnp25-timer25-ai400](cases/cnp25-timer25-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 25 | 25 | 400 | success | 92.784 | 96.315 | 0.997600 | 0.992947 | 84 | 1348 | matched |
| [cnp25-timer10-ai40](cases/cnp25-timer10-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 25 | 10 | 40 | success | 95.006 | 97.992 | 0.999071 | 0.997704 | 372 | 1472 | matched |
| [cnp25-timer10-ai400](cases/cnp25-timer10-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 25 | 10 | 400 | success | 95.656 | 97.172 | 0.998473 | 0.992771 | 384 | 2480 | matched |
| [cnp25-timer5-ai40](cases/cnp25-timer5-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 25 | 5 | 40 | success | 98.087 | 98.109 | 1.000000 | 0.999966 | 5368 | 3438 | matched |
| [cnp25-timer5-ai400](cases/cnp25-timer5-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 25 | 5 | 400 | success | 98.103 | 98.109 | 1.000000 | 0.999966 | 9356 | 3504 | matched |
| [cnp25-timer2-ai40](cases/cnp25-timer2-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 25 | 2 | 40 | success | 98.103 | 98.109 | 1.000000 | 0.999966 | 9358 | 3504 | matched |
| [cnp25-timer2-ai400](cases/cnp25-timer2-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 25 | 2 | 400 | success | 98.103 | 98.109 | 1.000000 | 0.999966 | 9358 | 3504 | matched |
| [cnp10-timer55-ai40](cases/cnp10-timer55-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 10 | 55 | 40 | success | 76.150 | 80.933 | 0.999995 | 0.999861 | 8 | 106 | mismatched |
| [cnp10-timer55-ai400](cases/cnp10-timer55-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 10 | 55 | 400 | success | 90.102 | 94.389 | 0.998149 | 0.988386 | 8 | 557 | matched |
| [cnp10-timer25-ai40](cases/cnp10-timer25-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 10 | 25 | 40 | success | 83.148 | 93.744 | 0.997939 | 0.991693 | 8 | 303 | matched |
| [cnp10-timer25-ai400](cases/cnp10-timer25-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 10 | 25 | 400 | success | 90.499 | 93.236 | 0.997641 | 0.987022 | 8 | 1127 | matched |
| [cnp10-timer10-ai40](cases/cnp10-timer10-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 10 | 10 | 40 | success | 93.890 | 97.844 | 0.997798 | 0.993289 | 12 | 1067 | matched |
| [cnp10-timer10-ai400](cases/cnp10-timer10-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 10 | 10 | 400 | success | 95.325 | 96.073 | 0.997423 | 0.985999 | 12 | 2603 | matched |
| [cnp10-timer5-ai40](cases/cnp10-timer5-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 10 | 5 | 40 | success | 95.274 | 98.097 | 0.999023 | 0.992594 | 48 | 2223 | matched |
| [cnp10-timer5-ai400](cases/cnp10-timer5-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 10 | 5 | 400 | success | 96.660 | 97.336 | 0.999147 | 0.990733 | 48 | 4564 | matched |
| [cnp10-timer2-ai40](cases/cnp10-timer2-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 10 | 2 | 40 | success | 97.517 | 98.107 | 0.999416 | 0.995487 | 804 | 6631 | matched |
| [cnp10-timer2-ai400](cases/cnp10-timer2-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 10 | 2 | 400 | success | 98.103 | 98.109 | 1.000000 | 0.999966 | 6356 | 8756 | matched |
| [cnp5-timer55-ai40](cases/cnp5-timer55-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 5 | 55 | 40 | success | 64.849 | 66.442 | 1.000000 | 0.999845 | 4 | 78 | mismatched |
| [cnp5-timer55-ai400](cases/cnp5-timer55-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 5 | 55 | 400 | success | 87.352 | 94.726 | 0.995179 | 0.977095 | 4 | 527 | matched |
| [cnp5-timer25-ai40](cases/cnp5-timer25-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 5 | 25 | 40 | success | 78.617 | 87.468 | 0.999991 | 0.996192 | 4 | 305 | mismatched |
| [cnp5-timer25-ai400](cases/cnp5-timer25-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 5 | 25 | 400 | success | 88.807 | 92.841 | 0.999272 | 0.982498 | 4 | 1101 | matched |
| [cnp5-timer10-ai40](cases/cnp5-timer10-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 5 | 10 | 40 | success | 84.444 | 97.062 | 0.994243 | 0.977836 | 4 | 683 | matched |
| [cnp5-timer10-ai400](cases/cnp5-timer10-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 5 | 10 | 400 | success | 90.401 | 91.793 | 0.999840 | 0.980579 | 4 | 2263 | matched |
| [cnp5-timer5-ai40](cases/cnp5-timer5-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 5 | 5 | 40 | success | 93.653 | 97.787 | 0.997849 | 0.987062 | 4 | 1615 | matched |
| [cnp5-timer5-ai400](cases/cnp5-timer5-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 5 | 5 | 400 | success | 94.776 | 95.447 | 0.999469 | 0.983689 | 4 | 4254 | matched |
| [cnp5-timer2-ai40](cases/cnp5-timer2-ai40/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 5 | 2 | 40 | success | 97.325 | 98.089 | 0.999832 | 0.981695 | 16 | 4113 | matched |
| [cnp5-timer2-ai400](cases/cnp5-timer2-ai400/experiment-spec.md) | timer-screen | 64 | 0 | 1 | 5 | 2 | 400 | success | 96.822 | 97.001 | 0.999912 | 0.990797 | 16 | 8520 | matched |
| [stagger-control](cases/stagger-control/experiment-spec.md) | stagger-confirm | 64 | 2 | 1 | 50 | 55 | 400 | success | 91.797 | 95.675 | 0.986284 | 0.979115 | 108 | 382 | matched |
| [stagger-cnp10](cases/stagger-cnp10/experiment-spec.md) | stagger-confirm | 64 | 2 | 1 | 10 | 5 | 40 | success | 95.368 | 98.110 | 0.998907 | 0.989781 | 42 | 1428 | matched |
| [stagger-cnp5](cases/stagger-cnp5/experiment-spec.md) | stagger-confirm | 64 | 2 | 1 | 5 | 2 | 40 | success | 95.513 | 98.110 | 0.998394 | 0.987769 | 13 | 2560 | matched |
| [long-control-r1](cases/long-control-r1/experiment-spec.md) | long-confirm | 128 | 2 | 1 | 50 | 55 | 400 | success | 93.102 | 95.702 | 0.998475 | 0.994554 | 100 | 962 | matched |
| [long-cnp10-r1](cases/long-cnp10-r1/experiment-spec.md) | long-confirm | 128 | 2 | 1 | 10 | 5 | 40 | success | 96.028 | 98.100 | 0.999714 | 0.990834 | 39 | 3709 | matched |
| [long-cnp5-r1](cases/long-cnp5-r1/experiment-spec.md) | long-confirm | 128 | 2 | 1 | 5 | 2 | 40 | success | 96.975 | 98.105 | 0.999276 | 0.985939 | 12 | 6771 | matched |
| [long-control-r2](cases/long-control-r2/experiment-spec.md) | long-confirm | 128 | 2 | 2 | 50 | 55 | 400 | success | 92.808 | 95.581 | 0.996581 | 0.992766 | 100 | 964 | matched |
| [long-cnp10-r2](cases/long-cnp10-r2/experiment-spec.md) | long-confirm | 128 | 2 | 2 | 10 | 5 | 40 | success | 95.996 | 98.092 | 0.998913 | 0.990834 | 40 | 3681 | matched |
| [long-cnp5-r2](cases/long-cnp5-r2/experiment-spec.md) | long-confirm | 128 | 2 | 2 | 5 | 2 | 40 | success | 96.439 | 98.102 | 0.999207 | 0.985765 | 14 | 6794 | matched |
| [long-control-r3](cases/long-control-r3/experiment-spec.md) | long-confirm | 128 | 2 | 3 | 50 | 55 | 400 | success | 92.879 | 95.544 | 0.994731 | 0.991776 | 102 | 965 | matched |
| [long-cnp10-r3](cases/long-cnp10-r3/experiment-spec.md) | long-confirm | 128 | 2 | 3 | 10 | 5 | 40 | success | 96.637 | 98.092 | 0.998692 | 0.990132 | 40 | 3686 | matched |
| [long-cnp5-r3](cases/long-cnp5-r3/experiment-spec.md) | long-confirm | 128 | 2 | 3 | 5 | 2 | 40 | success | 96.748 | 98.101 | 0.999732 | 0.986582 | 13 | 6763 | matched |
| [sync-cnp10-r2](cases/sync-cnp10-r2/experiment-spec.md) | final-confirm | 64 | 0 | 2 | 10 | 5 | 40 | success | 96.176 | 98.086 | 0.999747 | 0.994607 | 48 | 2272 | matched |
| [sync-cnp5-r2](cases/sync-cnp5-r2/experiment-spec.md) | final-confirm | 64 | 0 | 2 | 5 | 2 | 40 | success | 97.305 | 98.104 | 0.999680 | 0.985028 | 16 | 4129 | matched |
| [sync-cnp10-r3](cases/sync-cnp10-r3/experiment-spec.md) | final-confirm | 64 | 0 | 3 | 10 | 5 | 40 | success | 93.396 | 98.087 | 0.997986 | 0.991714 | 48 | 2265 | matched |
| [sync-cnp5-r3](cases/sync-cnp5-r3/experiment-spec.md) | final-confirm | 64 | 0 | 3 | 5 | 2 | 40 | success | 96.993 | 98.106 | 0.998568 | 0.985373 | 16 | 4112 | matched |
| [short-cnp10](cases/short-cnp10/experiment-spec.md) | final-confirm | 1 | 0 | 1 | 10 | 5 | 40 | success | 93.677 | 98.304 | 1.000000 | 1.000000 | 48 | 108 | matched |
| [short-cnp5](cases/short-cnp5/experiment-spec.md) | final-confirm | 1 | 0 | 1 | 5 | 2 | 40 | success | 88.505 | 82.739 | 0.999988 | 0.999957 | 16 | 76 | mismatched |

## 128MiB错峰逐流均值

| Case | 窗口 ms | 流0 Gbps | 流1 Gbps | 流2 Gbps | 流3 Gbps |
| --- | --- | ---: | ---: | ---: | ---: |
| long-control-r1 | 11.8–29.0 | 24.90368 | 24.79699 | 23.18527 | 22.81567 |
| long-cnp10-r1 | 12.0–29.7 | 24.55749 | 24.70189 | 24.98329 | 23.85770 |
| long-cnp5-r1 | 11.7–28.7 | 25.64385 | 24.37361 | 23.99389 | 24.09412 |
| long-control-r2 | 11.6–28.3 | 25.94558 | 24.26990 | 23.20642 | 22.15862 |
| long-cnp10-r2 | 11.9–29.4 | 25.18080 | 25.33622 | 24.25768 | 23.31771 |
| long-cnp5-r2 | 12.0–29.8 | 23.62978 | 25.09697 | 25.29027 | 24.08448 |
| long-control-r3 | 11.6–28.2 | 25.68932 | 25.20175 | 21.26762 | 23.38569 |
| long-cnp10-r3 | 11.9–29.4 | 24.16593 | 24.69022 | 23.39822 | 25.83804 |
| long-cnp5-r3 | 11.8–29.2 | 24.17676 | 24.12026 | 25.09765 | 24.70594 |
