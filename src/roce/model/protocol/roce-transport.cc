// SPDX-License-Identifier: GPL-2.0-only
#include "roce-transport.h"

#include "ns3/log.h"
#include "ns3/node.h"
#include "ns3/uinteger.h"

#include <array>

namespace ns3
{
NS_LOG_COMPONENT_DEFINE("RoceTransportService");
NS_OBJECT_ENSURE_REGISTERED(RoceTransportService);

bool
DecodeRoceDatagram(Ptr<Packet> packet, Ipv4Header& ipv4, UdpHeader& udp)
{
    // This first stage supports IPv4 without options or fragmentation.
    if (!packet || packet->GetSize() < 28)
    {
        return false;
    }
    std::array<uint8_t, 28> bytes{};
    packet->CopyData(bytes.data(), bytes.size());
    const uint32_t ipLength = (bytes[2] << 8) | bytes[3];
    const uint32_t udpLength = (bytes[24] << 8) | bytes[25];
    if (bytes[0] != 0x45 || (bytes[6] & 0x3f) || bytes[7] || bytes[9] != 17 || ipLength < 28 ||
        ipLength > packet->GetSize() || udpLength != ipLength - 20 || udpLength < 8)
    {
        return false;
    }
    packet->RemoveAtEnd(packet->GetSize() - ipLength);
    packet->RemoveHeader(ipv4);
    packet->RemoveHeader(udp);
    return udp.GetDestinationPort() == 4791;
}

TypeId
RoceTransportService::GetTypeId()
{
    static TypeId tid =
        TypeId("ns3::RoceTransportService")
            .SetParent<Object>()
            .SetGroupName("Roce")
            .AddConstructor<RoceTransportService>()
            .AddAttribute("ExecutionDelay",
                          "One fixed delay before invoking the target executor.",
                          TimeValue(NanoSeconds(0)),
                          MakeTimeAccessor(&RoceTransportService::m_executionDelay),
                          MakeTimeChecker(Seconds(0)))
            .AddAttribute("PathMtu",
                          "Maximum unsegmented RDMA payload bytes in this stage.",
                          UintegerValue(4096),
                          MakeUintegerAccessor(&RoceTransportService::m_pmtu),
                          MakeUintegerChecker<uint32_t>(1, 4096))
            .AddTraceSource("ExecutionCompleted",
                            "Abstract target execution completed: QPN, PSN.",
                            MakeTraceSourceAccessor(&RoceTransportService::m_executionCompleted),
                            "ns3::TracedCallback::Uint32Uint32")
            .AddTraceSource("TransportAcknowledged",
                            "Requester accepted a successful RC ACK: QPN, PSN.",
                            MakeTraceSourceAccessor(&RoceTransportService::m_transportAcknowledged),
                            "ns3::TracedCallback::Uint32Uint32")
            .AddTraceSource("RxDrop",
                            "Malformed, unsupported or unmatched RC datagram.",
                            MakeTraceSourceAccessor(&RoceTransportService::m_drop),
                            "ns3::Packet::TracedCallback");
    return tid;
}

RoceTransportService::~RoceTransportService()
{
    *m_alive = false;
}

void
RoceTransportService::Configure(Ptr<RoceNetDevice> device,
                                Ipv4Address address,
                                Mac48Address nextHop)
{
    NS_ABORT_MSG_IF(m_device || !device || !device->GetNode() ||
                        GetObject<Node>() != device->GetNode(),
                    "Service and device must belong to the same node and be configured once");
    m_device = device;
    m_address = address;
    m_nextHop = nextHop;
    device->SetReceiveCallback(MakeCallback(&RoceTransportService::Receive, this));
}

Ptr<RoceQueuePair>
RoceTransportService::CreateQueuePair(uint32_t peerQpn,
                                      Ipv4Address peerAddress,
                                      uint32_t sendPsn,
                                      uint32_t receivePsn)
{
    if (!*m_alive || !m_device || peerQpn < 3 || peerQpn > 0xfffffe || sendPsn > 0xffffff ||
        receivePsn > 0xffffff || m_nextQpn > 0xfffffe)
    {
        return nullptr;
    }
    Ptr<RoceQueuePair> qp = CreateObject<RoceQueuePair>();
    qp->m_localQpn = m_nextQpn++;
    qp->m_peerQpn = peerQpn;
    qp->m_peerAddress = peerAddress;
    qp->m_sendPsn = sendPsn;
    qp->m_receivePsn = receivePsn;
    qp->m_udpSourcePort = 0xc000 | (qp->m_localQpn & 0x3fff);
    m_queuePairs.emplace(qp->GetQpn(), qp);
    return qp;
}

bool
RoceTransportService::Write(uint32_t qpn,
                            uint64_t id,
                            uint64_t address,
                            uint32_t rkey,
                            Ptr<Packet> payload)
{
    auto found = m_queuePairs.find(qpn);
    if (!*m_alive || found == m_queuePairs.end() || !payload || payload->GetSize() > m_pmtu)
    {
        return false;
    }
    Ptr<RoceQueuePair> qp = found->second;
    if (qp->m_requestPending)
    {
        return false;
    }
    RoceRethHeader reth;
    reth.SetVirtualAddress(address);
    reth.SetRkey(rkey);
    reth.SetLength(payload->GetSize());
    Ptr<Packet> body = payload->Copy();
    body->AddHeader(reth);
    RoceBthHeader bth;
    bth.SetOpcode(RoceBthHeader::RC_RDMA_WRITE_ONLY);
    bth.SetDestinationQp(qp->m_peerQpn);
    bth.SetPsn(qp->m_sendPsn);
    bth.SetAckRequest(true);
    qp->m_requestPending = true;
    qp->m_pendingPsn = qp->m_sendPsn;
    qp->m_workRequestId = id;
    qp->m_bytes = payload->GetSize();
    if (!SendTransport(qp, bth, body))
    {
        qp->m_requestPending = false;
        return false;
    }
    qp->m_sendPsn = (qp->m_sendPsn + 1) & 0xffffff;
    return true;
}

bool
RoceTransportService::SendTransport(Ptr<RoceQueuePair> qp, RoceBthHeader bth, Ptr<Packet> body)
{
    uint8_t pad = (4 - body->GetSize() % 4) % 4;
    bth.SetPadCount(pad);
    body->AddAtEnd(Create<Packet>(pad + 4)); // IB pad followed by four-byte ICRC placeholder
    body->AddHeader(bth);
    UdpHeader udp;
    udp.SetSourcePort(qp->m_udpSourcePort);
    udp.SetDestinationPort(4791);
    body->AddHeader(udp); // IPv4 RoCEv2 UDP checksum intentionally zero
    Ipv4Header ipv4;
    ipv4.SetSource(m_address);
    ipv4.SetDestination(qp->m_peerAddress);
    ipv4.SetProtocol(17);
    ipv4.SetTtl(64);
    ipv4.SetPayloadSize(body->GetSize());
    ipv4.SetDontFragment();
    ipv4.EnableChecksum();
    body->AddHeader(ipv4);
    return m_device->Send(body, m_nextHop, 0x0800);
}

bool
RoceTransportService::Receive(Ptr<NetDevice>,
                              Ptr<const Packet> input,
                              uint16_t protocol,
                              const Address&)
{
    if (!*m_alive)
    {
        return false;
    }
    Ptr<Packet> packet = input->Copy();
    Ipv4Header ipv4;
    UdpHeader udp;
    auto reject = [&]() {
        m_drop(input);
        return false;
    };
    if (protocol != 0x0800 || !DecodeRoceDatagram(packet, ipv4, udp) ||
        ipv4.GetDestination() != m_address || packet->GetSize() < 16)
    {
        return reject();
    }
    RoceBthHeader bth;
    packet->RemoveHeader(bth);
    auto found = m_queuePairs.find(bth.GetDestinationQp());
    if (found == m_queuePairs.end())
    {
        return reject();
    }
    Ptr<RoceQueuePair> qp = found->second;
    // BTH has no source QPN: use locally configured peer context and wire IPs.
    if (qp->m_peerAddress != ipv4.GetSource() || packet->GetSize() < 4u + bth.GetPadCount())
    {
        return reject();
    }
    packet->RemoveAtEnd(4 + bth.GetPadCount());
    if (bth.GetOpcode() == RoceBthHeader::RC_RDMA_WRITE_ONLY)
    {
        if (qp->m_executionPending || bth.GetPsn() != qp->m_receivePsn || packet->GetSize() < 16)
        {
            return reject();
        }
        RoceRethHeader reth;
        packet->RemoveHeader(reth);
        if (reth.GetLength() != packet->GetSize() || reth.GetLength() > m_pmtu)
        {
            return reject();
        }
        qp->m_executionPending = true;
        RoceExecutionRequest request{qp->GetQpn(),
                                     RoceOperation::WRITE,
                                     reth.GetVirtualAddress(),
                                     reth.GetRkey(),
                                     reth.GetLength(),
                                     packet};
        qp->m_executionEvent = Simulator::Schedule(m_executionDelay,
                                                   &RoceTransportService::BeginExecution,
                                                   this,
                                                   qp->GetQpn(),
                                                   bth.GetPsn(),
                                                   request);
        return true;
    }
    if (bth.GetOpcode() == RoceBthHeader::RC_ACK)
    {
        if (packet->GetSize() != 4 || !qp->m_requestPending || bth.GetPsn() != qp->m_pendingPsn)
        {
            return reject();
        }
        RoceAethHeader aeth;
        packet->RemoveHeader(aeth);
        if ((aeth.GetSyndrome() & 0xe0) == 0)
        {
            m_transportAcknowledged(qp->GetQpn(), bth.GetPsn());
            CompleteRequest(qp, RoceCompletionStatus::SUCCESS);
            return true;
        }
        if (aeth.GetSyndrome() == 0x63)
        {
            CompleteRequest(qp, RoceCompletionStatus::EXECUTION_ERROR);
            return true;
        }
    }
    return reject();
}

void
RoceTransportService::BeginExecution(uint32_t qpn, uint32_t psn, RoceExecutionRequest request)
{
    auto alive = m_alive;
    uint32_t nodeId = m_device->GetNode()->GetId();
    ExecutionDone done([this, alive, nodeId, qpn, psn](const RoceExecutionResult& result) {
        if (!*alive)
        {
            return;
        }
        Simulator::ScheduleWithContext(nodeId, Seconds(0), [this, alive, qpn, psn, result]() {
            if (*alive)
            {
                CompleteExecution(qpn, psn, result);
            }
        });
    });
    if (m_executor.IsNull())
    {
        done(RoceExecutionResult{});
    }
    else
    {
        m_executor(request, done);
    }
}

void
RoceTransportService::CompleteExecution(uint32_t qpn,
                                        uint32_t psn,
                                        const RoceExecutionResult& result)
{
    auto found = m_queuePairs.find(qpn);
    if (found == m_queuePairs.end())
    {
        return;
    }
    Ptr<RoceQueuePair> qp = found->second;
    if (!qp->m_executionPending || qp->m_receivePsn != psn)
    {
        return;
    }
    qp->m_executionPending = false;
    qp->m_receivePsn = (psn + 1) & 0xffffff;
    ++qp->m_msn;
    if (result.success)
    {
        m_executionCompleted(qpn, psn);
    }
    SendAck(qp, psn, result.success);
}

void
RoceTransportService::SendAck(Ptr<RoceQueuePair> qp, uint32_t psn, bool success)
{
    RoceAethHeader aeth;
    aeth.SetMsn(qp->m_msn);
    aeth.SetSyndrome(success ? 0x1f
                             : 0x63); // ACK/invalid credit field or remote operation error NAK
    Ptr<Packet> body = Create<Packet>();
    body->AddHeader(aeth);
    RoceBthHeader bth;
    bth.SetOpcode(RoceBthHeader::RC_ACK);
    bth.SetDestinationQp(qp->m_peerQpn);
    bth.SetPsn(psn);
    SendTransport(qp, bth, body);
}

void
RoceTransportService::CompleteRequest(Ptr<RoceQueuePair> qp, RoceCompletionStatus status)
{
    RoceCompletion completion{qp->GetQpn(),
                              qp->m_workRequestId,
                              RoceOperation::WRITE,
                              status,
                              qp->m_bytes,
                              nullptr};
    qp->m_requestPending = false;
    if (!m_completion.IsNull())
    {
        m_completion(completion);
    }
}

void
RoceTransportService::DoDispose()
{
    *m_alive = false;
    if (m_device)
    {
        m_device->SetReceiveCallback(NetDevice::ReceiveCallback());
    }
    for (auto& [qpn, qp] : m_queuePairs)
    {
        if (qp->m_requestPending)
        {
            CompleteRequest(qp, RoceCompletionStatus::ABORTED);
        }
        qp->Dispose();
    }
    m_queuePairs.clear();
    m_device = nullptr;
    m_executor = Executor();
    m_completion = CompletionCallback();
    Object::DoDispose();
}
} // namespace ns3
