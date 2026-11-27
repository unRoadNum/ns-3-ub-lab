// SPDX-License-Identifier: GPL-2.0-only
#pragma once

#include "ub-node-test-fixture.h"
#include "ns3/ub-link.h"

namespace
{
using namespace ns3;
constexpr uint32_t kUrmaWriteRegressionSenderTpn = 101;
constexpr uint32_t kUrmaWriteRegressionReceiverTpn = 202;
constexpr auto kUrmaWriteRegressionPriority = UB_PRIORITY_DEFAULT;

struct LocalTpTopology
{
    Ptr<Node> sender;
    Ptr<Node> switch0;
    Ptr<Node> switch1;
    Ptr<Node> receiver;
    Ptr<UbPort> senderPort;
    Ptr<UbPort> switch0DevicePort;
    Ptr<UbPort> switch0CorePort;
    Ptr<UbPort> switch1CorePort;
    Ptr<UbPort> switch1DevicePort;
    Ptr<UbPort> receiverPort;
};

inline LocalTpTopology
BuildLocalTpTopology(bool addReverseRoutes = true,
                     uint32_t leftSystemId = 0,
                     uint32_t rightSystemId = 0)
{
    LocalTpTopology topo;
    topo.sender = CreateObject<Node>(leftSystemId);
    topo.switch0 = CreateObject<Node>(leftSystemId);
    topo.switch1 = CreateObject<Node>(rightSystemId);
    topo.receiver = CreateObject<Node>(rightSystemId);

    InitNode(topo.sender, UB_DEVICE, 1);
    InitNode(topo.switch0, UB_SWITCH, 2);
    InitNode(topo.switch1, UB_SWITCH, 2);
    InitNode(topo.receiver, UB_DEVICE, 1);

    topo.senderPort = DynamicCast<UbPort>(topo.sender->GetDevice(0));
    topo.switch0DevicePort = DynamicCast<UbPort>(topo.switch0->GetDevice(0));
    topo.switch0CorePort = DynamicCast<UbPort>(topo.switch0->GetDevice(1));
    topo.switch1CorePort = DynamicCast<UbPort>(topo.switch1->GetDevice(0));
    topo.switch1DevicePort = DynamicCast<UbPort>(topo.switch1->GetDevice(1));
    topo.receiverPort = DynamicCast<UbPort>(topo.receiver->GetDevice(0));

    Ptr<UbLink> leftLink = CreateObject<UbLink>();
    topo.senderPort->Attach(leftLink);
    topo.switch0DevicePort->Attach(leftLink);

    Ptr<UbLink> coreLink = CreateObject<UbLink>();
    topo.switch0CorePort->Attach(coreLink);
    topo.switch1CorePort->Attach(coreLink);

    Ptr<UbLink> rightLink = CreateObject<UbLink>();
    topo.switch1DevicePort->Attach(rightLink);
    topo.receiverPort->Attach(rightLink);

    AddShortestRoute(topo.sender,
                     topo.receiver->GetId(),
                     topo.receiverPort->GetIfIndex(),
                     topo.senderPort->GetIfIndex());
    AddShortestRoute(topo.switch0,
                     topo.receiver->GetId(),
                     topo.receiverPort->GetIfIndex(),
                     topo.switch0CorePort->GetIfIndex());
    AddShortestRoute(topo.switch1,
                     topo.receiver->GetId(),
                     topo.receiverPort->GetIfIndex(),
                     topo.switch1DevicePort->GetIfIndex());

    if (addReverseRoutes)
    {
        AddShortestRoute(topo.receiver,
                         topo.sender->GetId(),
                         topo.senderPort->GetIfIndex(),
                         topo.receiverPort->GetIfIndex());
        AddShortestRoute(topo.switch1,
                         topo.sender->GetId(),
                         topo.senderPort->GetIfIndex(),
                         topo.switch1CorePort->GetIfIndex());
        AddShortestRoute(topo.switch0,
                         topo.sender->GetId(),
                         topo.senderPort->GetIfIndex(),
                         topo.switch0DevicePort->GetIfIndex());
    }

    return topo;
}

inline void
InstallStaticTpPair(const LocalTpTopology& topo)
{
    Ptr<UbController> senderCtrl = topo.sender->GetObject<UbController>();
    Ptr<UbController> receiverCtrl = topo.receiver->GetObject<UbController>();
    Connection connection;
    connection.ownerNodeId = topo.sender->GetId();
    connection.node1 = topo.sender->GetId();
    connection.port1 = topo.senderPort->GetIfIndex();
    connection.tpn1 = kUrmaWriteRegressionSenderTpn;
    connection.node2 = topo.receiver->GetId();
    connection.port2 = topo.receiverPort->GetIfIndex();
    connection.tpn2 = kUrmaWriteRegressionReceiverTpn;
    connection.priority = kUrmaWriteRegressionPriority;
    connection.metrics = 0;

    Connection existingConnection;
    if (!senderCtrl->GetTpConnManager()->TryGetLocalConnection(topo.sender->GetId(),
                                                               kUrmaWriteRegressionSenderTpn,
                                                               existingConnection))
    {
        senderCtrl->GetTpConnManager()->AddUnilateralConnection(connection, topo.sender->GetId());
    }
    if (!receiverCtrl->GetTpConnManager()->TryGetLocalConnection(topo.receiver->GetId(),
                                                                 kUrmaWriteRegressionReceiverTpn,
                                                                 existingConnection))
    {
        receiverCtrl->GetTpConnManager()->AddUnilateralConnection(connection,
                                                                  topo.receiver->GetId());
    }

    if (!senderCtrl->GetTransportChannelManager()->Contains(kUrmaWriteRegressionSenderTpn))
    {
        Ptr<UbCongestionControl> senderCc = UbCongestionControl::Create(UB_DEVICE);
        senderCtrl->GetTransportChannelManager()->CreateTp(topo.sender->GetId(),
                             topo.receiver->GetId(),
                             topo.senderPort->GetIfIndex(),
                             topo.receiverPort->GetIfIndex(),
                             kUrmaWriteRegressionPriority,
                             kUrmaWriteRegressionSenderTpn,
                             kUrmaWriteRegressionReceiverTpn,
                             senderCc);
    }

    if (!receiverCtrl->GetTransportChannelManager()->Contains(kUrmaWriteRegressionReceiverTpn))
    {
        Ptr<UbCongestionControl> receiverCc = UbCongestionControl::Create(UB_DEVICE);
        receiverCtrl->GetTransportChannelManager()->CreateTp(topo.receiver->GetId(),
                               topo.sender->GetId(),
                               topo.receiverPort->GetIfIndex(),
                               topo.senderPort->GetIfIndex(),
                               kUrmaWriteRegressionPriority,
                               kUrmaWriteRegressionReceiverTpn,
                               kUrmaWriteRegressionSenderTpn,
                               receiverCc);
    }
}

inline void
InstallAdditionalTpPair(const LocalTpTopology& topo, uint32_t senderTpn, uint32_t receiverTpn)
{
    Ptr<UbController> senderController = topo.sender->GetObject<UbController>();
    Ptr<UbController> receiverController = topo.receiver->GetObject<UbController>();
    senderController->GetTransportChannelManager()->CreateTp(topo.sender->GetId(),
                               topo.receiver->GetId(),
                               topo.senderPort->GetIfIndex(),
                               topo.receiverPort->GetIfIndex(),
                               kUrmaWriteRegressionPriority,
                               senderTpn,
                               receiverTpn,
                               UbCongestionControl::Create(UB_DEVICE));
    receiverController->GetTransportChannelManager()->CreateTp(topo.receiver->GetId(),
                                 topo.sender->GetId(),
                                 topo.receiverPort->GetIfIndex(),
                                 topo.senderPort->GetIfIndex(),
                                 kUrmaWriteRegressionPriority,
                                 receiverTpn,
                                 senderTpn,
                                 UbCongestionControl::Create(UB_DEVICE));
}

} // namespace
