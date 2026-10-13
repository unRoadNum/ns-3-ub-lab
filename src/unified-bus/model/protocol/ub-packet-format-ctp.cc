// SPDX-License-Identifier: GPL-2.0-only
#include "ub-packet-format.h"

#include "ns3/abort.h"

#include <algorithm>

namespace ns3::UbPacketFormat
{
namespace
{
UbTaHeaderPlan
CtpPlan(const CtpData& description)
{
    const auto* rule = FindTransactionRule(description.response ? description.requestOpcode
                                                               : description.opcode);
    NS_ABORT_MSG_IF(rule == nullptr, "CTP packet requires a supported transaction rule");
    return description.response
               ? UbTaHeaderPlan::ForResponse(*rule)
               : UbTaHeaderPlan::ForRequest(*rule,
                                            DeclareRequestHeaderPresence(*rule, description.fields));
}

uint32_t
CtpNthBytes(const CtpData& description, const UbTaHeaderPlan& plan)
{
    return description.payloadBytes + GetFullTaHeaderBytes(plan, description.fields) +
           UbCompactEidHeader().GetSerializedSize() + UbCompactUpiHeader().GetSerializedSize() +
           UbCtpHeader().GetSerializedSize() + UbCna16NetworkHeader().GetSerializedSize();
}

uint8_t
CtpPadding(uint32_t nthBytes)
{
    return static_cast<uint8_t>((4 - nthBytes % 4) % 4);
}

// The count describes only this fixed carrier's successfully removed headers. Keeping the actual
// decoded objects also preserves fields not needed by the endpoint, such as UPI and network CCI.
struct CarrierHeaders
{
    CtpPrefix prefix;
    UbCompactUpiHeader upi;
    uint8_t removed{0};
};

bool
RemoveCarrier(Ptr<Packet> packet, CarrierHeaders& carrier, bool endpoint)
{
    auto& prefix = carrier.prefix;
    const auto remove = [&](Header& header) {
        if (endpoint && packet->GetSize() < header.GetSerializedSize())
        {
            return false;
        }
        if (packet->RemoveHeader(header) == 0)
        {
            return false;
        }
        ++carrier.removed;
        return true;
    };
    if (!remove(prefix.datalinkPacketHeader))
    {
        return false;
    }
    if (endpoint && prefix.datalinkPacketHeader.GetConfig() !=
                        static_cast<uint8_t>(UbDatalinkHeaderConfig::PACKET_CNA16))
    {
        return false;
    }
    prefix.isCna24 = prefix.datalinkPacketHeader.GetConfig() ==
                     static_cast<uint8_t>(UbDatalinkHeaderConfig::PACKET_CNA24);
    if (prefix.isCna24)
    {
        if (!remove(prefix.cna24NetworkHeader))
        {
            return false;
        }
    }
    else if (!remove(prefix.cna16NetworkHeader) ||
             (endpoint && prefix.cna16NetworkHeader.GetNlp() != UB_CNA_NLP_CTPH))
    {
        return false;
    }
    if (!remove(prefix.ctpHeader))
    {
        return false;
    }
    if (prefix.ctpHeader.GetNlp() == UB_CTPH_NLP_UPI16_EID40_TAH)
    {
        return remove(carrier.upi) && remove(prefix.compactEidHeader);
    }
    return !endpoint;
}

void
RestoreCarrier(Ptr<Packet> packet, const CarrierHeaders& carrier)
{
    const auto& prefix = carrier.prefix;
    if (carrier.removed >= 5)
    {
        packet->AddHeader(prefix.compactEidHeader);
    }
    if (carrier.removed >= 4)
    {
        packet->AddHeader(carrier.upi);
    }
    if (carrier.removed >= 3)
    {
        packet->AddHeader(prefix.ctpHeader);
    }
    if (carrier.removed >= 2)
    {
        if (prefix.isCna24)
        {
            packet->AddHeader(prefix.cna24NetworkHeader);
        }
        else
        {
            packet->AddHeader(prefix.cna16NetworkHeader);
        }
    }
    if (carrier.removed >= 1)
    {
        packet->AddHeader(prefix.datalinkPacketHeader);
    }
}

bool
RemoveDataPadding(Ptr<Packet> packet, uint32_t nthBytes, uint32_t padding,
                  Ptr<Packet>& paddingTail, std::string& error)
{
    if (nthBytes % 4 != 0 || padding > 3 || packet->GetSize() < padding)
    {
        error = "invalid carrier padding length";
        return false;
    }
    // Reuse the bounded validation fragment; only observation callers append it again.
    if (padding != 0)
    {
        uint8_t tail[3]{};
        paddingTail = packet->CreateFragment(packet->GetSize() - padding, padding);
        paddingTail->CopyData(tail, padding);
        if (std::any_of(tail, tail + padding, [](uint8_t byte) { return byte != 0; }))
        {
            error = "nonzero carrier padding";
            return false;
        }
        packet->RemoveAtEnd(padding);
    }
    return true;
}

bool
ReadData(Ptr<Packet> packet, const UbTaHeaderPlan* plan, UbFullTaHeader& transaction,
         CtpDataParsed& parsed, std::string& error)
{
    const uint32_t wireBytes = packet->GetSize();
    CarrierHeaders carrier;
    if (!RemoveCarrier(packet, carrier, true))
    {
        RestoreCarrier(packet, carrier);
        return false;
    }
    const uint32_t nthBytes = wireBytes - carrier.prefix.datalinkPacketHeader.GetSerializedSize();
    const uint32_t padding = carrier.prefix.ctpHeader.GetPadding();
    Ptr<Packet> paddingTail;
    if (!RemoveDataPadding(packet, nthBytes, padding, paddingTail, error))
    {
        RestoreCarrier(packet, carrier);
        return false;
    }
    bool success = DecodeFullTaBase(packet, transaction).IsSuccess();
    if (!success)
    {
        error = "truncated full TA base";
    }
    else
    {
        uint32_t extensionBytes = 0;
        if (plan != nullptr)
        {
            success = ParseFullTaExtensions(packet, *plan, parsed.memory, parsed.fields,
                                             extensionBytes).IsSuccess();
        }
        if (success)
        {
            parsed.payloadBytes = packet->GetSize() - extensionBytes;
            parsed.headerBytes = wireBytes - padding - parsed.payloadBytes;
        }
        if (transaction.isResponse)
        {
            packet->AddHeader(transaction.response);
        }
        else
        {
            packet->AddHeader(transaction.request);
        }
    }
    if (paddingTail != nullptr)
    {
        packet->AddAtEnd(paddingTail);
    }
    RestoreCarrier(packet, carrier);
    return success;
}
} // namespace

uint32_t
GetCtpDataSize(const CtpData& description)
{
    const uint32_t nthBytes = CtpNthBytes(description, CtpPlan(description));
    return UbDatalinkPacketHeader().GetSerializedSize() + nthBytes + CtpPadding(nthBytes);
}

void
EncodeCtpData(Ptr<Packet> packet, const CtpData& description)
{
    const auto plan = CtpPlan(description);
    UbFullTaHeader base;
    base.isResponse = description.response;
    base.request.SetUbTransactionOpcode(description.opcode);
    base.request.SetIniTaSsn(description.taSsn);
    base.request.SetIniRcId(description.rcId);
    base.request.SetIniRcType(description.rcType);
    base.response.SetUbTransactionOpcode(description.opcode);
    base.response.SetIniTaSsn(description.taSsn);
    base.response.SetIniRcId(description.rcId);
    base.response.SetIniRcType(description.rcType);
    UbMAExtTah memory;
    memory.SetVirtualAddress(description.remoteAddress);
    memory.SetTokenId(description.remoteTokenId);
    memory.SetLength(description.logicalBytes);
    auto fields = description.fields;
    if (!description.response && IsSendTransaction(description.opcode))
        fields.offset = 0;
    PrependFullTaHeaders(packet, base, plan, memory, fields);

    UbCompactEidHeader eid;
    eid.SetSourceEid(description.sourceEntityId);
    eid.SetDestinationEid(description.destinationEntityId);
    packet->AddHeader(eid);
    UbCompactUpiHeader upi;
    upi.SetUpi(0);
    packet->AddHeader(upi);
    UbCtpHeader transport;
    transport.SetTPOpcode(CtpOpcode::CTP_DATA);
    const uint8_t padding = CtpPadding(CtpNthBytes(description, plan));
    const uint8_t zeroPadding[3]{};
    packet->AddAtEnd(Create<Packet>(zeroPadding, padding));
    transport.SetPadding(padding);
    transport.SetNlp(UB_CTPH_NLP_UPI16_EID40_TAH);
    packet->AddHeader(transport);
    UbCna16NetworkHeader network;
    network.SetScna(description.sourceCna);
    network.SetDcna(description.destinationCna);
    network.SetLb(description.loadBalanceSalt);
    network.SetServiceLevel(description.link.packetVl);
    network.SetNlp(UB_CNA_NLP_CTPH);
    packet->AddHeader(network);
    PrependLink(packet, description.link);
}

void
ParseCtpPrefix(Ptr<Packet> packet, CtpPrefix& parsed)
{
    CarrierHeaders carrier;
    RemoveCarrier(packet, carrier, false);
    parsed = carrier.prefix;
    RestoreCarrier(packet, carrier);
}

bool
ParseCtpCarrier(Ptr<Packet> packet, CtpPrefix& parsed)
{
    CarrierHeaders carrier;
    const bool success = RemoveCarrier(packet, carrier, true);
    parsed = carrier.prefix;
    RestoreCarrier(packet, carrier);
    return success;
}

bool
ConsumeCtpCarrier(Ptr<Packet> packet, CtpPrefix& parsed)
{
    CarrierHeaders carrier;
    const bool success = RemoveCarrier(packet, carrier, true);
    parsed = carrier.prefix;
    return success;
}

uint8_t
ParseCnaNextProtocol(Ptr<Packet> packet, bool cna24)
{
    UbDatalinkPacketHeader link;
    packet->RemoveHeader(link);
    uint8_t nlp;
    if (cna24)
    {
        UbCna24NetworkHeader network;
        packet->RemoveHeader(network);
        nlp = network.GetNlp();
        packet->AddHeader(network);
    }
    else
    {
        UbCna16NetworkHeader network;
        packet->RemoveHeader(network);
        nlp = network.GetNlp();
        packet->AddHeader(network);
    }
    packet->AddHeader(link);
    return nlp;
}

bool
ParseCtpDataBase(Ptr<Packet> packet, UbFullTaHeader& parsed, std::string& error)
{
    CtpDataParsed data;
    return ReadData(packet, nullptr, parsed, data, error);
}

bool
ParseCtpDataExtensions(Ptr<Packet> packet, const UbTaHeaderPlan& plan, CtpDataParsed& parsed)
{
    std::string error;
    UbFullTaHeader transaction;
    return ReadData(packet, &plan, transaction, parsed, error);
}

bool
ConsumeCtpDataBase(Ptr<Packet> packet, const CtpPrefix& carrier, uint32_t wireBytes,
                   UbFullTaHeader& parsed, std::string& error)
{
    const uint32_t nthBytes = wireBytes - carrier.datalinkPacketHeader.GetSerializedSize();
    Ptr<Packet> paddingTail;
    if (!RemoveDataPadding(packet, nthBytes, carrier.ctpHeader.GetPadding(), paddingTail, error))
    {
        return false;
    }
    if (!DecodeFullTaBase(packet, parsed).IsSuccess())
    {
        error = "truncated full TA base";
        return false;
    }
    return true;
}
} // namespace ns3::UbPacketFormat
