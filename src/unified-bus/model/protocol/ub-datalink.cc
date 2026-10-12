// SPDX-License-Identifier: GPL-2.0-only
#include "ub-datalink.h"
#include "ns3/ub-packet-format.h"

#include <algorithm>

namespace ns3 {
NS_LOG_COMPONENT_DEFINE("UbDataLink");
NS_OBJECT_ENSURE_REGISTERED(UbDataLink);

UbDataLink::UbDataLink() {}

UbDataLink::~UbDataLink() {}

TypeId UbDataLink::GetTypeId()
{
    static TypeId tid = TypeId("ns3::UbDataLink")
        .SetParent<Object>()
        .SetGroupName("UnifiedBus")
        .AddConstructor<UbDataLink>();
    return tid;
}

UbDatalinkControlCreditHeader
UbDataLink::ConsumeCreditHeaderAndRestoreCredits(Ptr<Packet> packet, Ptr<UbPort> port)
{
    UbDatalinkControlCreditHeader header;
    UbPacketFormat::ParseControlCredit(packet, header);
    uint8_t credits[16];
    header.GetAllCreditsVL(credits);
    port->ResetCredits();
    for (int i = 0; i < 16; i++) {
        port->SetCredits(i, credits[i]);
    }
    UbPacketFormat::ConsumeControlCreditHeader(packet);
    return header;
}

UbDatalinkPacketHeader
UbDataLink::RemovePacketHeader(Ptr<Packet> packet)
{
    UbDatalinkPacketHeader header;
    packet->RemoveHeader(header);
    return header;
}

Ptr<Packet>
UbDataLink::BuildControlCreditPacket(const uint8_t credits[16])
{
    Ptr<Packet> p = Create<Packet>(0);
    UbPacketFormat::ControlCredit description;
    std::copy_n(credits, description.credits.size(), description.credits.begin());
    UbPacketFormat::EncodeControlCredit(p, description);
    return p;
}

void
UbDataLink::AddPacketHeader(Ptr<Packet> packet,
                            bool credit,
                            bool ack,
                            uint8_t creditTargetVl,
                            uint8_t packetVl,
                            RoutingType routingType,
                            UbDatalinkHeaderConfig config)
{
    UbPacketFormat::PrependLink(packet, {credit, ack, creditTargetVl, packetVl, routingType, config});
}

} // namespace ns3
