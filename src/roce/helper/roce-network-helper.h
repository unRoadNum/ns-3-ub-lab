// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_NETWORK_HELPER_H
#define ROCE_NETWORK_HELPER_H

#include "ns3/roce-switch.h"
#include "ns3/roce-transport.h"

namespace ns3
{
/** Installation only; protocol choice is applied to the complete caller-created network. */
class RoceNetworkHelper
{
  public:
    Ptr<RoceNetDevice> AddPort(Ptr<Node> node, Mac48Address address, DataRate rate) const;
    Ptr<UbLink> Connect(Ptr<RoceNetDevice> left, Ptr<RoceNetDevice> right, Time delay) const;
    Ptr<RoceSwitch> InstallSwitch(Ptr<Node> node) const;
    Ptr<RoceTransportService> InstallEndpoint(Ptr<Node> node,
                                              Ptr<RoceNetDevice> device,
                                              Ipv4Address address,
                                              Mac48Address nextHop) const;
};
} // namespace ns3
#endif // ROCE_NETWORK_HELPER_H
