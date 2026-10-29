// SPDX-License-Identifier: GPL-2.0-only
#include "roce-net-device.h"

#include "ns3/boolean.h"
#include "ns3/ethernet-header.h"
#include "ns3/ethernet-trailer.h"
#include "ns3/log.h"
#include "ns3/node.h"
#include "ns3/roce-pfc-header.h"
#include "ns3/uinteger.h"

#include <algorithm>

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
            .AddAttribute(
                "PfcEnabled",
                "Honor Ethernet priority flow control on this link.",
                BooleanValue(false),
                MakeBooleanAccessor(&RoceNetDevice::SetPfcEnabled, &RoceNetDevice::GetPfcEnabled),
                MakeBooleanChecker())
            .AddTraceSource("PfcState",
                            "Enabled priority update or expiry: priority, quanta, deadline.",
                            MakeTraceSourceAccessor(&RoceNetDevice::m_pfcState),
                            "ns3::RoceNetDevice::PfcStateCallback")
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
    if (priority > 7 || IsPriorityPaused(priority) || !packet || packet->GetSize() > m_mtu ||
        !Mac48Address::IsMatchingType(destination))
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
    if (priority > 7 || IsPriorityPaused(priority))
    {
        return false;
    }
    return Enqueue(frame, priority);
}

bool
RoceNetDevice::Enqueue(Ptr<Packet> frame, uint32_t priority)
{
    Ptr<RoceNetDevice> keepAlive(this);
    if (m_disposed || !m_link || !frame || frame->GetSize() < 64 || m_rate.GetBitRate() == 0 ||
        !m_egress->CanEnqueue(frame->GetSize()))
    {
        return false;
    }
    if (!m_egress->DoEnqueue({m_index, priority, frame}, false))
    {
        return false;
    }
    if (priority != MAC_CONTROL_PRIORITY)
    {
        m_priorityBytes[priority] += frame->GetSize();
    }
    if (m_switchOutput == nullptr || priority == MAC_CONTROL_PRIORITY)
    {
        m_egress->m_traceUbEnqueue(frame, m_egress->GetCurrentBytes());
        StartNextFrame();
    }
    else
    {
        m_pendingEnqueueTrace = frame;
    }
    return true;
}

void
RoceNetDevice::NotifyFrameEnqueued()
{
    auto frame = m_pendingEnqueueTrace;
    m_pendingEnqueueTrace = nullptr;
    if (!m_disposed && frame)
    {
        m_egress->m_traceUbEnqueue(frame, m_egress->GetCurrentBytes());
    }
}

void
RoceNetDevice::StartNextFrame()
{
    if (m_disposed || m_busy || m_egress->IsEmpty())
    {
        return;
    }
    Ptr<RoceNetDevice> keepAlive(this);
    uint16_t eligible = 1u << MAC_CONTROL_PRIORITY;
    for (uint8_t priority = 0; priority < 8; ++priority)
    {
        if (!IsPriorityPaused(priority))
        {
            eligible |= 1u << priority;
        }
    }
    auto [ingress, priority, frame] =
        (eligible == 0x1ff ? m_egress->DoDequeue(false)
                           : m_egress->DequeueEligible(eligible, false));
    if (!frame)
    {
        return;
    }
    m_busy = true; // Reserve the transmitter before any synchronous callback can enqueue.
    if (priority != MAC_CONTROL_PRIORITY)
    {
        m_priorityBytes.at(priority) -= frame->GetSize();
    }
    if (priority != MAC_CONTROL_PRIORITY && !m_egressDequeued.IsNull())
    {
        m_egressDequeued(frame->GetSize());
    }
    if (m_disposed)
    {
        return;
    }
    m_egress->m_traceUbDequeue(frame, m_egress->GetCurrentBytes());
    if (m_disposed)
    {
        return;
    }
    // Arrival includes the 8-byte preamble; the 12-byte IFG delays the next frame only.
    Time serialization = m_rate.CalculateBytesTxTime(frame->GetSize() + 8);
    Time busyTime = m_rate.CalculateBytesTxTime(frame->GetSize() + 20);
    m_completion = Simulator::Schedule(busyTime, &RoceNetDevice::CompleteTransmit, this);
    m_tx(frame);
    if (m_disposed)
    {
        return;
    }
    m_link->TransmitPacket(frame, this, serialization);
}

void
RoceNetDevice::CompleteTransmit()
{
    Ptr<RoceNetDevice> keepAlive(this);
    if (m_disposed)
    {
        return;
    }
    m_busy = false;
    StartNextFrame();
    NotifyTxReady();
}

void
RoceNetDevice::ReceiveFrame(Ptr<Packet> frame)
{
    if (m_disposed)
    {
        return;
    }
    Ptr<RoceNetDevice> keepAlive(this);
    m_rx(frame);
    if (m_disposed)
    {
        return;
    }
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
    if (ethernet.GetLengthType() == RocePfcHeader::ETHER_TYPE)
    {
        // MAC Control is consumed on this link, never delivered to IP or forwarded.
        if (m_pfcEnabled && destination == Mac48Address("01:80:c2:00:00:01") &&
            packet->GetSize() >= 20)
        {
            RocePfcHeader pfc;
            packet->RemoveHeader(pfc);
            if (pfc.IsPfc())
            {
                ApplyPfc(pfc.enable, pfc.quanta);
            }
        }
        return;
    }
    if (!m_promisc.IsNull())
    {
        m_promisc(this,
                  packet,
                  ethernet.GetLengthType(),
                  ethernet.GetSource(),
                  destination,
                  local ? NetDevice::PACKET_HOST : NetDevice::PACKET_OTHERHOST);
    }
    if (m_disposed)
    {
        return;
    }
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

bool
RoceNetDevice::SendPfc(uint8_t enable, const std::array<uint16_t, 8>& quanta)
{
    if (!m_pfcEnabled)
    {
        return false;
    }
    RocePfcHeader pfc;
    pfc.enable = enable;
    pfc.quanta = quanta;
    auto frame = Create<Packet>(26); // Annex 31D: 26 reserved/padding octets.
    frame->AddHeader(pfc);
    EthernetHeader ethernet(false);
    ethernet.SetSource(m_address);
    ethernet.SetDestination(Mac48Address("01:80:c2:00:00:01"));
    ethernet.SetLengthType(RocePfcHeader::ETHER_TYPE);
    frame->AddHeader(ethernet);
    EthernetTrailer fcs;
    frame->AddTrailer(fcs);
    return Enqueue(frame, MAC_CONTROL_PRIORITY);
}

bool
RoceNetDevice::IsPriorityPaused(uint8_t priority) const
{
    return priority < 8 && m_pfcEnabled && Simulator::Now() < m_pauseDeadline[priority];
}

bool
RoceNetDevice::HasEligibleQueuedFrames() const
{
    uint64_t dataBytes = 0;
    for (uint8_t priority = 0; priority < 8; ++priority)
    {
        dataBytes += m_priorityBytes[priority];
        if (m_priorityBytes[priority] && !IsPriorityPaused(priority))
        {
            return true;
        }
    }
    return m_egress->GetCurrentBytes() > dataBytes; // MAC Control has independent eligibility.
}

void
RoceNetDevice::SetPfcEnabled(bool enabled)
{
    m_pfcEnabled = enabled;
    if (!enabled)
    {
        for (auto& event : m_pauseExpiry)
        {
            event.Cancel();
        }
        m_pauseDeadline.fill(Seconds(0));
        StartNextFrame();
        NotifyTxReady();
    }
}

void
RoceNetDevice::NotifyTxReady()
{
    Ptr<RoceNetDevice> keepAlive(this);
    auto ready = m_txReady;
    if (!m_disposed && !ready.IsNull())
    {
        ready();
    }
}

void
RoceNetDevice::ApplyPfc(uint8_t enable, const std::array<uint16_t, 8>& quanta)
{
    if (m_rate.GetBitRate() == 0)
    {
        return;
    }
    for (uint8_t priority = 0; priority < 8; ++priority)
    {
        if (!(enable & (1u << priority)))
        {
            continue;
        }
        m_pauseExpiry[priority].Cancel();
        const Time duration = m_rate.CalculateBytesTxTime(uint64_t{64} * quanta[priority]);
        m_pauseDeadline[priority] = Simulator::Now() + duration;
        if (quanta[priority] != 0)
        {
            m_pauseExpiry[priority] =
                Simulator::Schedule(duration, &RoceNetDevice::ExpirePause, this, priority);
        }
    }
    // All enabled classes take effect together, before an observer can submit new data.
    for (uint8_t priority = 0; priority < 8; ++priority)
    {
        if (!(enable & (1u << priority)))
        {
            continue;
        }
        m_pfcState(priority, quanta[priority], m_pauseDeadline[priority]);
        if (m_disposed || !m_pfcEnabled)
        {
            return;
        }
    }
    StartNextFrame();
    NotifyTxReady();
}

void
RoceNetDevice::ExpirePause(uint8_t priority)
{
    Ptr<RoceNetDevice> keepAlive(this);
    if (m_disposed)
    {
        return;
    }
    m_pauseDeadline[priority] = Simulator::Now();
    m_pfcState(priority, 0, m_pauseDeadline[priority]);
    if (m_disposed)
    {
        return;
    }
    StartNextFrame();
    NotifyTxReady();
}

void
RoceNetDevice::DoDispose()
{
    m_disposed = true;
    m_completion.Cancel();
    for (auto& event : m_pauseExpiry)
    {
        event.Cancel();
    }
    m_pauseDeadline.fill(Seconds(0));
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
