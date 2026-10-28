// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_SWITCH_OUTPUT_H
#define UB_SWITCH_OUTPUT_H

#include "ns3/callback.h"
#include "ns3/net-device.h"
#include "ns3/object.h"
#include "ns3/packet.h"
#include "ns3/ub-ingress-queue.h"
#include "ns3/ub-switch-allocator.h"

namespace ns3
{

/** Protocol-neutral output operations required by the shared switch allocator. */
class UbSwitchOutput : public Object
{
  public:
    using CapacityQuery = Callback<bool, uint32_t>;
    using SourceLimitQuery = Callback<bool, Ptr<UbIngressQueue>>;
    using Enqueue = Callback<bool, uint32_t, uint32_t, Ptr<Packet>>;
    using Commit = Callback<void, Ptr<UbIngressQueue>, uint32_t, uint32_t, Ptr<Packet>, uint32_t>;
    using HasQueued = Callback<bool>;
    using AllocationFinish = Callback<void>;

    static TypeId GetTypeId();

    void Configure(uint32_t outputId,
                   uint32_t trafficClassCount,
                   CapacityQuery capacityQuery,
                   SourceLimitQuery sourceLimitQuery,
                   Enqueue enqueue,
                   Commit commit,
                   HasQueued hasQueued,
                   AllocationFinish allocationFinish);

    uint32_t GetOutputId() const
    {
        return m_outputId;
    }

    uint32_t GetTrafficClassCount() const
    {
        return m_trafficClassCount;
    }

    bool CanAccept(uint32_t bytes) const
    {
        return m_capacityQuery(bytes);
    }

    bool IsSourceLimited(Ptr<UbIngressQueue> source) const
    {
        return m_sourceLimitQuery(source);
    }

    bool TryEnqueue(uint32_t inPort, uint32_t trafficClass, Ptr<Packet> packet)
    {
        return m_enqueue(inPort, trafficClass, packet);
    }

    void CommitSwitchPacket(Ptr<UbIngressQueue> source,
                            uint32_t inPort,
                            uint32_t trafficClass,
                            Ptr<Packet> packet, uint32_t accountingBytes)
    {
        m_commit(source, inPort, trafficClass, packet, accountingBytes);
    }

    bool HasQueuedPackets() const
    {
        return m_hasQueued();
    }

    void NotifyAllocationFinish()
    {
        m_allocationFinish();
    }

    void SetAllocator(Ptr<UbSwitchAllocator> allocator)
    {
        m_allocator = allocator;
    }

    Ptr<UbSwitchAllocator> GetAllocator() const
    {
        return m_allocator;
    }

    void TriggerAllocator();
    void ScheduleTriggerAllocator();

  protected:
    void DoDispose() override;

  private:
    uint32_t m_outputId{0};
    uint32_t m_trafficClassCount{0};
    CapacityQuery m_capacityQuery;
    SourceLimitQuery m_sourceLimitQuery;
    Enqueue m_enqueue;
    Commit m_commit;
    HasQueued m_hasQueued;
    AllocationFinish m_allocationFinish;
    Ptr<UbSwitchAllocator> m_allocator;
};
} // namespace ns3

#endif // UB_SWITCH_OUTPUT_H
