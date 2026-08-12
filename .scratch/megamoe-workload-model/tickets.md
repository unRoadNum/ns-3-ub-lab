# MegaMoE workload model tickets

| 编号 | 任务 | 状态 | 阻塞于 |
| --- | --- | --- | --- |
| 01 | 给 COMPUTE 增加 UBPU 计算资源排队 | completed | - |
| 02 | 重写任意 ranks 的 routing-derived MegaMoE 生成器 | completed | 01 |
| 03 | 接入 token block 与 expert wave DAG | completed | 01, 02 |
| 04 | 接入硬件 roofline 计算时间与利用率/HBM 参数 | completed | 01, 02 |
| 05 | 端到端 case smoke、兼容字段和文档验收 | completed | 02, 03, 04 |

执行顺序按阻塞关系从 01 到 05。实现和验收已完成；行为测试、case smoke、reference 文档和本地术语表均已同步。
