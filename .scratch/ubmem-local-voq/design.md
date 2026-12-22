# UBMem 端侧本地 VOQ 出口记账

端侧本地业务 VOQ 在入队和出队时同步更新对应出口、优先级的占用及该出口的总占用。AR 通过原有的 QueueManager 查询获取完整负载。转发准入、控制帧记账和 CBFC 信用返还沿用现有路径。

复现步骤、验收条件和代码位置见 [工单 01](issues/01-account-local-voq-bytes.md)。
