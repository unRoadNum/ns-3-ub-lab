// SPDX-License-Identifier: GPL-2.0-only
#include "ub-switch-output.h"

#include "ns3/ub-switch-allocator.h"

namespace ns3
{
NS_OBJECT_ENSURE_REGISTERED(UbSwitchOutput);

TypeId
UbSwitchOutput::GetTypeId()
{
    static TypeId tid =
        TypeId("ns3::UbSwitchOutput").SetParent<Object>().SetGroupName("UnifiedBus");
    return tid;
}

void
UbSwitchOutput::Configure(uint32_t outputId,
                          uint32_t trafficClassCount,
                          CapacityQuery capacityQuery,
                          SourceLimitQuery sourceLimitQuery,
                          Enqueue enqueue,
                          Commit commit,
                          HasQueued hasQueued,
                          AllocationFinish allocationFinish)
{
    NS_ABORT_MSG_IF(capacityQuery.IsNull() || sourceLimitQuery.IsNull() || enqueue.IsNull() ||
                        commit.IsNull() || hasQueued.IsNull() || allocationFinish.IsNull(),
                    "Switch output requires complete callbacks");
    m_outputId = outputId;
    m_trafficClassCount = trafficClassCount;
    m_capacityQuery = capacityQuery;
    m_sourceLimitQuery = sourceLimitQuery;
    m_enqueue = enqueue;
    m_commit = commit;
    m_hasQueued = hasQueued;
    m_allocationFinish = allocationFinish;
}

void
UbSwitchOutput::TriggerAllocator()
{
    if (m_allocator != nullptr)
    {
        m_allocator->TriggerOutputAllocator(Ptr<UbSwitchOutput>(this));
    }
}

void
UbSwitchOutput::ScheduleTriggerAllocator()
{
    if (m_allocator != nullptr)
    {
        m_allocator->ScheduleTriggerOutputAllocator(Ptr<UbSwitchOutput>(this));
    }
}

void
UbSwitchOutput::DoDispose()
{
    m_allocator = nullptr;
    m_capacityQuery = CapacityQuery();
    m_sourceLimitQuery = SourceLimitQuery();
    m_enqueue = Enqueue();
    m_commit = Commit();
    m_hasQueued = HasQueued();
    m_allocationFinish = AllocationFinish();
    Object::DoDispose();
}
} // namespace ns3
