// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_CASE_FLOW_STATS_H
#define ROCE_CASE_FLOW_STATS_H

#include "ns3/ethernet-header.h"
#include "ns3/ethernet-trailer.h"
#include "ns3/roce-transport.h"

#include <map>
#include <ostream>
#include <set>
#include <utility>

namespace ns3
{
/** Optional SERIAL example observer: unique WRITE payload arriving at a device, before RC. */
struct RoceCaseFlowStats
{
    struct Flow
    {
        uint32_t source{0};
        uint32_t sourceQpn{0};
        uint32_t destination{0};
        uint32_t destinationQpn{0};
        std::set<uint32_t> seenPsns;
        // Bin -> (first-arrival payload bytes, repeated payload bytes).
        std::map<uint64_t, std::pair<uint64_t, uint64_t>> bins;
    };

    uint64_t binNs{10000};
    std::map<std::pair<uint32_t, uint32_t>, Flow> flows;

    void Receive(Ptr<const Packet> frame)
    {
        auto body = frame->Copy();
        EthernetHeader ethernet(false);
        EthernetTrailer trailer;
        if (body->GetSize() < ethernet.GetSerializedSize() + trailer.GetSerializedSize())
        {
            return;
        }
        body->RemoveHeader(ethernet);
        body->RemoveTrailer(trailer);
        Ipv4Header ip;
        UdpHeader udp;
        if (ethernet.GetLengthType() != 0x0800 || !DecodeRoceDatagram(body, ip, udp) ||
            body->GetSize() < 16)
        {
            return;
        }
        RoceBthHeader bth;
        body->RemoveHeader(bth);
        const auto op = bth.GetOpcode();
        if (op != RoceBthHeader::RC_RDMA_WRITE_FIRST &&
            op != RoceBthHeader::RC_RDMA_WRITE_MIDDLE &&
            op != RoceBthHeader::RC_RDMA_WRITE_LAST && op != RoceBthHeader::RC_RDMA_WRITE_ONLY)
        {
            return;
        }
        auto found = flows.find({ip.GetSource().Get(), bth.GetDestinationQp()});
        if (found == flows.end())
        {
            return;
        }
        if (op == RoceBthHeader::RC_RDMA_WRITE_FIRST ||
            op == RoceBthHeader::RC_RDMA_WRITE_ONLY)
        {
            RoceRethHeader reth;
            if (body->GetSize() < reth.GetSerializedSize() + 4 + bth.GetPadCount())
            {
                return;
            }
            body->RemoveHeader(reth);
        }
        if (body->GetSize() < 4 + bth.GetPadCount())
        {
            return;
        }
        const auto payload = body->GetSize() - 4 - bth.GetPadCount();
        auto& flow = found->second;
        auto& bin = flow.bins[Simulator::Now().GetNanoSeconds() / binNs];
        if (flow.seenPsns.insert(bth.GetPsn()).second)
        {
            bin.first += payload;
        }
        else
        {
            bin.second += payload;
        }
    }

    void Write(std::ostream& output) const
    {
        for (const auto& [key, flow] : flows)
        {
            for (const auto& [bin, bytes] : flow.bins)
            {
                output << bin * binNs << ',' << (bin + 1) * binNs << ',' << flow.source << ','
                       << flow.sourceQpn << ',' << flow.destination << ',' << flow.destinationQpn
                       << ',' << bytes.first << ',' << bytes.second << '\n';
            }
        }
    }
};
} // namespace ns3
#endif
