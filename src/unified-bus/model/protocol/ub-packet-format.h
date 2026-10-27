// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_PACKET_FORMAT_H
#define UB_PACKET_FORMAT_H

#include "ns3/ipv4-header.h"
#include "ns3/ub-ta-codec.h"
#include "ns3/ub-ldst-packet-utils.h"
#include "ns3/udp-header.h"

#include <functional>
#include <optional>
#include <string>

namespace ns3::UbPacketFormat
{
/** Values for the ordinary LPH. Protocol owners choose credit, VL and routing policy. */
struct Link
{
    bool credit{false};
    bool ack{false};
    uint8_t creditTargetVl{1};
    uint8_t packetVl{1};
    RoutingType routingType{RoutingType::PER_FLOW_ALL_PATHS};
    UbDatalinkHeaderConfig config{UbDatalinkHeaderConfig::PACKET_IPV4};
};

void PrependLink(Ptr<Packet> packet, const Link& fields);
void PrependUdp(Ptr<Packet> packet, uint16_t source, uint16_t destination);
void PrependIpv4(Ptr<Packet> packet, Ipv4Address source, Ipv4Address destination);

/** Full RTP prefix, shared by data and response observers. No packet ownership. */
struct RtpPrefix
{
    UbDatalinkPacketHeader datalinkPacketHeader;
    UbIpBasedNetworkHeader networkHeader;
    Ipv4Header ipv4Header;
    UdpHeader udpHeader;
    UbTransportHeader transportHeader;
};

/** Read from the complete LPH packet and restore its prefix synchronously. */
void ParseRtpPrefix(Ptr<Packet> packet, RtpPrefix& parsed);
/** The fault observer's existing length and CFG checks, without a packet snapshot. */
bool TryParseRtpPrefix(Ptr<Packet> packet, RtpPrefix& parsed);

/**
 * One DATA layout, also used for transaction responses carried by RTP DATA.
 * Borrows fields from the owner; this description must not outlive them.
 */
struct RtpData
{
    const UbTransactionFields& fields;
    uint32_t payloadBytes{0};
    UbTransactionOpcode opcode{UbTransactionOpcode::SEND};
    UbTransactionOpcode requestOpcode{UbTransactionOpcode::SEND};
    bool response{false};
    uint64_t remoteAddress{0};
    uint32_t remoteTokenId{0};
    uint32_t memoryBytes{0};
    uint16_t taSsn{0};
    uint32_t rcId{0};
    OrderType order{OrderType::ORDER_NO};
    uint32_t sourceTpn{0};
    uint32_t destinationTpn{0};
    uint32_t psn{0};
    uint32_t msn{0};
    bool lastPacket{false};
    uint16_t sourcePort{0};
    uint16_t destinationPort{0};
    Ipv4Address source;
    Ipv4Address destination;
    UbIpBasedNetworkHeader network;
    Link link;
};

/** Prepend to the caller's payload in place; tags and payload ownership stay with the caller. */
void EncodeRtpData(Ptr<Packet> packet, const RtpData& description);
/**
 * Pure layout query borrowing transaction fields for this call only.
 * layoutOpcode is the request opcode, including when querying its response layout.
 * No owning send description, Packet allocation, or protocol callback is required.
 */
uint32_t GetRtpDataSize(uint32_t payloadBytes,
                        UbTransactionOpcode layoutOpcode,
                        bool response,
                        const UbTransactionFields& fields);

struct RtpDataBase
{
    RtpPrefix prefix;
    UbFullTaHeader transaction;
};

struct RtpDataExtensions
{
    UbMAExtTah memory;
    UbTransactionFields fields;
    uint32_t payloadBytes{0};
    uint32_t headerBytes{0};
};

/** Complete-packet observers restore removed headers on success and decode failure. */
UbTaDecodeResult ParseRtpDataBase(Ptr<Packet> packet, RtpDataBase& parsed);
UbTaDecodeResult ParseRtpDataExtensions(Ptr<Packet> packet,
                                      const UbTaHeaderPlan& plan,
                                      RtpDataExtensions& parsed);
/**
 * Terminal receive consumes prefix/base and leaves the first TA extension at the packet front.
 * The owner resolves the plan, then calls DecodeFullTaExtensions on this same packet.
 * Failure may leave a partially consumed packet; no headers are restored.
 */
UbTaDecodeResult ConsumeRtpDataBase(Ptr<Packet> packet, RtpDataBase& parsed);
/**
 * ACK/NAK/SACK fields; inherited headers keep the received wire values.
 * Borrows the received prefix for synchronous encoding; must not outlive that prefix.
 */
struct RtpResponse
{
    const RtpPrefix& received;
    uint16_t taSsn{0};
    uint32_t rcId{0};
    TpOpcode opcode{TpOpcode::TP_OPCODE_ACK_WITHOUT_CETPH};
    uint8_t status{0};
    uint32_t psn{0};
    uint32_t sourceTpn{0};
    uint32_t destinationTpn{0};
    bool selectiveAck{false};
    std::optional<UbSelectiveAckExtTph> selectiveAckHeader;
    std::optional<UbCongestionExtTph> congestionHeader;
};

void EncodeRtpResponse(Ptr<Packet> packet, const RtpResponse& description);
uint32_t GetRtpResponseSize(const RtpResponse& description);

struct RtpResponseParsed
{
    UbTransportHeader transportHeader;
    UbAckTransactionHeader ackTransactionHeader;
    UbCongestionExtTph congestionHeader;
    UbSelectiveAckExtTph selectiveAckHeader;
    UbCnpExtTph cnpHeader;
    TpOpcode opcode{TpOpcode::TP_OPCODE_ACK_WITHOUT_CETPH};
    bool hasCetph{false};
    bool hasSaetph{false};
    bool isTpnak{false};
    bool isCnp{false};
    uint32_t headerBytes{0};
};

/** Complete-packet ACK/NAK/SACK/CNP parse with synchronous header restoration. */
bool ParseRtpResponse(Ptr<Packet> packet, RtpResponseParsed& parsed, std::string& error);
/** Terminal ACK/NAK/SACK/CNP receive; failure does not restore removed headers. */
bool ConsumeRtpResponse(Ptr<Packet> packet, RtpResponseParsed& parsed, std::string& error);

struct RtpCnp
{
    uint8_t ecn{0};
    bool location{false};
    uint32_t sourceTpn{0};
    uint32_t destinationTpn{0};
    uint16_t sourcePort{0};
    uint16_t destinationPort{0};
    Ipv4Address source;
    Ipv4Address destination;
    Link link;
};

void EncodeRtpCnp(Ptr<Packet> packet, const RtpCnp& description);
uint32_t GetRtpCnpSize(const RtpCnp& description);
/** The owner callback runs once synchronously; no callback/header reference escapes. */
void ModifyRtpNetwork(Ptr<Packet> packet,
                      const std::function<void(UbIpBasedNetworkHeader&)>& modifier);

/** CFG6 DATA fields. Payload preparation and request lookup stay with the owner. */
struct CtpData
{
    uint32_t payloadBytes{0};
    uint32_t logicalBytes{0};
    UbTransactionOpcode opcode{UbTransactionOpcode::WRITE};
    UbTransactionOpcode requestOpcode{UbTransactionOpcode::WRITE};
    bool response{false};
    UbTransactionFields fields;
    uint32_t rcId{0};
    uint8_t rcType{0};
    uint16_t taSsn{0};
    uint64_t remoteAddress{0};
    uint32_t remoteTokenId{0};
    uint32_t sourceEntityId{0};
    uint32_t destinationEntityId{0};
    uint16_t sourceCna{0};
    uint16_t destinationCna{0};
    uint8_t loadBalanceSalt{0};
    Link link;
};
void EncodeCtpData(Ptr<Packet> packet, const CtpData& description);
uint32_t GetCtpDataSize(const CtpData& description);

struct CtpPrefix
{
    UbDatalinkPacketHeader datalinkPacketHeader;
    UbCna16NetworkHeader cna16NetworkHeader;
    UbCna24NetworkHeader cna24NetworkHeader;
    UbCtpHeader ctpHeader;
    UbCompactEidHeader compactEidHeader;
    bool isCna24{false};
};
/** Switch observation retains its existing CNA16/CNA24 and optional EID handling. */
void ParseCtpPrefix(Ptr<Packet> packet, CtpPrefix& parsed);
/** Observe a complete CFG6 carrier; restore removed headers even on rejection. */
bool ParseCtpCarrier(Ptr<Packet> packet, CtpPrefix& parsed);
/** Consume the complete endpoint carrier; rejection never restores removed headers. */
bool ConsumeCtpCarrier(Ptr<Packet> packet, CtpPrefix& parsed);
uint8_t ParseCnaNextProtocol(Ptr<Packet> packet, bool cna24);

struct CtpDataParsed
{
    UbMAExtTah memory;
    UbTransactionFields fields;
    uint32_t payloadBytes{0};
    uint32_t headerBytes{0};
};
/** DATA padding/base checks occur before the owner resolves a response's request. */
/** Observe complete DATA packets, restoring carrier, TA headers and validated padding. */
bool ParseCtpDataBase(Ptr<Packet> packet, UbFullTaHeader& parsed, std::string& error);
bool ParseCtpDataExtensions(Ptr<Packet> packet, const UbTaHeaderPlan& plan,
                             CtpDataParsed& parsed);

/**
 * Continue after ConsumeCtpCarrier: validate/remove DATA padding, then consume the full TA base.
 * wireBytes is the complete packet size before carrier consumption. After owner lookup, continue
 * with DecodeFullTaExtensions. Failure does not restore removed headers or padding. CNP bypasses
 * this DATA stage; successful extension consumption leaves only the original payload.
 */
bool ConsumeCtpDataBase(Ptr<Packet> packet, const CtpPrefix& carrier, uint32_t wireBytes,
                       UbFullTaHeader& parsed, std::string& error);

struct LdstPacket
{
    uint32_t payloadBytes{0};
    bool response{false};
    UbTransactionOpcode opcode{UbTransactionOpcode::WRITE};
    uint16_t requestId{0};
    uint8_t encodedLength{0};
    std::optional<uint64_t> physicalAddress;
    UbLdstNetworkFields network;
    Link link;
};
void EncodeLdst(Ptr<Packet> packet, const LdstPacket& description);
uint32_t GetLdstSize(const LdstPacket& description);
void PrependLdstNetwork(Ptr<Packet> packet, const UbLdstNetworkFields& fields,
                        UbDatalinkHeaderConfig config);
UbLdstNetworkFields ConsumeLdstNetwork(Ptr<Packet> packet, uint8_t config);

struct LdstPrefix
{
    UbDatalinkPacketHeader datalinkPacketHeader;
    UbLdstNetworkFields network;
    UbDummyTransactionHeader dummyTransactionHeader;
};
void ParseLdstPrefix(Ptr<Packet> packet, LdstPrefix& parsed);
struct LdstRequestParsed
{
    UbDatalinkPacketHeader link;
    UbLdstNetworkFields network;
    UbCompactTransactionHeader transaction;
    UbCompactMAExtTah memory;
    uint32_t headerBytes{0};
    uint32_t tracePacketSize{0};
};
struct LdstResponseParsed
{
    UbLdstNetworkFields network;
    UbCompactAckTransactionHeader transaction;
    uint32_t headerBytes{0};
};
/** Complete-packet observation restores the decoded compact headers synchronously. */
void ParseLdstRequest(Ptr<Packet> packet, LdstRequestParsed& parsed);
void ParseLdstResponse(Ptr<Packet> packet, LdstResponseParsed& parsed);
/**
 * Consume a complete compact request/response to payload; removed headers are never restored.
 * Parsed fields contain no packet ownership. Existing caller rejection policy remains in force.
 */
void ConsumeLdstRequest(Ptr<Packet> packet, LdstRequestParsed& parsed);
void ConsumeLdstResponse(Ptr<Packet> packet, LdstResponseParsed& parsed);

/**
 * Invoke the callable once in this stack frame, between RemoveHeader and AddHeader.
 * The packet is borrowed; neither the callable nor the Header reference is retained. An early return
 * restores the header; callable dispatch does not require std::function capture storage.
 */
template <typename Modifier>
void
ModifyLink(const Ptr<Packet>& packet, Modifier&& modifier)
{
    UbDatalinkPacketHeader header;
    packet->RemoveHeader(header);
    modifier(header);
    packet->AddHeader(header);
}
struct ControlCredit
{
    std::array<uint8_t, 16> credits{};
};
void EncodeControlCredit(Ptr<Packet> packet, const ControlCredit& description);
uint32_t GetControlCreditSize(const ControlCredit& description);
void ParseControlCredit(Ptr<Packet> packet, UbDatalinkControlCreditHeader& parsed);
void ConsumeControlCreditHeader(Ptr<Packet> packet);

struct LastAck
{
    uint32_t sourceNode{0};
    uint32_t destinationNode{0};
    uint16_t destinationPort{0};
    uint16_t receiveNext{0};
};
/** The owner creates the original four-byte body once, then prepends its headers in place. */
std::array<uint8_t, 4> EncodeLastAckBody(const LastAck& description);
void EncodeLastAck(Ptr<Packet> packet, const LastAck& description);
uint32_t GetLastAckSize(const LastAck& description);
bool ParseLastAck(Ptr<Packet> packet, LastAck& parsed);

} // namespace ns3::UbPacketFormat

#endif
