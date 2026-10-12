// SPDX-License-Identifier: GPL-2.0-only
#include "ub-packet-format.h"

#include "ns3/abort.h"

namespace ns3::UbPacketFormat
{
void
PrependLink(Ptr<Packet> packet, const Link& fields)
{
    NS_ABORT_MSG_IF(fields.config != UbDatalinkHeaderConfig::CONTROL && fields.packetVl == 0,
                    "Unified-bus reserves priority 0 for locally generated control frames in the "
                    "simulator model. Data packets must use priority 1..15.");
    UbDatalinkPacketHeader header;
    header.SetCredit(fields.credit);
    header.SetACK(fields.ack);
    header.SetCreditTargetVL(fields.creditTargetVl);
    header.SetPacketVL(fields.packetVl);
    header.SetRoutingType(fields.routingType);
    header.SetConfig(static_cast<uint8_t>(fields.config));
    packet->AddHeader(header);
}

} // namespace ns3::UbPacketFormat
