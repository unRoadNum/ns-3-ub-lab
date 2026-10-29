// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_SWITCH_H
#define ROCE_SWITCH_H

#include "ns3/ipv4-address.h"
#include "ns3/object.h"
#include "ns3/roce-net-device.h"
#include "ns3/ub-pfc.h"
#include "ns3/ub-queue-manager.h"
#include "ns3/ub-routing-process.h"
#include "ns3/ub-switch-allocator.h"
#include "ns3/ub-switch-fabric.h"

#include <array>
#include <string>
#include <unordered_map>
#include <vector>

namespace ns3
{
/** Static IPv4 forwarding. Transit does not interpret RC transport headers. */
class RoceSwitch : public Object
{
  public:
    static TypeId GetTypeId();
    void AddRoute(Ipv4Address destination, Ptr<RoceNetDevice> output, Mac48Address nextHop);
    void AttachPort(Ptr<RoceNetDevice> port);
    static uint32_t MapPriorityToTrafficClass(uint8_t priority);
    void SetDscpPriority(uint8_t dscp, uint8_t priority);
    uint8_t GetDscpPriority(uint8_t dscp) const;
    void SetPfcEnabled(bool enabled);

    bool GetPfcEnabled() const
    {
        return m_pfcEnabled;
    }

    void SetPfcDecisionHook(Ptr<UbPfcDecisionHook> hook);
    UbPfcDecision EvaluatePfc(uint32_t input, uint8_t priority) const;
    uint64_t GetOutputPriorityBytes(uint32_t output, uint8_t priority) const;

    Ptr<UbSwitchFabric> GetFabric() const
    {
        return m_fabric;
    }

    Ptr<UbQueueManager> GetQueueManager() const
    {
        return m_queueManager;
    }

    uint64_t GetIngressHeadroomBytes(uint32_t input, uint8_t priority) const;
    bool CanAdmitIngress(uint32_t input, uint8_t priority, uint32_t bytes) const;
    bool CanAcceptOutput(uint32_t output, uint32_t bytes) const;
    bool IsSourceLimited(Ptr<UbIngressQueue> source) const;
    bool EnqueueOutput(uint32_t output, uint32_t input, uint32_t trafficClass, Ptr<Packet> packet);
    void CommitOutput(Ptr<UbIngressQueue> source,
                      uint32_t input,
                      uint32_t trafficClass,
                      Ptr<Packet> packet,
                      uint32_t accountingBytes);
    bool HasQueuedPackets(uint32_t output) const;
    void NotifyAllocationFinish(uint32_t output);
    void TxReady(uint32_t output);
    uint64_t GetOutputEgressBytes(uint32_t output) const;
    void NotifyEgressDequeued(uint32_t bytes);

  protected:
    void DoDispose() override;

  private:
    bool Receive(Ptr<NetDevice> input,
                 Ptr<const Packet> packet,
                 uint16_t protocol,
                 const Address& source);
    void InitializeFabric();
    void UpdatePfc(bool refresh = false);
    void MaybeMarkPacket(uint32_t output, uint32_t trafficClass, Ptr<Packet> packet);
    void AdmitPacket(uint32_t input,
                     uint32_t output,
                     uint32_t trafficClass,
                     Ptr<Packet> datagram,
                     uint32_t accountingBytes);

    struct Route
    {
        Ptr<RoceNetDevice> output;
        Mac48Address nextHop;
    };

    std::unordered_map<uint32_t, Route> m_routes;
    std::vector<Ptr<RoceNetDevice>> m_ports;
    Ptr<UbRoutingProcess> m_routingProcess;
    Ptr<UbSwitchAllocator> m_allocator;
    Ptr<UbQueueManager> m_queueManager;
    Ptr<UbSwitchFabric> m_fabric;
    bool m_ecnEnabled{false};
    uint32_t m_kminBytes{5 * 1024};
    uint32_t m_kmaxBytes{200 * 1024};
    double m_pmax{0.01};
    Ptr<UniformRandomVariable> m_ecnRandom;
    TracedCallback<uint32_t, uint32_t, uint64_t, double> m_ecnMarked;
    uint32_t m_trafficClassCount{9};
    std::string m_scheduler{"SP"};
    std::array<uint8_t, 64> m_dscpPriority{};
    Ptr<UbPfcDecisionHook> m_pfcDecisionHook;
    bool m_pfcEnabled{false};
    bool m_updatingPfc{false};
    std::string m_pfcMode{"FIXED"};
    uint32_t m_pfcXoffBytes{64 * 1024};
    uint32_t m_pfcXonBytes{32 * 1024};
    uint16_t m_pfcQuanta{65535};
    Time m_pfcRefreshInterval{MicroSeconds(50)};
    EventId m_pfcRefresh;
    std::vector<std::array<bool, 8>> m_pfcAdvertised;
    std::vector<EventId> m_processing;
    Time m_processingDelay{NanoSeconds(0)};
    TracedCallback<Ptr<const Packet>, uint32_t> m_drop;
};
} // namespace ns3
#endif // ROCE_SWITCH_H
