# 大水线与低PFC恢复配置的交互确认

承接高水线和反馈/恢复联合扫描。比较 ECN32/64KiB+PFC128/64KiB、ECN32/64KiB+PFC256/128KiB、ECN64/128KiB+PFC128/64KiB；每组搭配 CNP5us/timer2us/AI40Mbps 与 CNP10us/timer5us/AI40Mbps，各3个RngRun。对照是 recovery 组 ECN64/128KiB+PFC256/128KiB 的相同恢复配置。
目标是确认比原8/16KiB更大的ECN门限下，是否能同时取得≥97Gbps稳定payload、Jain≥0.98、100us分箱p10≥0.95、全部无损完成，以及较少PFC。它是水线/恢复交互研究；不把多个参数同改解释成单变量作用。
固定拓扑、每流128MiB/16流水Write、2ms错峰、100Gbps、PMTU4096、AlphaGain1/16、alpha5us、quanta4096、refresh10us和相同SERIAL observer。保留每例日志/CSV/JSON和所有负结果；观察独立pause区间、累计时间与入口峰值，不能只比较refresh次数。
checkpoint_policy: continue_full_matrix。只执行已登记的18次运行，输出目录互不重叠。新矩阵在执行前登记；不改写既有预测。
