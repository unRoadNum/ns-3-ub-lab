# 全部扫描与确认数值

79 例完成，50 例达到原始调优目标、29 例未达到；另有 1 例中止、25 例跳过。success 表示操作/字节/观测等正确，不表示达到性能目标。吞吐单位 Gbps，窗口和目标定义见 RESULTS.md。单条 WR 成本批次与流水批次分组展示。

| Case | 阶段 | MiB/流 | WR/流 | 启动间隔 ms | Run | 状态 | 秒 | 操作 goodput | 窗口聚合 | Jain | 分箱 p10 | PFC | 达到目标 |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| [pilot-8m](cases/pilot-8m/experiment-spec.md) | pilot | 8 | 1 | 0 | 1 | success | 2.096 | 55.306 | 54.559 | 1.000000 | 0.999862 | 20 | 否 |
| [long-control](cases/long-control/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | success | 78.816 | 77.878 | 83.626 | 0.999945 | 0.997200 | 20 | 否 |
| [screen-cnpintervalns-1](cases/screen-cnpintervalns-1/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | interrupted | — | — | — | — | — | — | 未判定 |
| [screen-cnpintervalns-2](cases/screen-cnpintervalns-2/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-cnpintervalns-3](cases/screen-cnpintervalns-3/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-alphagain-1](cases/screen-alphagain-1/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-alphagain-2](cases/screen-alphagain-2/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-alphagain-3](cases/screen-alphagain-3/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-alphaupdateintervalns-1](cases/screen-alphaupdateintervalns-1/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-alphaupdateintervalns-2](cases/screen-alphaupdateintervalns-2/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-alphaupdateintervalns-3](cases/screen-alphaupdateintervalns-3/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-rateincreasetimerns-1](cases/screen-rateincreasetimerns-1/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-rateincreasetimerns-2](cases/screen-rateincreasetimerns-2/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-rateincreasetimerns-3](cases/screen-rateincreasetimerns-3/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-bytecounterthreshold-1](cases/screen-bytecounterthreshold-1/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-bytecounterthreshold-2](cases/screen-bytecounterthreshold-2/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-bytecounterthreshold-3](cases/screen-bytecounterthreshold-3/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-fastrecoverylimit-1](cases/screen-fastrecoverylimit-1/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-fastrecoverylimit-2](cases/screen-fastrecoverylimit-2/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-fastrecoverylimit-3](cases/screen-fastrecoverylimit-3/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-rateai-1](cases/screen-rateai-1/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-rateai-2](cases/screen-rateai-2/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-rateai-3](cases/screen-rateai-3/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-hyperairate-1](cases/screen-hyperairate-1/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-hyperairate-2](cases/screen-hyperairate-2/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-hyperairate-3](cases/screen-hyperairate-3/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-initialrate-1](cases/screen-initialrate-1/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [screen-initialrate-2](cases/screen-initialrate-2/experiment-spec.md) | screen | 64 | 1 | 0 | 1 | skipped | — | — | — | — | — | — | 未判定 |
| [pipeline-pilot-16m](cases/pipeline-pilot-16m/experiment-spec.md) | pipeline-pilot | 16 | 4 | 0 | 1 | success | 1.540 | 60.736 | 60.281 | 1.000000 | 0.999874 | 20 | 否 |
| [pipeline-long-control](cases/pipeline-long-control/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.890 | 80.326 | 84.077 | 0.999907 | 0.996275 | 20 | 否 |
| [pipeline-screen-cnpintervalns-1](cases/pipeline-screen-cnpintervalns-1/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.784 | 66.953 | 68.572 | 1.000000 | 0.999861 | 4 | 否 |
| [pipeline-screen-cnpintervalns-2](cases/pipeline-screen-cnpintervalns-2/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.794 | 79.242 | 83.803 | 0.999895 | 0.996544 | 12 | 否 |
| [pipeline-screen-cnpintervalns-3](cases/pipeline-screen-cnpintervalns-3/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.835 | 92.184 | 96.182 | 0.995759 | 0.978925 | 92 | 是 |
| [pipeline-screen-alphagain-1](cases/pipeline-screen-alphagain-1/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.877 | 79.795 | 84.148 | 0.999982 | 0.999584 | 20 | 否 |
| [pipeline-screen-alphagain-2](cases/pipeline-screen-alphagain-2/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.836 | 79.630 | 84.142 | 0.999971 | 0.999556 | 20 | 否 |
| [pipeline-screen-alphagain-3](cases/pipeline-screen-alphagain-3/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.796 | 80.089 | 83.611 | 0.999817 | 0.995612 | 20 | 否 |
| [pipeline-screen-alphaupdateintervalns-1](cases/pipeline-screen-alphaupdateintervalns-1/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.865 | 83.695 | 87.576 | 0.999988 | 0.999698 | 20 | 否 |
| [pipeline-screen-alphaupdateintervalns-2](cases/pipeline-screen-alphaupdateintervalns-2/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.839 | 82.520 | 85.966 | 1.000000 | 0.999877 | 20 | 否 |
| [pipeline-screen-alphaupdateintervalns-3](cases/pipeline-screen-alphaupdateintervalns-3/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.785 | 80.598 | 84.869 | 0.999997 | 0.999788 | 20 | 否 |
| [pipeline-screen-rateincreasetimerns-1](cases/pipeline-screen-rateincreasetimerns-1/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.853 | 98.103 | 98.109 | 1.000000 | 0.999966 | 9000 | 是 |
| [pipeline-screen-rateincreasetimerns-2](cases/pipeline-screen-rateincreasetimerns-2/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.911 | 92.960 | 95.080 | 0.998560 | 0.986799 | 996 | 是 |
| [pipeline-screen-rateincreasetimerns-3](cases/pipeline-screen-rateincreasetimerns-3/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.902 | 90.785 | 95.859 | 0.992453 | 0.977326 | 92 | 是 |
| [pipeline-screen-bytecounterthreshold-1](cases/pipeline-screen-bytecounterthreshold-1/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.841 | 89.804 | 94.185 | 0.956942 | 0.877510 | 97 | 否 |
| [pipeline-screen-bytecounterthreshold-2](cases/pipeline-screen-bytecounterthreshold-2/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.889 | 79.100 | 94.028 | 0.966240 | 0.893533 | 20 | 否 |
| [pipeline-screen-bytecounterthreshold-3](cases/pipeline-screen-bytecounterthreshold-3/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.826 | 82.209 | 92.074 | 0.998124 | 0.978448 | 20 | 是 |
| [pipeline-screen-fastrecoverylimit-1](cases/pipeline-screen-fastrecoverylimit-1/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.823 | 77.563 | 85.364 | 0.998096 | 0.979112 | 20 | 否 |
| [pipeline-screen-fastrecoverylimit-2](cases/pipeline-screen-fastrecoverylimit-2/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.824 | 78.879 | 83.873 | 0.999924 | 0.997075 | 20 | 否 |
| [pipeline-screen-fastrecoverylimit-3](cases/pipeline-screen-fastrecoverylimit-3/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.875 | 78.704 | 83.451 | 0.999970 | 0.997913 | 20 | 否 |
| [pipeline-screen-rateai-1](cases/pipeline-screen-rateai-1/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.839 | 85.928 | 93.347 | 0.993391 | 0.906732 | 20 | 否 |
| [pipeline-screen-rateai-2](cases/pipeline-screen-rateai-2/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 2.907 | 89.168 | 91.707 | 0.950587 | 0.863360 | 20 | 否 |
| [pipeline-screen-rateai-3](cases/pipeline-screen-rateai-3/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 3.099 | 88.489 | 90.398 | 0.986591 | 0.866398 | 20 | 否 |
| [pipeline-screen-hyperairate-1](cases/pipeline-screen-hyperairate-1/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 3.129 | 80.326 | 84.077 | 0.999907 | 0.996275 | 20 | 否 |
| [pipeline-screen-hyperairate-2](cases/pipeline-screen-hyperairate-2/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 3.159 | 80.326 | 84.077 | 0.999907 | 0.996275 | 20 | 否 |
| [pipeline-screen-hyperairate-3](cases/pipeline-screen-hyperairate-3/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 3.231 | 80.326 | 84.077 | 0.999907 | 0.996275 | 20 | 否 |
| [pipeline-screen-initialrate-1](cases/pipeline-screen-initialrate-1/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 3.171 | 82.824 | 94.722 | 0.982955 | 0.968277 | 0 | 是 |
| [pipeline-screen-initialrate-2](cases/pipeline-screen-initialrate-2/experiment-spec.md) | pipeline-screen | 64 | 16 | 0 | 1 | success | 3.237 | 76.825 | 83.801 | 0.999536 | 0.988281 | 0 | 否 |
| [interact-01](cases/interact-01/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.991 | 98.103 | 98.109 | 1.000000 | 0.999966 | 8712 | 是 |
| [interact-02](cases/interact-02/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.862 | 96.656 | 98.075 | 0.999951 | 0.999072 | 584 | 是 |
| [interact-03](cases/interact-03/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.917 | 89.484 | 95.020 | 0.999861 | 0.999023 | 24 | 是 |
| [interact-04](cases/interact-04/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.937 | 98.103 | 98.109 | 1.000000 | 0.999966 | 7412 | 是 |
| [interact-05](cases/interact-05/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.953 | 90.748 | 98.070 | 0.994348 | 0.991714 | 172 | 是 |
| [interact-06](cases/interact-06/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.934 | 86.522 | 90.666 | 0.999983 | 0.999775 | 20 | 是 |
| [interact-07](cases/interact-07/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 3.003 | 98.103 | 98.109 | 1.000000 | 0.999966 | 8880 | 是 |
| [interact-08](cases/interact-08/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.914 | 96.638 | 97.898 | 0.999959 | 0.999733 | 2182 | 是 |
| [interact-09](cases/interact-09/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.887 | 95.495 | 97.361 | 0.999805 | 0.999112 | 52 | 是 |
| [interact-10](cases/interact-10/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 3.011 | 98.103 | 98.109 | 1.000000 | 0.999966 | 8637 | 是 |
| [interact-11](cases/interact-11/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.897 | 94.196 | 97.997 | 0.999571 | 0.997252 | 736 | 是 |
| [interact-12](cases/interact-12/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.886 | 92.052 | 95.239 | 0.999915 | 0.999150 | 28 | 是 |
| [interact-13](cases/interact-13/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 3.015 | 98.103 | 98.109 | 1.000000 | 0.999966 | 9356 | 是 |
| [interact-14](cases/interact-14/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.969 | 98.103 | 98.109 | 1.000000 | 0.999966 | 8048 | 是 |
| [interact-15](cases/interact-15/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.920 | 96.216 | 97.435 | 0.999837 | 0.999544 | 952 | 是 |
| [interact-16](cases/interact-16/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.937 | 98.103 | 98.109 | 1.000000 | 0.999966 | 8816 | 是 |
| [interact-17](cases/interact-17/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.964 | 96.249 | 97.820 | 0.999799 | 0.999241 | 1896 | 是 |
| [interact-18](cases/interact-18/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.896 | 94.062 | 97.326 | 0.999051 | 0.997606 | 160 | 是 |
| [interact-19](cases/interact-19/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.888 | 97.991 | 98.109 | 1.000000 | 0.999966 | 4651 | 是 |
| [interact-20](cases/interact-20/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.938 | 96.224 | 97.535 | 0.999893 | 0.999519 | 1293 | 是 |
| [interact-21](cases/interact-21/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.947 | 98.103 | 98.109 | 1.000000 | 0.999966 | 8188 | 是 |
| [interact-22](cases/interact-22/experiment-spec.md) | refine | 64 | 16 | 0 | 1 | success | 2.958 | 98.103 | 98.109 | 1.000000 | 0.999966 | 8071 | 是 |
| [confirm-lowpause-long](cases/confirm-lowpause-long/experiment-spec.md) | confirm | 128 | 16 | 0 | 1 | success | 15.981 | 92.078 | 97.574 | 0.999539 | 0.998805 | 24 | 是 |
| [confirm-balanced-long](cases/confirm-balanced-long/experiment-spec.md) | confirm | 128 | 16 | 0 | 1 | success | 14.162 | 94.286 | 97.367 | 0.999813 | 0.998491 | 52 | 是 |
| [confirm-lowpause-staggered](cases/confirm-lowpause-staggered/experiment-spec.md) | confirm | 64 | 16 | 2 | 1 | success | 2.787 | 56.978 | 96.403 | 0.883320 | 0.872145 | 20 | 否 |
| [confirm-balanced-staggered](cases/confirm-balanced-staggered/experiment-spec.md) | confirm | 64 | 16 | 2 | 1 | success | 2.788 | 80.076 | 96.450 | 0.990154 | 0.988725 | 66 | 是 |
| [confirm-fast-staggered](cases/confirm-fast-staggered/experiment-spec.md) | confirm | 64 | 16 | 2 | 1 | success | 2.823 | 98.062 | 98.109 | 1.000000 | 0.999966 | 9004 | 是 |
| [confirm-control-staggered](cases/confirm-control-staggered/experiment-spec.md) | confirm | 64 | 16 | 2 | 1 | success | 2.806 | 67.184 | 83.662 | 0.921620 | 0.895798 | 1 | 否 |
| [confirm-lowpause-short](cases/confirm-lowpause-short/experiment-spec.md) | confirm | 1 | 1 | 0 | 1 | success | 0.044 | 73.691 | 65.700 | 0.999981 | 0.999764 | 24 | 否 |
| [confirm-balanced-short](cases/confirm-balanced-short/experiment-spec.md) | confirm | 1 | 1 | 0 | 1 | success | 0.043 | 97.869 | 98.304 | 1.000000 | 1.000000 | 52 | 是 |
| [ai-100-sync](cases/ai-100-sync/experiment-spec.md) | ai-refine | 64 | 16 | 0 | 1 | success | 3.032 | 92.696 | 96.940 | 0.998806 | 0.996192 | 52 | 是 |
| [ai-200-sync](cases/ai-200-sync/experiment-spec.md) | ai-refine | 64 | 16 | 0 | 1 | success | 2.947 | 94.927 | 96.452 | 0.999441 | 0.998644 | 52 | 是 |
| [ai-400-sync](cases/ai-400-sync/experiment-spec.md) | ai-refine | 64 | 16 | 0 | 1 | success | 2.950 | 93.266 | 95.585 | 0.999438 | 0.997960 | 52 | 是 |
| [ai-800-sync](cases/ai-800-sync/experiment-spec.md) | ai-refine | 64 | 16 | 0 | 1 | success | 2.908 | 93.595 | 94.839 | 0.999288 | 0.996644 | 53 | 是 |
| [ai-100-staggered](cases/ai-100-staggered/experiment-spec.md) | ai-refine | 64 | 16 | 2 | 1 | success | 2.749 | 85.397 | 96.785 | 0.989208 | 0.987815 | 65 | 是 |
| [ai-200-staggered](cases/ai-200-staggered/experiment-spec.md) | ai-refine | 64 | 16 | 2 | 1 | success | 2.815 | 88.488 | 96.346 | 0.988151 | 0.984314 | 84 | 是 |
| [ai-400-staggered](cases/ai-400-staggered/experiment-spec.md) | ai-refine | 64 | 16 | 2 | 1 | success | 2.784 | 91.797 | 95.675 | 0.986284 | 0.979115 | 108 | 是 |
| [ai-800-staggered](cases/ai-800-staggered/experiment-spec.md) | ai-refine | 64 | 16 | 2 | 1 | success | 2.786 | 93.360 | 95.323 | 0.984248 | 0.977279 | 90 | 是 |
| [final-short](cases/final-short/experiment-spec.md) | final-confirm | 1 | 1 | 0 | 1 | success | 0.045 | 97.869 | 98.304 | 1.000000 | 1.000000 | 52 | 是 |
| [final-long](cases/final-long/experiment-spec.md) | final-confirm | 128 | 16 | 0 | 1 | success | 15.564 | 94.117 | 95.772 | 0.999843 | 0.997869 | 52 | 是 |
| [rng-2-control](cases/rng-2-control/experiment-spec.md) | rng-confirm | 64 | 16 | 0 | 2 | success | 2.875 | 77.865 | 83.610 | 0.999777 | 0.995311 | 20 | 否 |
| [rng-2-sync](cases/rng-2-sync/experiment-spec.md) | rng-confirm | 64 | 16 | 0 | 2 | success | 2.888 | 92.466 | 95.625 | 0.998227 | 0.996186 | 52 | 是 |
| [rng-2-staggered](cases/rng-2-staggered/experiment-spec.md) | rng-confirm | 64 | 16 | 2 | 2 | success | 2.760 | 90.578 | 95.542 | 0.986118 | 0.975354 | 102 | 是 |
| [rng-3-control](cases/rng-3-control/experiment-spec.md) | rng-confirm | 64 | 16 | 0 | 3 | success | 2.828 | 79.283 | 82.552 | 0.999806 | 0.994858 | 20 | 否 |
| [rng-3-sync](cases/rng-3-sync/experiment-spec.md) | rng-confirm | 64 | 16 | 0 | 3 | success | 2.945 | 93.453 | 95.563 | 0.999544 | 0.998390 | 52 | 是 |
| [rng-3-staggered](cases/rng-3-staggered/experiment-spec.md) | rng-confirm | 64 | 16 | 2 | 3 | success | 2.760 | 91.915 | 95.683 | 0.982861 | 0.967783 | 106 | 是 |
| [late-long-1](cases/late-long-1/experiment-spec.md) | late-long-confirm | 128 | 16 | 2 | 1 | success | 12.299 | 93.102 | 95.702 | 0.998475 | 0.994554 | 100 | 是 |
| [late-long-2](cases/late-long-2/experiment-spec.md) | late-long-confirm | 128 | 16 | 2 | 2 | success | 13.438 | 92.808 | 95.581 | 0.996581 | 0.992766 | 100 | 是 |
| [late-long-3](cases/late-long-3/experiment-spec.md) | late-long-confirm | 128 | 16 | 2 | 3 | success | 12.592 | 92.879 | 95.544 | 0.994731 | 0.991776 | 102 | 是 |

## 推荐配置的逐流均值

| Case | 统计区间 ms | 流 0 Gbps | 流 1 Gbps | 流 2 Gbps | 流 3 Gbps |
| --- | --- | ---: | ---: | ---: | ---: |
| ai-400-sync | 4.4–17.5 | 24.16828 | 24.03320 | 24.43592 | 22.94761 |
| ai-400-staggered | 7.5–11.8 | 25.61238 | 27.31175 | 19.87417 | 22.87664 |
| final-long | 8.9–35.5 | 24.08202 | 24.21260 | 24.04383 | 23.43405 |
| rng-2-sync | 4.4–17.4 | 24.89864 | 24.86587 | 22.57715 | 23.28292 |
| rng-2-staggered | 7.5–11.7 | 26.48747 | 26.90877 | 20.62824 | 21.51765 |
| rng-3-sync | 4.5–17.7 | 23.99015 | 23.04186 | 24.38982 | 24.14158 |
| rng-3-staggered | 7.4–11.4 | 27.45958 | 26.37005 | 19.61165 | 22.24128 |
| late-long-1 | 11.8–29.0 | 24.90368 | 24.79699 | 23.18527 | 22.81567 |
| late-long-2 | 11.6–28.3 | 25.94558 | 24.26990 | 23.20642 | 22.15862 |
| late-long-3 | 11.6–28.2 | 25.68932 | 25.20175 | 21.26762 | 23.38569 |
