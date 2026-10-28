// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_SWITCH_FABRIC_H
#define UB_SWITCH_FABRIC_H

#include "ns3/object.h"
#include "ns3/ub-ingress-queue.h"

#include <cstddef>
#include <cstdint>
#include <vector>

namespace ns3
{
class UbQueueManager;
class UbSwitchAllocator;

/** Shared VOQ and accounting owner used by UB and protocol adapters. */
class UbSwitchFabric : public Object
{
  public:
    using VoqGroupKey = uint64_t;

    struct VoqEntry
    {
        uint32_t inPort;
        Ptr<UbPacketQueue> queue;
    };

    static TypeId GetTypeId();
    void ConfigureVoqs(uint32_t outputCount, uint32_t trafficClassCount);
    Ptr<UbPacketQueue> GetOrCreateVoq(uint32_t output,
                                      uint32_t trafficClass,
                                      uint32_t input,
                                      Ptr<UbSwitchAllocator> allocator);
    /** Move processing bytes into the VOQ, preserving accounting-before-enqueue trace order.
     *  Zero explicit bytes retains UB's original packet/control length convention.
     *  Returns false if a synchronous accounting trace disposes the fabric.
     */
    bool CompleteIngressProcessing(Ptr<Packet> packet,
                                   uint32_t input,
                                   uint32_t output,
                                   uint32_t trafficClass,
                                   uint32_t explicitAccountingBytes = 0);
    const Ptr<UbPacketQueue>* FindVoq(VoqGroupKey group, uint32_t input) const;
    const std::vector<VoqEntry>& GetVoqGroup(VoqGroupKey group) const;
    bool RemoveVoq(VoqGroupKey group, uint32_t input, Ptr<UbPacketQueue> queue);

    const std::vector<std::vector<VoqEntry>>& GetVoqGroups() const
    {
        return m_voqGroups;
    }

    uint32_t GetOutputCount() const
    {
        return m_outputCount;
    }

    uint32_t GetTrafficClassCount() const
    {
        return m_trafficClassCount;
    }

    VoqGroupKey BuildVoqGroupKey(uint32_t output, uint32_t trafficClass) const;

    /** Release fabric resources when its owner closes, including from an aggregated DoDispose. */
    void Shutdown();
    void SetAllocator(Ptr<UbSwitchAllocator> allocator);
    Ptr<UbSwitchAllocator> GetAllocator() const;
    void SetQueueManager(Ptr<UbQueueManager> manager);
    Ptr<UbQueueManager> GetQueueManager() const;

  protected:
    void DoDispose() override;

  private:
    uint32_t m_outputCount{0};
    uint32_t m_trafficClassCount{0};
    std::vector<std::vector<VoqEntry>> m_voqGroups;
    Ptr<UbSwitchAllocator> m_allocator;
    Ptr<UbQueueManager> m_queueManager;
};
} // namespace ns3

#endif // UB_SWITCH_FABRIC_H
