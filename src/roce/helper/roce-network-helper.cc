// SPDX-License-Identifier: GPL-2.0-only
#include "roce-network-helper.h"

#include "ns3/node.h"
#ifdef NS3_MPI
#include "ns3/mpi-interface.h"
#include "ns3/ub-remote-link.h"
#endif
#include "ns3/ub-port.h"
#include "ns3/ub-switch.h"

namespace ns3
{
Ptr<RoceNetDevice>
RoceNetworkHelper::AddPort(Ptr<Node> node, Mac48Address address, DataRate rate) const
{
    NS_ABORT_MSG_IF(!node || node->GetObject<UbSwitch>(),
                    "RoCE installation requires a RoCE network");
    for (uint32_t i = 0; i < node->GetNDevices(); ++i)
    {
        NS_ABORT_MSG_IF(DynamicCast<UbPort>(node->GetDevice(i)), "Cannot mix UB and RoCE ports");
    }
    Ptr<RoceNetDevice> port = CreateObject<RoceNetDevice>();
    port->SetAddress(address);
    port->SetDataRate(rate);
    node->AddDevice(port);
    return port;
}

Ptr<UbLink>
RoceNetworkHelper::Connect(Ptr<RoceNetDevice> left, Ptr<RoceNetDevice> right, Time delay) const
{
    NS_ABORT_MSG_IF(delay.IsStrictlyNegative(), "Link propagation delay must be nonnegative");
    Ptr<UbLink> link;
#ifdef NS3_MPI
    if (MpiInterface::IsEnabled() &&
        left->GetNode()->GetSystemId() != right->GetNode()->GetSystemId())
    {
        link = CreateObject<UbRemoteLink>();
    }
    else
#endif
    {
        link = CreateObject<UbLink>();
    }
    link->SetAttribute("Delay", TimeValue(delay));
    left->Attach(link);
    right->Attach(link);
    return link;
}

Ptr<RoceSwitch>
RoceNetworkHelper::InstallSwitch(Ptr<Node> node) const
{
    NS_ABORT_MSG_IF(node->GetObject<RoceSwitch>() || node->GetObject<RoceTransportService>() ||
                        node->GetObject<UbSwitch>(),
                    "Node already has a network role");
    Ptr<RoceSwitch> sw = CreateObject<RoceSwitch>();
    node->AggregateObject(sw);
    for (uint32_t i = 0; i < node->GetNDevices(); ++i)
    {
        Ptr<RoceNetDevice> port = DynamicCast<RoceNetDevice>(node->GetDevice(i));
        NS_ABORT_MSG_IF(!port, "RoCE switch requires RoCE ports");
        sw->AttachPort(port);
    }
    return sw;
}

Ptr<RoceTransportService>
RoceNetworkHelper::InstallEndpoint(Ptr<Node> node,
                                   Ptr<RoceNetDevice> device,
                                   Ipv4Address address,
                                   Mac48Address nextHop) const
{
    NS_ABORT_MSG_IF(node->GetObject<RoceSwitch>() || node->GetObject<RoceTransportService>() ||
                        node->GetObject<UbSwitch>(),
                    "Node already has a network role");
    Ptr<RoceTransportService> service = CreateObject<RoceTransportService>();
    node->AggregateObject(service);
    service->Configure(device, address, nextHop);
    return service;
}
} // namespace ns3
