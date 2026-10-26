// SPDX-License-Identifier: GPL-2.0-only
#include "roce-switch.h"

#include "ns3/ipv4-header.h"
#include "ns3/log.h"
#include "ns3/node.h"

#include <algorithm>
#include <array>

namespace ns3
{
NS_LOG_COMPONENT_DEFINE("RoceSwitch");
NS_OBJECT_ENSURE_REGISTERED(RoceSwitch);

TypeId
RoceSwitch::GetTypeId()
{
    static TypeId tid =
        TypeId("ns3::RoceSwitch")
            .SetParent<Object>()
            .SetGroupName("Roce")
            .AddConstructor<RoceSwitch>()
            .AddAttribute("InPortProcessingDelay",
                          "Latency before an admitted frame reaches its output.",
                          TimeValue(NanoSeconds(0)),
                          MakeTimeAccessor(&RoceSwitch::m_processingDelay),
                          MakeTimeChecker(Seconds(0)))
            .AddTraceSource("Drop",
                            "Forwarding drop reason: 1 malformed, 2 no route, 3 TTL, 4 buffer.",
                            MakeTraceSourceAccessor(&RoceSwitch::m_drop),
                            "ns3::RoceSwitch::DropCallback");
    return tid;
}

void
RoceSwitch::AttachPort(Ptr<RoceNetDevice> port)
{
    NS_ABORT_MSG_IF(!port || GetObject<Node>() != port->GetNode(),
                    "Switch port must belong to node");
    port->SetReceiveCallback(MakeCallback(&RoceSwitch::Receive, this));
    m_ports.push_back(port);
}

void
RoceSwitch::AddRoute(Ipv4Address destination, Ptr<RoceNetDevice> output, Mac48Address nextHop)
{
    NS_ABORT_MSG_IF(std::find(m_ports.begin(), m_ports.end(), output) == m_ports.end(),
                    "Route requires an installed switch port");
    m_routes[destination.Get()] = {output, nextHop};
}

bool
RoceSwitch::Receive(Ptr<NetDevice>, Ptr<const Packet> input, uint16_t protocol, const Address&)
{
    // Forward IPv4 by its own header fields. RC opcode/QPN remain opaque in transit.
    if (protocol != 0x0800 || input->GetSize() < 20)
    {
        m_drop(input, 1);
        return false;
    }
    std::array<uint8_t, 20> bytes{};
    input->CopyData(bytes.data(), bytes.size());
    uint32_t length = (bytes[2] << 8) | bytes[3];
    if (bytes[0] != 0x45 || length < 20 || length > input->GetSize())
    {
        m_drop(input, 1);
        return false;
    }
    Ptr<Packet> packet = input->Copy();
    packet->RemoveAtEnd(packet->GetSize() - length);
    Ipv4Header ipv4;
    packet->RemoveHeader(ipv4);
    if (ipv4.GetTtl() <= 1)
    {
        m_drop(input, 3);
        return false;
    }
    auto route = m_routes.find(ipv4.GetDestination().Get());
    if (route == m_routes.end())
    {
        m_drop(input, 2);
        return false;
    }
    ipv4.SetTtl(ipv4.GetTtl() - 1);
    ipv4.EnableChecksum();
    packet->AddHeader(ipv4);
    auto [output, nextHop] = route->second;
    m_processing.erase(std::remove_if(m_processing.begin(),
                                      m_processing.end(),
                                      [](const EventId& e) { return !e.IsPending(); }),
                       m_processing.end());
    m_processing.push_back(Simulator::Schedule(m_processingDelay,
                                               &RoceSwitch::Forward,
                                               this,
                                               output,
                                               nextHop,
                                               packet));
    return true;
}

void
RoceSwitch::Forward(Ptr<RoceNetDevice> output, Mac48Address nextHop, Ptr<Packet> datagram)
{
    if (!output->Send(datagram, nextHop, 0x0800))
    {
        m_drop(datagram, 4);
    }
}

void
RoceSwitch::DoDispose()
{
    for (auto& event : m_processing)
    {
        event.Cancel();
    }
    for (auto& port : m_ports)
    {
        port->SetReceiveCallback(NetDevice::ReceiveCallback());
    }
    m_processing.clear();
    m_ports.clear();
    m_routes.clear();
    Object::DoDispose();
}
} // namespace ns3
