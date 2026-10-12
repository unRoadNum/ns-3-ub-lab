// SPDX-License-Identifier: GPL-2.0-only
#include "ub-packet-format.h"

#include <algorithm>

namespace ns3::UbPacketFormat
{
namespace
{
UbTaHeaderPlan
DataPlan(const RtpData& description)
{
    const auto* rule = FindTransactionRule(description.response ? description.requestOpcode
                                                              : description.opcode);
    if (rule == nullptr)
    {
        return {};
    }
    return description.response
               ? UbTaHeaderPlan::ForResponse(*rule)
               : UbTaHeaderPlan::ForRequest(
                     *rule, DeclareRequestHeaderPresence(*rule, description.fields));
}

void
RemovePrefix(Ptr<Packet> packet, RtpPrefix& prefix)
{
    packet->RemoveHeader(prefix.datalinkPacketHeader);
    packet->RemoveHeader(prefix.networkHeader);
    packet->RemoveHeader(prefix.ipv4Header);
    packet->RemoveHeader(prefix.udpHeader);
    packet->RemoveHeader(prefix.transportHeader);
}

void
RestorePrefix(Ptr<Packet> packet, const RtpPrefix& prefix)
{
    packet->AddHeader(prefix.transportHeader);
    packet->AddHeader(prefix.udpHeader);
    packet->AddHeader(prefix.ipv4Header);
    packet->AddHeader(prefix.networkHeader);
    packet->AddHeader(prefix.datalinkPacketHeader);
}

void
RestoreBase(Ptr<Packet> packet, const UbFullTaHeader& base)
{
    if (base.isResponse)
    {
        packet->AddHeader(base.response);
    }
    else
    {
        packet->AddHeader(base.request);
    }
}
} // namespace

void
PrependUdp(Ptr<Packet> packet, uint16_t source, uint16_t destination)
{
    UdpHeader header;
    header.SetDestinationPort(destination);
    header.SetSourcePort(source);
    packet->AddHeader(header);
}

void
PrependIpv4(Ptr<Packet> packet, Ipv4Address source, Ipv4Address destination)
{
    Ipv4Header header;
    header.SetSource(source);
    header.SetDestination(destination);
    header.SetProtocol(0x11);
    header.SetPayloadSize(packet->GetSize());
    header.SetTtl(64);
    header.SetTos(0);
    packet->AddHeader(header);
}

void
ParseRtpPrefix(Ptr<Packet> packet, RtpPrefix& parsed)
{
    RemovePrefix(packet, parsed);
    RestorePrefix(packet, parsed);
}

bool
TryParseRtpPrefix(Ptr<Packet> packet, RtpPrefix& parsed)
{
    // Keep the fault observer's sequential checks. Each successfully removed outer header is
    // restored before returning, including when an inner prefix is truncated.
    if (packet->GetSize() < parsed.datalinkPacketHeader.GetSerializedSize())
    {
        return false;
    }
    UbDatalinkHeader type;
    packet->PeekHeader(type);
    if (type.GetConfig() != static_cast<uint8_t>(UbDatalinkHeaderConfig::PACKET_IPV4))
    {
        return false;
    }
    packet->RemoveHeader(parsed.datalinkPacketHeader);
    bool valid = false;
    if (packet->GetSize() >= parsed.networkHeader.GetSerializedSize())
    {
        packet->RemoveHeader(parsed.networkHeader);
        if (packet->GetSize() >= parsed.ipv4Header.GetSerializedSize())
        {
            packet->RemoveHeader(parsed.ipv4Header);
            if (packet->GetSize() >= parsed.udpHeader.GetSerializedSize())
            {
                packet->RemoveHeader(parsed.udpHeader);
                if (packet->GetSize() >= parsed.transportHeader.GetSerializedSize())
                {
                    packet->RemoveHeader(parsed.transportHeader);
                    packet->AddHeader(parsed.transportHeader);
                    valid = true;
                }
                packet->AddHeader(parsed.udpHeader);
            }
            packet->AddHeader(parsed.ipv4Header);
        }
        packet->AddHeader(parsed.networkHeader);
    }
    packet->AddHeader(parsed.datalinkPacketHeader);
    return valid;
}

uint32_t
GetRtpDataSize(const RtpData& description)
{
    return description.payloadBytes + UbTransportHeader().GetSerializedSize() +
           UdpHeader().GetSerializedSize() + Ipv4Header().GetSerializedSize() +
           description.network.GetSerializedSize() + UbDatalinkPacketHeader().GetSerializedSize() +
           GetFullTaHeaderBytes(DataPlan(description), description.fields);
}

void
EncodeRtpData(Ptr<Packet> packet, const RtpData& description)
{
    const auto plan = DataPlan(description);
    UbMAExtTah memory;
    memory.SetVirtualAddress(description.remoteAddress);
    memory.SetTokenId(description.remoteTokenId);
    memory.SetLength(description.memoryBytes == 0 ? std::max(1u, description.payloadBytes)
                                                  : description.memoryBytes);
    UbFullTaHeader base;
    base.isResponse = description.response;
    if (description.response)
    {
        base.response.SetUbTransactionOpcode(description.opcode);
        base.response.SetIniTaSsn(description.taSsn);
        base.response.SetIniRcType(0x01);
        base.response.SetIniRcId(description.rcId);
    }
    else
    {
        base.request.SetUbTransactionOpcode(description.opcode);
        base.request.SetIniTaSsn(description.taSsn);
        base.request.SetOrder(description.order);
        base.request.SetIniRcType(0x01);
        base.request.SetIniRcId(description.rcId);
    }
    PrependFullTaHeaders(packet, base, plan, memory, description.fields);
    UbTransportHeader transport;
    transport.SetLastPacket(description.lastPacket);
    transport.SetTPOpcode(0x1);
    transport.SetNLP(0x0);
    transport.SetSrcTpn(description.sourceTpn);
    transport.SetDestTpn(description.destinationTpn);
    transport.SetAckRequest(1);
    transport.SetErrorFlag(0);
    transport.SetPsn(description.psn);
    transport.SetTpMsn(description.msn);
    packet->AddHeader(transport);
    PrependUdp(packet, description.sourcePort, description.destinationPort);
    PrependIpv4(packet, description.source, description.destination);
    packet->AddHeader(description.network);
    PrependLink(packet, description.link);
}

UbTaDecodeResult
ParseRtpDataBase(Ptr<Packet> packet, RtpDataBase& parsed)
{
    RemovePrefix(packet, parsed.prefix);
    const auto result = DecodeFullTaBase(packet, parsed.transaction);
    if (result.IsSuccess())
    {
        RestoreBase(packet, parsed.transaction);
    }
    RestorePrefix(packet, parsed.prefix);
    return result;
}

UbTaDecodeResult
ParseRtpDataExtensions(Ptr<Packet> packet, const UbTaHeaderPlan& plan, RtpDataExtensions& parsed)
{
    const uint32_t wireBytes = packet->GetSize();
    RtpPrefix prefix;
    RemovePrefix(packet, prefix);
    UbFullTaHeader base;
    auto result = DecodeFullTaBase(packet, base);
    if (result.IsSuccess())
    {
        uint32_t extensionBytes = 0;
        result = ParseFullTaExtensions(packet, plan, parsed.memory, parsed.fields, extensionBytes);
        if (result.IsSuccess())
        {
            parsed.payloadBytes = packet->GetSize() - extensionBytes;
            parsed.headerBytes = wireBytes - parsed.payloadBytes;
        }
        RestoreBase(packet, base);
    }
    RestorePrefix(packet, prefix);
    return result;
}

void
ConsumeRtpDataHeaders(Ptr<Packet> packet, const RtpDataExtensions& parsed)
{
    packet->RemoveAtStart(parsed.headerBytes);
}
} // namespace ns3::UbPacketFormat
