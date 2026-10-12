// SPDX-License-Identifier: GPL-2.0-only
#include "ub-ldst-packet-utils.h"
#include "ub-packet-format.h"

#include "ns3/ub-network-address.h"

namespace ns3
{
Ptr<const AttributeChecker>
MakeLdstHeaderConfigChecker()
{
    return MakeEnumChecker(UbDatalinkHeaderConfig::PACKET_UB_MEM,
                           "9",
                           UbDatalinkHeaderConfig::PACKET_CNA24,
                           "7");
}

bool
IsLdstAddressEncodable(uint8_t config, const UbLdstAddress& address)
{
    if (config != 7 && config != 9)
    {
        return false;
    }
    const uint32_t maxNode = config == 7 ? 65535 : 4095;
    const uint32_t maxPort = config == 7 ? 254 : 14;
    return address.nodeId <= maxNode && (!address.hasPort || address.portId <= maxPort);
}

bool
TryEncodeLdstAddress(uint8_t config, const UbLdstAddress& address, uint32_t& cna)
{
    if (!IsLdstAddressEncodable(config, address))
    {
        return false;
    }
    if (config == 7)
    {
        cna = address.hasPort ? utils::NodeIdToCna24(address.nodeId, address.portId)
                              : utils::NodeIdToCna24(address.nodeId);
    }
    else
    {
        cna = address.hasPort ? utils::NodeIdToCna16(address.nodeId, address.portId)
                              : utils::NodeIdToCna16(address.nodeId);
    }
    return true;
}

UbLdstAddress
DecodeLdstAddress(uint8_t config, uint32_t cna)
{
    UbLdstAddress address;
    // CFG6's historical LDST receive fallback uses CNA16 too.
    if (config == 7)
    {
        address.nodeId = utils::Cna24ToNodeId(cna);
        address.hasPort = (cna & 0xFF) != 0;
        address.portId = address.hasPort ? utils::Cna24ToPortId(cna) : 0;
    }
    else
    {
        address.nodeId = utils::Cna16ToNodeId(cna);
        address.hasPort = (cna & 0xF) != 0;
        address.portId = address.hasPort ? utils::Cna16ToPortId(cna) : 0;
    }
    return address;
}

void
AddLdstNetworkHeader(Ptr<Packet> packet, const UbLdstNetworkFields& fields,
                     UbDatalinkHeaderConfig config)
{
    UbPacketFormat::PrependLdstNetwork(packet, fields, config);
}

UbLdstNetworkFields
RemoveLdstNetworkHeader(Ptr<Packet> packet, uint8_t config)
{
    return UbPacketFormat::ConsumeLdstNetwork(packet, config);
}
} // namespace ns3
