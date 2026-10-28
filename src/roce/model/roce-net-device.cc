// SPDX-License-Identifier: GPL-2.0-only
#include "roce-net-device.h"

#include <algorithm>

#include "ns3/ethernet-header.h"
#include "ns3/ethernet-trailer.h"
#include "ns3/log.h"
#include "ns3/node.h"
#include "ns3/uinteger.h"

namespace ns3
{
NS_LOG_COMPONENT_DEFINE("RoceNetDevice");
NS_OBJECT_ENSURE_REGISTERED(RoceNetDevice);

TypeId
RoceNetDevice::GetTypeId()
{
    static TypeId tid =
        TypeId("ns3::RoceNetDevice")
            .SetParent<NetDevice>()
            .SetGroupName("Roce")
            .AddConstructor<RoceNetDevice>()
            .AddAttribute("DataRate",
                          "Ethernet wire bit rate.",
                          DataRateValue(DataRate("100Gbps")),
                          MakeDataRateAccessor(&RoceNetDevice::m_rate),
                          MakeDataRateChecker())
            .AddAttribute("Mtu",
                          "Maximum IPv4 datagram bytes.",
                          UintegerValue(9000),
                          MakeUintegerAccessor(&RoceNetDevice::SetMtu, &RoceNetDevice::GetMtu),
                          MakeUintegerChecker<uint16_t>(68))
            .AddTraceSource("PhyTxBegin",
                            "Complete Ethernet frame starts transmission.",
                            MakeTraceSourceAccessor(&RoceNetDevice::m_tx),
                            "ns3::Packet::TracedCallback")
            .AddTraceSource("PhyRxEnd",
                            "Complete Ethernet frame arrives.",
                            MakeTraceSourceAccessor(&RoceNetDevice::m_rx),
                            "ns3::Packet::TracedCallback")
            .AddTraceSource("MacRxDrop",
                            "Invalid or nonlocal Ethernet frame.",
                            MakeTraceSourceAccessor(&RoceNetDevice::m_drop),
                            "ns3::Packet::TracedCallback");
    return tid;
}

RoceNetDevice::RoceNetDevice()
    : m_egress(CreateObject<UbEgressQueue>())
{
}

void
RoceNetDevice::Attach(Ptr<UbLink> link)
{
    NS_ABORT_MSG_IF(m_link || !link || !m_node, "Attach requires an installed, unattached device");
    m_link = link;
    m_egress->SetOwnerNodeId(m_node->GetId());
    // The carrier copies this callback into in-flight delivery events. Hold the receiver
    // until those events run, including when its node has already been disposed.
    link->AttachEndpoint(this,
                         MakeCallback(&RoceNetDevice::ReceiveFrame, Ptr<RoceNetDevice>(this)));
    m_linkChange();
}

Ptr<Channel>
RoceNetDevice::GetChannel() const
{
    return m_link;
}

bool
RoceNetDevice::SetMtu(uint16_t mtu)
{
    if (mtu < 68)
    {
        return false;
    }
    m_mtu = mtu;
    return true;
}

bool
RoceNetDevice::Send(Ptr<Packet> packet, const Address& destination, uint16_t protocol)
{
    return SendFrom(packet, m_address, destination, protocol);
}

bool
RoceNetDevice::SendWithPriority(Ptr<Packet> packet,
                                const Address& destination,
                                uint16_t protocol,
                                uint32_t priority)
{
    if (!packet || packet->GetSize() > m_mtu || !Mac48Address::IsMatchingType(destination))
    {
        return false;
    }
    Ptr<Packet> frame = packet->Copy();
    if (frame->GetSize() < 46)
    {
        frame->AddAtEnd(Create<Packet>(46 - frame->GetSize()));
    }
    EthernetHeader ethernet(false);
    ethernet.SetSource(m_address);
    ethernet.SetDestination(Mac48Address::ConvertFrom(destination));
    ethernet.SetLengthType(protocol);
    frame->AddHeader(ethernet);
    EthernetTrailer fcs;
    frame->AddTrailer(fcs);
    return EnqueueFrame(frame, priority);
}

bool
RoceNetDevice::SendFrom(Ptr<Packet> packet,
                        const Address& source,
                        const Address& destination,
                        uint16_t protocol)
{
    if (!packet || packet->GetSize() > m_mtu || !Mac48Address::IsMatchingType(source) ||
        !Mac48Address::IsMatchingType(destination))
    {
        return false;
    }
    Ptr<Packet> frame = packet->Copy();
    // Ethernet padding is outside IPv4/UDP length. FCS occupies four bytes; CRC checking is
    // abstract.
    if (frame->GetSize() < 46)
    {
        frame->AddAtEnd(Create<Packet>(46 - frame->GetSize()));
    }
    EthernetHeader ethernet(false);
    ethernet.SetSource(Mac48Address::ConvertFrom(source));
    ethernet.SetDestination(Mac48Address::ConvertFrom(destination));
    ethernet.SetLengthType(protocol);
    frame->AddHeader(ethernet);
    EthernetTrailer fcs;
    frame->AddTrailer(fcs);
    return EnqueueFrame(frame);
}

uint32_t
RoceNetDevice::GetFrameBytes(uint32_t datagramBytes)
{
    return std::max<uint32_t>(64, datagramBytes + 18);
}

void
RoceNetDevice::StartQueuedFrames()
{
    StartNextFrame();
}

bool
RoceNetDevice::EnqueueFrame(Ptr<Packet> frame, uint32_t priority)
{
    if (priority > 7 || m_disposed || !m_link || !frame || frame->GetSize() < 64 || m_rate.GetBitRate() == 0 ||
        !m_egress->CanEnqueue(frame->GetSize()))
    {
        return false;
    }
    if (!m_egress->DoEnqueue({m_index, priority, frame}, false))
    {
        return false;
    }
    m_priorityBytes[priority] += frame->GetSize();
    if (m_switchOutput == nullptr)
    {
        m_egress->m_traceUbEnqueue(frame, m_egress->GetCurrentBytes());
        StartNextFrame();
    }
    else m_pendingEnqueueTrace = frame;
    return true;
}

void
RoceNetDevice::NotifyFrameEnqueued()
{
    auto frame = m_pendingEnqueueTrace;
    m_pendingEnqueueTrace = nullptr;
    if (!m_disposed && frame) m_egress->m_traceUbEnqueue(frame, m_egress->GetCurrentBytes());
}

void
RoceNetDevice::StartNextFrame()
{
    if (m_disposed || m_busy || m_egress->IsEmpty())
    {
        return;
    }
    auto [ingress, priority, frame] = m_egress->DoDequeue(false);
    m_priorityBytes.at(priority) -= frame->GetSize();
    if (!m_egressDequeued.IsNull())
    {
        m_egressDequeued(frame->GetSize());
    }
    if (m_disposed) return;
    m_egress->m_traceUbDequeue(frame, m_egress->GetCurrentBytes());
    if (m_disposed) return;
    m_busy = true;
    // Arrival includes the 8-byte preamble; the 12-byte IFG delays the next frame only.
    Time serialization = m_rate.CalculateBytesTxTime(frame->GetSize() + 8);
    Time busyTime = m_rate.CalculateBytesTxTime(frame->GetSize() + 20);
    m_completion = Simulator::Schedule(busyTime, &RoceNetDevice::CompleteTransmit, this);
    m_tx(frame);
    if (m_disposed) return;
    m_link->TransmitPacket(frame, this, serialization);
}

void
RoceNetDevice::CompleteTransmit()
{
    m_busy = false;
    StartNextFrame();
    if (!m_txReady.IsNull())
    {
        m_txReady();
    }
}

void
RoceNetDevice::ReceiveFrame(Ptr<Packet> frame)
{
    if (m_disposed)
    {
        return;
    }
    m_rx(frame);
    if (m_disposed) return;
    if (frame->GetSize() < 64)
    {
        m_drop(frame);
        return;
    }
    Ptr<Packet> packet = frame->Copy();
    EthernetHeader ethernet(false);
    packet->RemoveHeader(ethernet);
    EthernetTrailer fcs;
    packet->RemoveTrailer(fcs);
    const auto destination = ethernet.GetDestination();
    const bool local = destination == m_address || destination.IsGroup();
    if (!m_promisc.IsNull())
    {
        m_promisc(this,
                  packet,
                  ethernet.GetLengthType(),
                  ethernet.GetSource(),
                  destination,
                  local ? NetDevice::PACKET_HOST : NetDevice::PACKET_OTHERHOST);
    }
    if (m_disposed) return;
    if (!local)
    {
        m_drop(frame);
        return;
    }
    if (!m_receive.IsNull())
    {
        m_receive(this, packet, ethernet.GetLengthType(), ethernet.GetSource());
    }
}

void
RoceNetDevice::DoDispose()
{
    m_disposed = true;
    m_completion.Cancel();
    m_receive = ReceiveCallback();
    m_promisc = PromiscReceiveCallback();
    m_txReady = TxReadyCallback();
    m_egressDequeued = EgressDequeuedCallback();
    m_switchOutput = nullptr;
    m_pendingEnqueueTrace = nullptr;
    while (!m_egress->IsEmpty())
    {
        m_egress->DoDequeue(false);
    }
    m_priorityBytes.fill(0);
    m_node = nullptr;
    m_link = nullptr;
    NetDevice::DoDispose();
}
} // namespace ns3
