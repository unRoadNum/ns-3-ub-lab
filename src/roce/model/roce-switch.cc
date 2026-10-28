// SPDX-License-Identifier: GPL-2.0-only
#include "roce-switch.h"

#include "ns3/boolean.h"
#include "ns3/dcqcn-rate.h"
#include "ns3/double.h"
#include "ns3/ipv4-header.h"
#include "ns3/log.h"
#include "ns3/node.h"
#include "ns3/random-variable-stream.h"
#include "ns3/tag.h"
#include "ns3/ub-ingress-queue.h"
#include "ns3/ub-switch-output.h"
#include "ns3/uinteger.h"

#include <algorithm>
#include <array>

namespace ns3
{
NS_LOG_COMPONENT_DEFINE("RoceSwitch");
NS_OBJECT_ENSURE_REGISTERED(RoceSwitch);

namespace
{
// Admission fixes the next hop for the lifetime of this queued datagram.
class RoceNextHopTag : public Tag
{
  public:
    static TypeId GetTypeId()
    {
        static TypeId tid =
            TypeId("ns3::RoceNextHopTag").SetParent<Tag>().AddConstructor<RoceNextHopTag>();
        return tid;
    }

    TypeId GetInstanceTypeId() const override
    {
        return GetTypeId();
    }

    uint32_t GetSerializedSize() const override
    {
        return 6;
    }

    void Serialize(TagBuffer buffer) const override
    {
        uint8_t bytes[6];
        address.CopyTo(bytes);
        buffer.Write(bytes, 6);
    }

    void Deserialize(TagBuffer buffer) override
    {
        uint8_t bytes[6];
        buffer.Read(bytes, 6);
        address.CopyFrom(bytes);
    }

    void Print(std::ostream& os) const override
    {
        os << address;
    }

    Mac48Address address;
};
} // namespace

TypeId
RoceSwitch::GetTypeId()
{
    static TypeId tid =
        TypeId("ns3::RoceSwitch")
            .SetParent<Object>()
            .SetGroupName("Roce")
            .AddConstructor<RoceSwitch>()
            .AddAttribute("EcnEnabled",
                          "Mark ECT IPv4 packets using the selected class backlog.",
                          BooleanValue(false),
                          MakeBooleanAccessor(&RoceSwitch::m_ecnEnabled),
                          MakeBooleanChecker())
            .AddAttribute("KminBytes",
                          "DCQCN marking lower queue threshold in frame bytes.",
                          UintegerValue(5 * 1024),
                          MakeUintegerAccessor(&RoceSwitch::m_kminBytes),
                          MakeUintegerChecker<uint32_t>())
            .AddAttribute("KmaxBytes",
                          "DCQCN marking upper queue threshold in frame bytes.",
                          UintegerValue(200 * 1024),
                          MakeUintegerAccessor(&RoceSwitch::m_kmaxBytes),
                          MakeUintegerChecker<uint32_t>())
            .AddAttribute("Pmax",
                          "DCQCN linear marking probability at KmaxBytes.",
                          DoubleValue(.01),
                          MakeDoubleAccessor(&RoceSwitch::m_pmax),
                          MakeDoubleChecker<double>(0., 1.))
            .AddTraceSource("EcnMarked",
                            "IP CE marking: output, traffic class, backlog, probability.",
                            MakeTraceSourceAccessor(&RoceSwitch::m_ecnMarked),
                            "ns3::RoceSwitch::EcnMarkedCallback")
            .AddAttribute("InPortProcessingDelay",
                          "Latency before an admitted frame reaches its output.",
                          TimeValue(NanoSeconds(0)),
                          MakeTimeAccessor(&RoceSwitch::m_processingDelay),
                          MakeTimeChecker(Seconds(0)))
            .AddAttribute("VlScheduler",
                          "Shared fabric scheduler: SP or DWRR.",
                          StringValue("SP"),
                          MakeStringAccessor(&RoceSwitch::m_scheduler),
                          MakeStringChecker())
            .AddTraceSource(
                "Drop",
                "Forwarding drop reason: 1 malformed, 2 no route, 3 TTL, 4 buffer, 5 output MTU.",
                MakeTraceSourceAccessor(&RoceSwitch::m_drop),
                "ns3::RoceSwitch::DropCallback");
    return tid;
}

void
RoceSwitch::AttachPort(Ptr<RoceNetDevice> port)
{
    NS_ABORT_MSG_IF(!port || GetObject<Node>() != port->GetNode(),
                    "Switch port must belong to node");
    port->SetReceiveCallback(MakeCallback(&RoceSwitch::Receive, this));
    const uint32_t output = port->GetIfIndex();
    port->SetTxReadyCallback(MakeCallback(&RoceSwitch::TxReady, this, output));
    m_ports.push_back(port);
    InitializeFabric();
}

void
RoceSwitch::AddRoute(Ipv4Address destination, Ptr<RoceNetDevice> output, Mac48Address nextHop)
{
    NS_ABORT_MSG_IF(std::find(m_ports.begin(), m_ports.end(), output) == m_ports.end(),
                    "Route requires an installed switch port");
    m_routes[destination.Get()] = {output, nextHop};
    if (m_routingProcess != nullptr)
    {
        m_routingProcess->RemoveShortestRoute(destination.Get());
        m_routingProcess->AddShortestRoute(destination.Get(),
                                           {static_cast<uint16_t>(output->GetIfIndex())});
    }
}

uint32_t
RoceSwitch::MapPriorityToTrafficClass(uint8_t priority)
{
    NS_ABORT_MSG_IF(priority > 7, "RoCE priority must be in the range 0..7");
    return static_cast<uint32_t>(priority) + 1;
}

void
RoceSwitch::SetDscpPriority(uint8_t dscp, uint8_t priority)
{
    NS_ABORT_MSG_IF(dscp > 63 || priority > 7, "Invalid DSCP or Ethernet priority");
    m_dscpPriority[dscp] = priority;
}

uint8_t
RoceSwitch::GetDscpPriority(uint8_t dscp) const
{
    NS_ABORT_MSG_IF(dscp > 63, "DSCP must be in the range 0..63");
    return m_dscpPriority[dscp];
}

void
RoceSwitch::SetPfcDecisionHook(Ptr<UbPfcDecisionHook> hook)
{
    m_pfcDecisionHook = hook;
}

UbPfcDecision
RoceSwitch::EvaluatePfc(uint32_t input, uint8_t priority) const
{
    NS_ABORT_MSG_IF(!m_queueManager || !m_pfcDecisionHook || input >= m_ports.size(),
                    "PFC query requires an initialized fabric, hook and valid ingress");
    return m_pfcDecisionHook->Evaluate(m_queueManager, input, MapPriorityToTrafficClass(priority));
}

uint64_t
RoceSwitch::GetOutputPriorityBytes(uint32_t output, uint8_t priority) const
{
    const uint32_t trafficClass = MapPriorityToTrafficClass(priority);
    NS_ABORT_MSG_IF(!m_queueManager, "RoCE switch fabric is not initialized");
    return m_queueManager->GetOutPortVoqBytes(output, trafficClass) +
           m_ports.at(output)->GetEgressPriorityBytes(priority);
}

uint64_t
RoceSwitch::GetIngressHeadroomBytes(uint32_t input, uint8_t priority) const
{
    NS_ABORT_MSG_IF(m_queueManager == nullptr, "RoCE switch fabric is not initialized");
    return m_queueManager->GetQueueIngressHeadroomBytes(input, MapPriorityToTrafficClass(priority));
}

bool
RoceSwitch::CanAdmitIngress(uint32_t input, uint8_t priority, uint32_t bytes) const
{
    NS_ABORT_MSG_IF(m_queueManager == nullptr, "RoCE switch fabric is not initialized");
    return m_queueManager->CheckIngressAdmission(input, MapPriorityToTrafficClass(priority), bytes);
}

void
RoceSwitch::InitializeFabric()
{
    Ptr<Node> node = GetObject<Node>();
    if (m_fabric != nullptr || m_ports.size() != node->GetNDevices())
    {
        return;
    }
    const uint32_t portCount = static_cast<uint32_t>(m_ports.size());
    m_fabric = CreateObject<UbSwitchFabric>();
    m_fabric->ConfigureVoqs(portCount, m_trafficClassCount);
    if (m_scheduler == "DWRR")
    {
        m_allocator = CreateObject<UbDwrrAllocator>();
    }
    else
    {
        NS_ABORT_MSG_IF(m_scheduler != "SP", "RoceSwitch VlScheduler must be SP or DWRR");
        m_allocator = CreateObject<UbRoundRobinAllocator>();
    }
    m_allocator->SetNodeId(node->GetId());
    m_allocator->InitForFabric(portCount, m_trafficClassCount);
    m_queueManager = CreateObject<UbQueueManager>();
    m_queueManager->SetOwnerNode(node);
    m_queueManager->SetEgressQueueBytesQuery(MakeCallback(&RoceSwitch::GetOutputEgressBytes, this));
    m_queueManager->SetVLNum(m_trafficClassCount);
    m_queueManager->SetPortsNum(portCount);
    m_queueManager->Init();
    m_fabric->SetAllocator(m_allocator);
    m_fabric->SetQueueManager(m_queueManager);
    node->AggregateObject(m_fabric);
    node->AggregateObject(m_allocator);
    node->AggregateObject(m_queueManager);
    m_routingProcess = CreateObject<UbRoutingProcess>();
    m_routingProcess->SetNodeId(node->GetId());
    for (const auto& [destination, route] : m_routes)
    {
        m_routingProcess->AddShortestRoute(destination,
                                           {static_cast<uint16_t>(route.output->GetIfIndex())});
    }
    for (uint32_t output = 0; output < portCount; ++output)
    {
        Ptr<UbSwitchOutput> adapter = CreateObject<UbSwitchOutput>();
        adapter->Configure(output,
                           m_trafficClassCount,
                           MakeCallback(&RoceSwitch::CanAcceptOutput, this, output),
                           MakeCallback(&RoceSwitch::IsSourceLimited, this),
                           MakeCallback(&RoceSwitch::EnqueueOutput, this, output),
                           MakeCallback(&RoceSwitch::CommitOutput, this),
                           MakeCallback(&RoceSwitch::HasQueuedPackets, this, output),
                           MakeCallback(&RoceSwitch::NotifyAllocationFinish, this, output));
        adapter->SetAllocator(m_allocator);
        m_ports[output]->SetSwitchOutput(adapter);
        m_ports[output]->SetEgressDequeuedCallback(
            MakeCallback(&RoceSwitch::NotifyEgressDequeued, this));
        m_allocator->RegisterOutput(adapter);
    }
}

bool
RoceSwitch::CanAcceptOutput(uint32_t output, uint32_t bytes) const
{
    return m_ports.at(output)->GetEgressQueue()->CanEnqueue(bytes);
}

bool
RoceSwitch::IsSourceLimited(Ptr<UbIngressQueue>) const
{
    return false;
}

bool
RoceSwitch::EnqueueOutput(uint32_t output, uint32_t, uint32_t trafficClass, Ptr<Packet> packet)
{
    if (packet == nullptr || trafficClass == 0 || trafficClass >= m_trafficClassCount)
    {
        return false;
    }
    RoceNextHopTag nextHop;
    if (!packet->PeekPacketTag(nextHop))
    {
        return false;
    }
    const uint32_t frameBytes = RoceNetDevice::GetFrameBytes(packet->GetSize());
    m_queueManager->AddEgressBufferedBytes(frameBytes);
    const bool accepted =
        m_ports[output]->SendWithPriority(packet, nextHop.address, 0x0800, trafficClass - 1);
    if (!accepted)
    {
        m_queueManager->RemoveEgressBufferedBytes(frameBytes);
    }
    return accepted;
}

void
RoceSwitch::CommitOutput(Ptr<UbIngressQueue> source,
                         uint32_t input,
                         uint32_t trafficClass,
                         Ptr<Packet>,
                         uint32_t accountingBytes)
{
    auto port = m_ports.at(source->GetOutPortId());
    m_queueManager->PopFromVoq(input, source->GetOutPortId(), trafficClass, accountingBytes);
    port->NotifyFrameEnqueued();
}

bool
RoceSwitch::HasQueuedPackets(uint32_t output) const
{
    return !m_ports.at(output)->GetEgressQueue()->IsEmpty();
}

void
RoceSwitch::NotifyAllocationFinish(uint32_t output)
{
    auto port = m_ports.at(output);
    port->StartQueuedFrames();
    port->NotifyTxReady();
}

void
RoceSwitch::TxReady(uint32_t output)
{
    Ptr<UbSwitchOutput> adapter = m_ports.at(output)->GetSwitchOutput();
    if (adapter != nullptr)
    {
        adapter->TriggerAllocator();
    }
}

uint64_t
RoceSwitch::GetOutputEgressBytes(uint32_t output) const
{
    return m_ports.at(output)->GetEgressQueue()->GetCurrentBytes();
}

void
RoceSwitch::NotifyEgressDequeued(uint32_t bytes)
{
    if (m_queueManager != nullptr)
    {
        m_queueManager->RemoveEgressBufferedBytes(bytes);
    }
}

bool
RoceSwitch::Receive(Ptr<NetDevice> inputDevice,
                    Ptr<const Packet> input,
                    uint16_t protocol,
                    const Address&)
{
    // Forward IPv4 by its own header fields. RC opcode/QPN remain opaque in transit.
    if (protocol != 0x0800 || input->GetSize() < 20)
    {
        m_drop(input, 1);
        return false;
    }
    std::array<uint8_t, 20> bytes{};
    input->CopyData(bytes.data(), bytes.size());
    uint32_t length = (bytes[2] << 8) | bytes[3];
    if (bytes[0] != 0x45 || length < 20 || length > input->GetSize())
    {
        m_drop(input, 1);
        return false;
    }
    Ptr<Packet> packet = input->Copy();
    packet->RemoveAtEnd(packet->GetSize() - length);
    Ipv4Header ipv4;
    packet->RemoveHeader(ipv4);
    if (ipv4.GetTtl() <= 1)
    {
        m_drop(input, 3);
        return false;
    }
    RoutingKey key{};
    key.dip = ipv4.GetDestination().Get();
    key.priority = GetDscpPriority(ipv4.GetTos() >> 2);
    key.routingType = RoutingType::PER_FLOW_SHORTEST_PATHS;
    bool shortest = false;
    const int outputId =
        m_routingProcess->GetOutPortForEndpoint(key,
                                                shortest,
                                                static_cast<uint16_t>(inputDevice->GetIfIndex()));
    if (outputId < 0 || static_cast<size_t>(outputId) >= m_ports.size())
    {
        m_drop(input, 2);
        return false;
    }
    ipv4.SetTtl(ipv4.GetTtl() - 1);
    ipv4.EnableChecksum();
    packet->AddHeader(ipv4);
    auto route = m_routes.find(ipv4.GetDestination().Get());
    if (route == m_routes.end() || route->second.output != m_ports[outputId])
    {
        m_drop(input, 2);
        return false;
    }
    if (packet->GetSize() > m_ports[outputId]->GetMtu())
    {
        m_drop(input, 5);
        return false;
    }
    RoceNextHopTag nextHop;
    nextHop.address = route->second.nextHop;
    packet->ReplacePacketTag(nextHop);
    const uint32_t trafficClass = MapPriorityToTrafficClass(key.priority);
    const uint32_t accountingBytes = RoceNetDevice::GetFrameBytes(packet->GetSize());
    if (!m_queueManager->CheckIngressAdmission(inputDevice->GetIfIndex(),
                                               trafficClass,
                                               accountingBytes))
    {
        m_drop(input, 4);
        return false;
    }
    const uint32_t inPort = inputDevice->GetIfIndex();
    m_queueManager->PushToInPortProcessing(inPort,
                                           static_cast<uint32_t>(outputId),
                                           trafficClass,
                                           accountingBytes);
    m_processing.erase(std::remove_if(m_processing.begin(),
                                      m_processing.end(),
                                      [](const EventId& e) { return !e.IsPending(); }),
                       m_processing.end());
    m_processing.push_back(Simulator::Schedule(m_processingDelay,
                                               &RoceSwitch::AdmitPacket,
                                               this,
                                               inPort,
                                               static_cast<uint32_t>(outputId),
                                               trafficClass,
                                               packet,
                                               accountingBytes));
    return true;
}

void
RoceSwitch::AdmitPacket(uint32_t input,
                        uint32_t output,
                        uint32_t trafficClass,
                        Ptr<Packet> datagram,
                        uint32_t accountingBytes)
{
    if (!datagram || m_fabric == nullptr)
    {
        return;
    }
    if (m_fabric->CompleteIngressProcessing(datagram, input, output, trafficClass, accountingBytes))
    {
        MaybeMarkPacket(output, trafficClass, datagram);
        if (m_fabric != nullptr)
        {
            m_ports.at(output)->GetSwitchOutput()->TriggerAllocator();
        }
    }
}

void
RoceSwitch::MaybeMarkPacket(uint32_t output, uint32_t trafficClass, Ptr<Packet> packet)
{
    if (!m_ecnEnabled)
    {
        return;
    }
    Ipv4Header ip;
    packet->PeekHeader(ip);
    const uint8_t ecn = ip.GetTos() & 3;
    if (ecn == 0 || ecn == 3)
    {
        return;
    }
    const uint64_t backlog = GetOutputPriorityBytes(output, trafficClass - 1);
    const double probability = DcqcnMarkProbability(backlog, m_kminBytes, m_kmaxBytes, m_pmax);
    if (backlog <= m_kminBytes)
    {
        return;
    }
    if (m_ecnRandom == nullptr)
    {
        m_ecnRandom = CreateObject<UniformRandomVariable>();
    }
    if (m_ecnRandom->GetValue() > probability)
    {
        return;
    }
    packet->RemoveHeader(ip);
    ip.SetTos((ip.GetTos() & 0xfc) | 3);
    ip.EnableChecksum();
    packet->AddHeader(ip);
    m_ecnMarked(output, trafficClass, backlog, probability);
}

void
RoceSwitch::DoDispose()
{
    for (auto& event : m_processing)
    {
        event.Cancel();
    }
    if (m_allocator)
    {
        m_allocator->DoDispose();
    }
    if (m_fabric)
    {
        m_fabric->Shutdown();
    }
    for (auto& port : m_ports)
    {
        port->SetReceiveCallback(NetDevice::ReceiveCallback());
        port->SetTxReadyCallback(RoceNetDevice::TxReadyCallback());
        port->SetEgressDequeuedCallback(RoceNetDevice::EgressDequeuedCallback());
        if (auto adapter = port->GetSwitchOutput())
        {
            adapter->Dispose();
        }
        port->SetSwitchOutput(nullptr);
    }
    m_processing.clear();
    m_ports.clear();
    m_routes.clear();
    m_pfcDecisionHook = nullptr;
    m_routingProcess = nullptr;
    m_allocator = nullptr;
    m_queueManager = nullptr;
    m_fabric = nullptr;
    Object::DoDispose();
}
} // namespace ns3
