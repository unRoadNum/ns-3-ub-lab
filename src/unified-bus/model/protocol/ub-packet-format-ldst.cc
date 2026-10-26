// SPDX-License-Identifier: GPL-2.0-only
#include "ub-packet-format.h"

namespace ns3::UbPacketFormat
{
namespace
{
struct NetworkHeaders
{
    UbCna16NetworkHeader cna16;
    UbCna24NetworkHeader cna24;
    bool isCna24{false};
};

template <typename Header>
UbLdstNetworkFields
NetworkFields(const Header& header, uint8_t config)
{
    UbLdstNetworkFields fields;
    fields.source = DecodeLdstAddress(config, header.GetScna());
    fields.destination = DecodeLdstAddress(config, header.GetDcna());
    fields.lb = header.GetLb();
    fields.serviceLevel = header.GetServiceLevel();
    return fields;
}

UbLdstNetworkFields
RemoveNetwork(Ptr<Packet> packet, uint8_t config, NetworkHeaders& headers)
{
    headers.isCna24 = config == 7;
    if (headers.isCna24)
    {
        packet->RemoveHeader(headers.cna24);
        return NetworkFields(headers.cna24, config);
    }
    packet->RemoveHeader(headers.cna16);
    return NetworkFields(headers.cna16, config);
}

void
RestoreNetwork(Ptr<Packet> packet, const NetworkHeaders& headers)
{
    if (headers.isCna24)
    {
        packet->AddHeader(headers.cna24);
    }
    else
    {
        packet->AddHeader(headers.cna16);
    }
}

template <typename Header>
void
AddNetwork(Ptr<Packet> packet, const UbLdstNetworkFields& fields, uint32_t scna, uint32_t dcna,
            uint8_t nlp)
{
    Header header;
    header.SetScna(scna);
    header.SetDcna(dcna);
    header.SetLb(fields.lb);
    header.SetServiceLevel(fields.serviceLevel);
    header.SetNlp(nlp);
    packet->AddHeader(header);
}
} // namespace

void
PrependLdstNetwork(Ptr<Packet> packet, const UbLdstNetworkFields& fields,
                    UbDatalinkHeaderConfig config)
{
    uint32_t scna = 0;
    uint32_t dcna = 0;
    NS_ABORT_MSG_IF(
        !TryEncodeLdstAddress(static_cast<uint8_t>(config), fields.source, scna) ||
            !TryEncodeLdstAddress(static_cast<uint8_t>(config), fields.destination, dcna),
        "LDST address cannot be encoded for HeaderConfig " << unsigned(config));
    if (config == UbDatalinkHeaderConfig::PACKET_CNA24)
    {
        AddNetwork<UbCna24NetworkHeader>(packet, fields, scna, dcna, UB_CNA_NLP_LDST_BYPASS);
    }
    else
    {
        AddNetwork<UbCna16NetworkHeader>(packet, fields, scna, dcna, 0);
    }
}

UbLdstNetworkFields
ConsumeLdstNetwork(Ptr<Packet> packet, uint8_t config)
{
    NetworkHeaders headers;
    return RemoveNetwork(packet, config, headers);
}

uint32_t
GetLdstSize(const LdstPacket& description)
{
    const uint32_t networkBytes = description.link.config == UbDatalinkHeaderConfig::PACKET_CNA24
                                      ? UbCna24NetworkHeader().GetSerializedSize()
                                      : UbCna16NetworkHeader().GetSerializedSize();
    const uint32_t transactionBytes = description.response
                                          ? UbCompactAckTransactionHeader().GetSerializedSize()
                                          : UbCompactTransactionHeader().GetSerializedSize() +
                                                UbCompactMAExtTah().GetSerializedSize();
    return description.payloadBytes + UbDatalinkPacketHeader().GetSerializedSize() + networkBytes +
           transactionBytes;
}

void
EncodeLdst(Ptr<Packet> packet, const LdstPacket& description)
{
    if (description.response)
    {
        UbCompactAckTransactionHeader transaction;
        transaction.SetUbTransactionOpcode(description.opcode);
        transaction.SetIniTaSsn(description.requestId);
        packet->AddHeader(transaction);
    }
    else
    {
        UbCompactMAExtTah memory;
        memory.SetLength(description.encodedLength);
        if (description.physicalAddress)
        {
            memory.SetVirtualAddress(*description.physicalAddress);
        }
        UbCompactTransactionHeader transaction;
        transaction.SetUbTransactionOpcode(description.opcode);
        transaction.SetIniTaSsn(description.requestId);
        packet->AddHeader(memory);
        packet->AddHeader(transaction);
    }
    PrependLdstNetwork(packet, description.network, description.link.config);
    PrependLink(packet, description.link);
}

void
ParseLdstPrefix(Ptr<Packet> packet, LdstPrefix& parsed)
{
    packet->RemoveHeader(parsed.datalinkPacketHeader);
    NetworkHeaders network;
    parsed.network = RemoveNetwork(packet, parsed.datalinkPacketHeader.GetConfig(), network);
    packet->RemoveHeader(parsed.dummyTransactionHeader);
    packet->AddHeader(parsed.dummyTransactionHeader);
    RestoreNetwork(packet, network);
    packet->AddHeader(parsed.datalinkPacketHeader);
}

namespace
{
void
ReadLdstRequest(Ptr<Packet> packet, LdstRequestParsed& parsed, bool restore)
{
    const uint32_t wireBytes = packet->GetSize();
    packet->RemoveHeader(parsed.link);
    NetworkHeaders network;
    parsed.network = RemoveNetwork(packet, parsed.link.GetConfig(), network);
    packet->RemoveHeader(parsed.transaction);
    parsed.tracePacketSize = packet->GetSize();
    packet->RemoveHeader(parsed.memory);
    parsed.headerBytes = wireBytes - packet->GetSize();
    if (restore)
    {
        packet->AddHeader(parsed.memory);
        packet->AddHeader(parsed.transaction);
        RestoreNetwork(packet, network);
        packet->AddHeader(parsed.link);
    }
}

void
ReadLdstResponse(Ptr<Packet> packet, LdstResponseParsed& parsed, bool restore)
{
    const uint32_t wireBytes = packet->GetSize();
    UbDatalinkPacketHeader link;
    packet->RemoveHeader(link);
    NetworkHeaders network;
    parsed.network = RemoveNetwork(packet, link.GetConfig(), network);
    packet->RemoveHeader(parsed.transaction);
    parsed.headerBytes = wireBytes - packet->GetSize();
    if (restore)
    {
        packet->AddHeader(parsed.transaction);
        RestoreNetwork(packet, network);
        packet->AddHeader(link);
    }
}
} // namespace

void
ParseLdstRequest(Ptr<Packet> packet, LdstRequestParsed& parsed)
{
    ReadLdstRequest(packet, parsed, true);
}

void
ParseLdstResponse(Ptr<Packet> packet, LdstResponseParsed& parsed)
{
    ReadLdstResponse(packet, parsed, true);
}

void
ConsumeLdstRequest(Ptr<Packet> packet, LdstRequestParsed& parsed)
{
    ReadLdstRequest(packet, parsed, false);
}

void
ConsumeLdstResponse(Ptr<Packet> packet, LdstResponseParsed& parsed)
{
    ReadLdstResponse(packet, parsed, false);
}
} // namespace ns3::UbPacketFormat
