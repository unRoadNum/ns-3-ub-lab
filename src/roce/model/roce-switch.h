// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_SWITCH_H
#define ROCE_SWITCH_H

#include "ns3/ipv4-address.h"
#include "ns3/object.h"
#include "ns3/roce-net-device.h"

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

  protected:
    void DoDispose() override;

  private:
    bool Receive(Ptr<NetDevice> input,
                 Ptr<const Packet> packet,
                 uint16_t protocol,
                 const Address& source);
    void Forward(Ptr<RoceNetDevice> output, Mac48Address nextHop, Ptr<Packet> datagram);

    struct Route
    {
        Ptr<RoceNetDevice> output;
        Mac48Address nextHop;
    };

    std::unordered_map<uint32_t, Route> m_routes;
    std::vector<Ptr<RoceNetDevice>> m_ports;
    std::vector<EventId> m_processing;
    Time m_processingDelay{NanoSeconds(0)};
    TracedCallback<Ptr<const Packet>, uint32_t> m_drop;
};
} // namespace ns3
#endif // ROCE_SWITCH_H
