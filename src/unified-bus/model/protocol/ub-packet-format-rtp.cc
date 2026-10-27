// SPDX-License-Identifier: GPL-2.0-only
#include "ub-packet-format.h"

#include <algorithm>
#include <stdexcept>
#include "ns3/assert.h"

namespace ns3::UbPacketFormat
{
namespace
{
UbTaHeaderPlan
DataPlan(UbTransactionOpcode layoutOpcode, bool response, const UbTransactionFields& fields)
{
    const auto* rule = FindTransactionRule(layoutOpcode);
    if (rule == nullptr)
    {
        return {};
    }
    return response ? UbTaHeaderPlan::ForResponse(*rule)
                    : UbTaHeaderPlan::ForRequest(*rule, DeclareRequestHeaderPresence(*rule, fields));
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
    // Observation ends at TP: leave it in place and restore only the outer headers.
    packet->RemoveHeader(parsed.datalinkPacketHeader);
    packet->RemoveHeader(parsed.networkHeader);
    packet->RemoveHeader(parsed.ipv4Header);
    packet->RemoveHeader(parsed.udpHeader);
    packet->PeekHeader(parsed.transportHeader);
    packet->AddHeader(parsed.udpHeader);
    packet->AddHeader(parsed.ipv4Header);
    packet->AddHeader(parsed.networkHeader);
    packet->AddHeader(parsed.datalinkPacketHeader);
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
                    packet->PeekHeader(parsed.transportHeader);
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
GetRtpDataSize(uint32_t payloadBytes,
               UbTransactionOpcode layoutOpcode,
               bool response,
               const UbTransactionFields& fields)
{
    return payloadBytes + UbTransportHeader().GetSerializedSize() +
           UdpHeader().GetSerializedSize() + Ipv4Header().GetSerializedSize() +
           UbIpBasedNetworkHeader().GetSerializedSize() + UbDatalinkPacketHeader().GetSerializedSize() +
           GetFullTaHeaderBytes(DataPlan(layoutOpcode, response, fields), fields);
}

void
EncodeRtpData(Ptr<Packet> packet, const RtpData& description)
{
    const auto plan = DataPlan(description.response ? description.requestOpcode : description.opcode,
                               description.response, description.fields);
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
    const auto result = ConsumeRtpDataBase(packet, parsed);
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

UbTaDecodeResult
ConsumeRtpDataBase(Ptr<Packet> packet, RtpDataBase& parsed)
{
    RemovePrefix(packet, parsed.prefix);
    return DecodeFullTaBase(packet, parsed.transaction);
}
uint32_t
GetRtpResponseSize(const RtpResponse& description)
{
    return UbDatalinkPacketHeader().GetSerializedSize() +
           description.received.networkHeader.GetSerializedSize() +
           Ipv4Header().GetSerializedSize() + description.received.udpHeader.GetSerializedSize() +
           description.received.transportHeader.GetSerializedSize() +
           UbAckTransactionHeader().GetSerializedSize() +
           (description.congestionHeader ? description.congestionHeader->GetSerializedSize() : 0) +
           (description.selectiveAck ? description.selectiveAckHeader->GetSerializedSize() : 0);
}

void
EncodeRtpResponse(Ptr<Packet> packet, const RtpResponse& description)
{
    UbAckTransactionHeader ack;
    ack.SetUbTransactionOpcode(UbTransactionOpcode::TAACK);
    ack.SetIniTaSsn(description.taSsn);
    ack.SetIniRcId(description.rcId);
    UbTransportHeader transport = description.received.transportHeader;
    transport.SetTPOpcode(description.opcode);
    transport.SetRspSt(description.status);
    transport.SetRspInfo(0);
    transport.SetPsn(description.psn);
    transport.SetSrcTpn(description.sourceTpn);
    transport.SetDestTpn(description.destinationTpn);
    packet->AddHeader(ack);
    if (description.selectiveAck)
    {
        NS_ASSERT_MSG(description.selectiveAckHeader.has_value(),
                      "Selective response requires SAETPH.");
        packet->AddHeader(*description.selectiveAckHeader);
    }
    if (description.congestionHeader)
    {
        packet->AddHeader(*description.congestionHeader);
    }
    packet->AddHeader(transport);
    packet->AddHeader(description.received.udpHeader);
    PrependIpv4(packet, description.received.ipv4Header.GetDestination(),
                description.received.ipv4Header.GetSource());
    packet->AddHeader(description.received.networkHeader);
    const auto& link = description.received.datalinkPacketHeader;
    PrependLink(packet, {false, true, link.GetCreditTargetVL(), link.GetPacketVL(),
                        link.GetRoutingType(), UbDatalinkHeaderConfig::PACKET_IPV4});
}

namespace
{
bool
ReadRtpResponse(Ptr<Packet> packet, RtpResponseParsed& parsed, std::string& error, bool restore)
{
    const uint32_t wireBytes = packet->GetSize();
    RtpPrefix prefix;
    RemovePrefix(packet, prefix);
    parsed.transportHeader = prefix.transportHeader;
    parsed.opcode = static_cast<TpOpcode>(parsed.transportHeader.GetTPOpcode());
    parsed.isCnp = parsed.opcode == TpOpcode::TP_OPCODE_CNP;
    parsed.hasCetph = parsed.opcode == TpOpcode::TP_OPCODE_ACK_WITH_CETPH ||
                      parsed.opcode == TpOpcode::TP_OPCODE_SACK_WITH_CETPH;
    parsed.hasSaetph = parsed.opcode == TpOpcode::TP_OPCODE_SACK_WITHOUT_CETPH ||
                       parsed.opcode == TpOpcode::TP_OPCODE_SACK_WITH_CETPH;
    parsed.isTpnak = (parsed.opcode == TpOpcode::TP_OPCODE_ACK_WITHOUT_CETPH ||
                     parsed.opcode == TpOpcode::TP_OPCODE_ACK_WITH_CETPH) &&
                    parsed.transportHeader.GetRspSt() == 3;
    if (parsed.isCnp)
    {
        packet->RemoveHeader(parsed.cnpHeader);
        parsed.headerBytes = wireBytes - packet->GetSize();
        if (restore)
        {
            packet->AddHeader(parsed.cnpHeader);
            RestorePrefix(packet, prefix);
        }
        return true;
    }
    if (parsed.hasCetph)
    {
        packet->RemoveHeader(parsed.congestionHeader);
    }
    if (parsed.hasSaetph)
    {
        try
        {
            packet->RemoveHeader(parsed.selectiveAckHeader);
        }
        catch (const std::invalid_argument& exception)
        {
            error = exception.what();
            if (restore)
            {
                if (parsed.hasCetph)
                {
                    packet->AddHeader(parsed.congestionHeader);
                }
                RestorePrefix(packet, prefix);
            }
            return false;
        }
    }
    packet->RemoveHeader(parsed.ackTransactionHeader);
    parsed.headerBytes = wireBytes - packet->GetSize();
    if (restore)
    {
        packet->AddHeader(parsed.ackTransactionHeader);
        if (parsed.hasSaetph)
        {
            packet->AddHeader(parsed.selectiveAckHeader);
        }
        if (parsed.hasCetph)
        {
            packet->AddHeader(parsed.congestionHeader);
        }
        RestorePrefix(packet, prefix);
    }
    return true;
}
} // namespace

bool
ParseRtpResponse(Ptr<Packet> packet, RtpResponseParsed& parsed, std::string& error)
{
    return ReadRtpResponse(packet, parsed, error, true);
}

bool
ConsumeRtpResponse(Ptr<Packet> packet, RtpResponseParsed& parsed, std::string& error)
{
    return ReadRtpResponse(packet, parsed, error, false);
}

uint32_t
GetRtpCnpSize(const RtpCnp& description)
{
    (void)description;
    return UbCnpExtTph().GetSerializedSize() + UbTransportHeader().GetSerializedSize() +
           UdpHeader().GetSerializedSize() + Ipv4Header().GetSerializedSize() +
           UbIpBasedNetworkHeader().GetSerializedSize() + UbDatalinkPacketHeader().GetSerializedSize();
}

void
EncodeRtpCnp(Ptr<Packet> packet, const RtpCnp& description)
{
    UbCnpExtTph cnpHeader;
    cnpHeader.SetEcn(description.ecn);
    cnpHeader.SetLocation(description.location);
    packet->AddHeader(cnpHeader);

    UbTransportHeader tpHeader;
    tpHeader.SetLastPacket(false);
    tpHeader.SetTPOpcode(TpOpcode::TP_OPCODE_CNP);
    tpHeader.SetNLP(0x0);
    tpHeader.SetSrcTpn(description.sourceTpn);
    tpHeader.SetDestTpn(description.destinationTpn);
    tpHeader.SetAckRequest(0);
    tpHeader.SetErrorFlag(0);
    tpHeader.SetPsn(0);
    tpHeader.SetTpMsn(0);
    packet->AddHeader(tpHeader);

    PrependUdp(packet, description.sourcePort, description.destinationPort);
    PrependIpv4(packet, description.source, description.destination);
    packet->AddHeader(UbIpBasedNetworkHeader());
    PrependLink(packet, description.link);
}

void
ModifyRtpNetwork(Ptr<Packet> packet,
                  const std::function<void(UbIpBasedNetworkHeader&)>& modifier)
{
    UbDatalinkPacketHeader link;
    UbIpBasedNetworkHeader network;
    packet->RemoveHeader(link);
    packet->RemoveHeader(network);
    modifier(network);
    packet->AddHeader(network);
    packet->AddHeader(link);
}

} // namespace ns3::UbPacketFormat
