// SPDX-License-Identifier: GPL-2.0-only
#include "ub-packet-format.h"

#include "ns3/abort.h"
#include "ns3/ub-network-address.h"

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

void
ModifyLink(Ptr<Packet> packet,
             const std::function<void(UbDatalinkPacketHeader&)>& modifier)
{
    UbDatalinkPacketHeader header;
    packet->RemoveHeader(header);
    modifier(header);
    packet->AddHeader(header);
}

void
EncodeControlCredit(Ptr<Packet> packet, const ControlCredit& description)
{
    UbDatalinkControlCreditHeader header;
    header.SetAllCreditsVL(description.credits.data());
    header.SetSD(1);
    header.SetType(1);
    packet->AddHeader(header);
}

uint32_t
GetControlCreditSize(const ControlCredit& description)
{
    (void)description;
    return UbDatalinkControlCreditHeader().GetSerializedSize();
}

void
ParseControlCredit(Ptr<Packet> packet, UbDatalinkControlCreditHeader& parsed)
{
    packet->RemoveHeader(parsed);
    packet->AddHeader(parsed);
}

void
ConsumeControlCreditHeader(Ptr<Packet> packet)
{
    packet->RemoveAtStart(UbDatalinkControlCreditHeader().GetSerializedSize());
}

namespace
{
bool
LastAckUsesCna16(const LastAck& description)
{
    return description.sourceNode <= 4095 && description.destinationNode <= 4095;
}

template <typename Header>
bool
ReadLastAckNetwork(Ptr<Packet> packet, LastAck& parsed, uint32_t portMask)
{
    Header header;
    packet->RemoveHeader(header);
    const bool valid = header.GetNlp() == 6 && header.GetServiceLevel() == 1 &&
                       (header.GetScna() & portMask) == 0 && (header.GetDcna() & portMask) == 0;
    if (valid)
    {
        if (portMask == 15)
        {
            parsed.sourceNode = utils::Cna16ToNodeId(header.GetScna());
            parsed.destinationNode = utils::Cna16ToNodeId(header.GetDcna());
        }
        else
        {
            parsed.sourceNode = utils::Cna24ToNodeId(header.GetScna());
            parsed.destinationNode = utils::Cna24ToNodeId(header.GetDcna());
        }
        uint8_t body[4];
        packet->CopyData(body, sizeof(body));
        parsed.receiveNext = (static_cast<uint16_t>(body[0]) << 8) | body[1];
        parsed.destinationPort = (static_cast<uint16_t>(body[2]) << 8) | body[3];
    }
    packet->AddHeader(header);
    return valid;
}
} // namespace

std::array<uint8_t, 4>
EncodeLastAckBody(const LastAck& description)
{
    return {static_cast<uint8_t>(description.receiveNext >> 8),
            static_cast<uint8_t>(description.receiveNext),
            static_cast<uint8_t>(description.destinationPort >> 8),
            static_cast<uint8_t>(description.destinationPort)};
}

uint32_t
GetLastAckSize(const LastAck& description)
{
    return UbDatalinkPacketHeader().GetSerializedSize() + 4 +
           (LastAckUsesCna16(description) ? UbCna16NetworkHeader().GetSerializedSize()
                                         : UbCna24NetworkHeader().GetSerializedSize());
}

void
EncodeLastAck(Ptr<Packet> packet, const LastAck& description)
{
    if (LastAckUsesCna16(description))
    {
        UbCna16NetworkHeader header;
        header.SetScna(utils::NodeIdToCna16(description.sourceNode));
        header.SetDcna(utils::NodeIdToCna16(description.destinationNode));
        header.SetServiceLevel(1);
        header.SetNlp(6);
        packet->AddHeader(header);
    }
    else
    {
        UbCna24NetworkHeader header;
        header.SetScna(utils::NodeIdToCna24(description.sourceNode));
        header.SetDcna(utils::NodeIdToCna24(description.destinationNode));
        header.SetServiceLevel(1);
        header.SetNlp(6);
        packet->AddHeader(header);
    }
    UbDatalinkPacketHeader header;
    header.SetConfig(5);
    header.SetPacketVL(1);
    packet->AddHeader(header);
}

bool
ParseLastAck(Ptr<Packet> packet, LastAck& parsed)
{
    if (packet == nullptr || (packet->GetSize() != 16 && packet->GetSize() != 18))
    {
        return false;
    }
    const bool cna16 = packet->GetSize() == 16;
    UbDatalinkPacketHeader link;
    packet->RemoveHeader(link);
    if (link.GetConfig() != 5 || link.GetPacketVL() != 1)
    {
        packet->AddHeader(link);
        return false;
    }
    LastAck decoded;
    const bool valid = cna16 ? ReadLastAckNetwork<UbCna16NetworkHeader>(packet, decoded, 15)
                             : ReadLastAckNetwork<UbCna24NetworkHeader>(packet, decoded, 255);
    packet->AddHeader(link);
    if (valid)
    {
        parsed = decoded;
    }
    return valid;
}

} // namespace ns3::UbPacketFormat
