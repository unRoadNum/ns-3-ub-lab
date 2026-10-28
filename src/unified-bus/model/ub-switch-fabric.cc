// SPDX-License-Identifier: GPL-2.0-only
#include "ub-switch-fabric.h"

#include "ns3/ub-queue-manager.h"
#include "ns3/ub-switch-allocator.h"

#include <algorithm>

namespace ns3
{
NS_OBJECT_ENSURE_REGISTERED(UbSwitchFabric);

TypeId
UbSwitchFabric::GetTypeId()
{
    static TypeId tid = TypeId("ns3::UbSwitchFabric")
                            .SetParent<Object>()
                            .SetGroupName("UnifiedBus")
                            .AddConstructor<UbSwitchFabric>();
    return tid;
}

void
UbSwitchFabric::ConfigureVoqs(uint32_t outputCount, uint32_t trafficClassCount)
{
    NS_ABORT_MSG_IF(!m_voqGroups.empty(), "Switch fabric VOQs are already configured");
    m_outputCount = outputCount;
    m_trafficClassCount = trafficClassCount;
    m_voqGroups.resize(static_cast<size_t>(outputCount) * trafficClassCount);
}

UbSwitchFabric::VoqGroupKey
UbSwitchFabric::BuildVoqGroupKey(uint32_t output, uint32_t trafficClass) const
{
    NS_ABORT_MSG_IF(output >= m_outputCount || trafficClass >= m_trafficClassCount,
                    "VOQ group coordinates exceed fabric dimensions");
    return static_cast<VoqGroupKey>(output) * m_trafficClassCount + trafficClass;
}

Ptr<UbPacketQueue>
UbSwitchFabric::GetOrCreateVoq(uint32_t output,
                               uint32_t trafficClass,
                               uint32_t input,
                               Ptr<UbSwitchAllocator> allocator)
{
    NS_ABORT_MSG_IF(input >= m_outputCount || allocator == nullptr,
                    "VOQ requires a valid input and allocator");
    auto& group = m_voqGroups.at(static_cast<size_t>(BuildVoqGroupKey(output, trafficClass)));
    for (const auto& entry : group)
    {
        if (entry.inPort == input)
        {
            return entry.queue;
        }
    }
    Ptr<UbPacketQueue> queue = CreateObject<UbPacketQueue>();
    queue->SetOutPortId(output);
    queue->SetIngressPriority(trafficClass);
    queue->SetInPortId(input);
    allocator->RegisterUbIngressQueue(queue, output, trafficClass);
    auto position = std::lower_bound(
        group.begin(),
        group.end(),
        input,
        [](const VoqEntry& entry, uint32_t inPort) { return entry.inPort < inPort; });
    group.insert(position, {input, queue});
    return queue;
}

bool
UbSwitchFabric::CompleteIngressProcessing(Ptr<Packet> packet,
                                          uint32_t input,
                                          uint32_t output,
                                          uint32_t trafficClass,
                                          uint32_t explicitAccountingBytes)
{
    if (packet == nullptr || m_queueManager == nullptr || m_allocator == nullptr)
    {
        return false;
    }
    // Accounting traces are synchronous and may dispose the owning switch/fabric.
    Ptr<UbSwitchFabric> keepAlive(this);
    auto manager = m_queueManager;
    const uint32_t bytes =
        explicitAccountingBytes == 0 ? packet->GetSize() : explicitAccountingBytes;
    manager->MoveInPortProcessingToVoq(input, output, trafficClass, bytes);
    if (m_queueManager == nullptr || m_allocator == nullptr)
    {
        return false;
    }
    GetOrCreateVoq(output, trafficClass, input, m_allocator)->Push(packet, explicitAccountingBytes);
    return true;
}

const Ptr<UbPacketQueue>*
UbSwitchFabric::FindVoq(VoqGroupKey group, uint32_t input) const
{
    if (group >= m_voqGroups.size())
    {
        return nullptr;
    }
    const auto& entries = m_voqGroups[static_cast<size_t>(group)];
    for (const auto& entry : entries)
    {
        if (entry.inPort == input)
        {
            return &entry.queue;
        }
    }
    return nullptr;
}

const std::vector<UbSwitchFabric::VoqEntry>&
UbSwitchFabric::GetVoqGroup(VoqGroupKey group) const
{
    return m_voqGroups.at(static_cast<size_t>(group));
}

bool
UbSwitchFabric::RemoveVoq(VoqGroupKey group, uint32_t input, Ptr<UbPacketQueue> queue)
{
    auto& entries = m_voqGroups.at(static_cast<size_t>(group));
    const auto oldSize = entries.size();
    entries.erase(std::remove_if(entries.begin(),
                                 entries.end(),
                                 [input, queue](const VoqEntry& entry) {
                                     return entry.inPort == input && entry.queue == queue;
                                 }),
                  entries.end());
    return entries.size() + 1 == oldSize;
}

void
UbSwitchFabric::SetAllocator(Ptr<UbSwitchAllocator> allocator)
{
    m_allocator = allocator;
}

Ptr<UbSwitchAllocator>
UbSwitchFabric::GetAllocator() const
{
    return m_allocator;
}

void
UbSwitchFabric::SetQueueManager(Ptr<UbQueueManager> manager)
{
    m_queueManager = manager;
}

Ptr<UbQueueManager>
UbSwitchFabric::GetQueueManager() const
{
    return m_queueManager;
}

void
UbSwitchFabric::Shutdown()
{
    for (auto& group : m_voqGroups)
    {
        group.clear();
    }
    m_voqGroups.clear();
    m_allocator = nullptr;
    m_queueManager = nullptr;
}

void
UbSwitchFabric::DoDispose()
{
    Shutdown();
    Object::DoDispose();
}
} // namespace ns3
