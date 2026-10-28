// SPDX-License-Identifier: GPL-2.0-only
#include "roce-queue-pair.h"

#include "ns3/log.h"

namespace ns3
{
NS_OBJECT_ENSURE_REGISTERED(RoceQueuePair);

TypeId
RoceQueuePair::GetTypeId()
{
    static TypeId tid = TypeId("ns3::RoceQueuePair")
                            .SetParent<Object>()
                            .SetGroupName("Roce")
                            .AddConstructor<RoceQueuePair>();
    return tid;
}

void
RoceQueuePair::DoDispose()
{
    m_executionEvent.Cancel();
    for (auto& response : m_responseReplayRecords)
    {
        response.replayExpiryEvent.Cancel();
    }
    for (auto& request : m_requests)
    {
        request.retryEvent.Cancel();
    }
    m_resultReplay.clear();
    m_requests.clear();
    m_incoming = {};
    m_incomingQueue.clear();
    m_execution = {};
    m_executionPending = false;
    m_responseReplayRecords.clear();
    Object::DoDispose();
}
} // namespace ns3
