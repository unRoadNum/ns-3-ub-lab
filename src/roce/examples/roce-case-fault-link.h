// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_CASE_FAULT_LINK_H
#define ROCE_CASE_FAULT_LINK_H

#include "ns3/ethernet-header.h"
#include "ns3/ethernet-trailer.h"
#include "ns3/roce-transport.h"
#include "ns3/ub-link.h"

namespace ns3
{
/** Optional deterministic impairment of real frames for example acceptance. */
template <typename Carrier = UbLink>
class RoceCaseFaultLink : public Carrier
{
  public:
    std::string fault{"NONE"};
    uint32_t selectedQpn{3};
    uint32_t hits{0}, overtook{0};

    bool TransmitPacket(Ptr<Packet> frame, Ptr<NetDevice> source, Time txTime) override
    {
        auto body = frame->Copy();
        EthernetHeader eth(false);
        EthernetTrailer trailer;
        body->RemoveHeader(eth);
        body->RemoveTrailer(trailer);
        Ipv4Header ip;
        UdpHeader udp;
        if (eth.GetLengthType() != 0x0800 || !DecodeRoceDatagram(body, ip, udp))
        {
            return Carrier::TransmitPacket(frame, source, txTime);
        }
        RoceBthHeader bth;
        body->PeekHeader(bth);
        const uint8_t op = bth.GetOpcode();
        const bool data = op <= 0x0b;
        const bool response = op >= 0x0d && op <= 0x10;
        const bool control = op == RoceBthHeader::RC_ACK || op == RoceBthHeader::CNP;
        const bool selected = bth.GetDestinationQp() == selectedQpn;
        if (fault == "TTL" && selected && data)
        {
            auto changed = frame->Copy();
            changed->RemoveHeader(eth);
            changed->RemoveTrailer(trailer);
            changed->RemoveHeader(ip);
            ip.SetTtl(1);
            ip.EnableChecksum();
            changed->AddHeader(ip);
            changed->AddHeader(eth);
            changed->AddTrailer(trailer);
            ++hits;
            return Carrier::TransmitPacket(changed, source, txTime);
        }
        if (selected && data && hits == 0 && fault == "DROP_DATA")
        {
            ++hits;
            return true;
        }
        if (selected && data && hits == 0 && fault == "DUPLICATE_DATA")
        {
            ++hits;
            Carrier::TransmitPacket(frame->Copy(), source, txTime);
        }
        const bool reorder = selected && ((fault == "REORDER_DATA" && data) ||
                                          (fault == "REORDER_RESPONSE" && response) ||
                                          (fault == "REORDER_CONTROL" && control) ||
                                          (fault == "REORDER_CNP" && op == RoceBthHeader::CNP));
        if (reorder && hits == 0)
        {
            ++hits;
            m_holding = true;
            Ptr<RoceCaseFaultLink<Carrier>> self(this);
            Simulator::Schedule(NanoSeconds(2000), [self, frame, source, txTime]() {
                self->m_holding = false;
                self->Carrier::TransmitPacket(frame, source, txTime);
            });
            return true;
        }
        if (reorder && m_holding)
        {
            ++overtook;
        }
        return Carrier::TransmitPacket(frame, source, txTime);
    }

  private:
    bool m_holding{false};
};
} // namespace ns3
#endif
