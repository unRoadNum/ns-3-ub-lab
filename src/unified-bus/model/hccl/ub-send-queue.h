// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_SEND_QUEUE_H
#define UB_SEND_QUEUE_H

#include <queue>
#include "ns3/core-module.h"

namespace ns3 {
class UbSendQueueElement;

/**
 * @brief 管理多个hccl任务
 */
class UbSendQueue : public Object {
public:
    UbSendQueue() = default;
    static TypeId GetTypeId(void);
    UbSendQueue(uint32_t nodeId, uint32_t sqId);
    virtual ~UbSendQueue();

    void Trigger();
    void AddSqe(Ptr<UbSendQueueElement>);
    void SetSqId(uint32_t sqId);
    bool IsCompleted();
    uint32_t GetSqId();
    void OnSqeCompleted(uint32_t sqeId);
    void HandleLocalWait(uint32_t topicId);
    void ExecSqe(Ptr<UbSendQueueElement> sqe);
    void HandleLocalPost(uint32_t topicId);
    void Post();
    void Wait();

private:
    uint32_t m_nodeId;
    uint32_t m_sqId;
    std::queue<Ptr<UbSendQueueElement>> m_elementQueue;
    std::unordered_map<uint32_t, Ptr<UbSendQueueElement>> m_runningSqe;
    bool m_waiting = false;
    int m_unCompletedSqes = 0;
};

}

#endif