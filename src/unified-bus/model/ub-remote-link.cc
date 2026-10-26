// SPDX-License-Identifier: GPL-2.0-only
#include "ub-remote-link.h"

#include "ns3/log.h"
#include "ns3/mpi-interface.h"
#include "ns3/packet.h"
#include "ns3/simulator.h"
#include "ns3/ub-lifecycle.h"
#include "ns3/ub-port.h"

namespace ns3 {

NS_LOG_COMPONENT_DEFINE("UbRemoteLink");
NS_OBJECT_ENSURE_REGISTERED(UbRemoteLink);

TypeId
UbRemoteLink::GetTypeId(void)
{
    static TypeId tid = TypeId("ns3::UbRemoteLink")
                            .SetParent<UbLink>()
                            .SetGroupName("UnifiedBus")
                            .AddConstructor<UbRemoteLink>();
    return tid;
}

UbRemoteLink::UbRemoteLink()
    : UbLink()
{
}

UbRemoteLink::~UbRemoteLink() = default;

bool
UbRemoteLink::TransmitStart(Ptr<Packet> p, Ptr<UbPort> src, Time txTime)
{
    NS_LOG_FUNCTION(this << p << src);
    NS_LOG_LOGIC("UID is " << p->GetUid() << ")");
    return TransmitPacket(p, src, txTime);
}

bool
UbRemoteLink::TransmitPacket(Ptr<Packet> packet, Ptr<NetDevice> source, Time txTime)
{
    NS_LOG_FUNCTION(this << packet << source);
    IsInitialized();
    Ptr<NetDevice> destination = GetPeerDevice(source);
    NS_ABORT_MSG_IF(packet == nullptr || txTime.IsStrictlyNegative() || destination->GetNode() == nullptr,
                    "Remote transmission requires a packet, non-negative duration and peer node");
    if (!m_transmitObserver.IsNull())
    {
        Ptr<UbPort> ubSource = DynamicCast<UbPort>(source);
        Ptr<UbPort> ubDestination = DynamicCast<UbPort>(destination);
        NS_ABORT_MSG_IF(ubSource == nullptr || ubDestination == nullptr,
                        "The UB transmit observer requires UB endpoints");
        m_transmitObserver(CopyPacketView(packet), ubSource, ubDestination);
    }

    Time rxTime = Simulator::Now() + txTime + GetDelay();
    MpiInterface::SendPacket(CopyPacketTransfer(packet),
                             rxTime,
                             destination->GetNode()->GetId(),
                             destination->GetIfIndex());
    return true;
}

bool
UbRemoteLink::TransmitStart(Ptr<Packet> p, Ptr<UbPort> src, Time txTime, uint64_t attemptToken)
{
    NS_ABORT_MSG_IF(attemptToken != 0,
                    "UbRemoteLink does not support reliable-rerouting attempts");
    return TransmitStart(p, src, txTime);
}

bool
UbRemoteLink::IsRemote(void) const
{
    return true;
}

void
UbRemoteLink::SetTransmitObserver(TransmitObserver observer)
{
    m_transmitObserver = observer;
}

void
UbRemoteLink::ClearTransmitObserver()
{
    m_transmitObserver = MakeNullCallback<void, Ptr<const Packet>, Ptr<UbPort>, Ptr<UbPort>>();
}

} // namespace ns3
