// SPDX-License-Identifier: GPL-2.0-only
#include "roce-transport.h"

#include "ns3/log.h"
#include "ns3/node.h"
#include "ns3/uinteger.h"

#include <algorithm>
#include <array>
#include <unordered_set>
#include <vector>

namespace ns3
{
NS_LOG_COMPONENT_DEFINE("RoceTransportService");
NS_OBJECT_ENSURE_REGISTERED(RoceTransportService);

namespace
{
constexpr uint32_t PSN_MASK = 0xffffff;
constexpr uint32_t PSN_HALF_RANGE = 0x800000;

bool
IsPsnBefore(uint32_t psn, uint32_t expected)
{
    const uint32_t distance = (expected - psn) & PSN_MASK;
    return distance != 0 && distance < PSN_HALF_RANGE;
}
} // namespace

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
                          "Maximum RDMA payload bytes carried by one Write segment.",
                          UintegerValue(4096),
                          MakeUintegerAccessor(&RoceTransportService::m_pmtu),
                          MakeUintegerChecker<uint32_t>(1, 4096))
            .AddAttribute("RetryTimeout",
                          "RC timeout before replaying the oldest unacknowledged Write.",
                          TimeValue(MicroSeconds(1)),
                          MakeTimeAccessor(&RoceTransportService::m_retryTimeout),
                          MakeTimeChecker(Time(0)))
            .AddAttribute("AckReplayTimeout",
                          "How long a responder retains completed ACKs for peer retries.",
                          TimeValue(MilliSeconds(1)),
                          MakeTimeAccessor(&RoceTransportService::m_ackReplayTimeout),
                          MakeTimeChecker(Time(0)))
            .AddAttribute("MaxRetries",
                          "Maximum RC Write replays after the initial transmission.",
                          UintegerValue(3),
                          MakeUintegerAccessor(&RoceTransportService::m_maxRetries),
                          MakeUintegerChecker<uint32_t>())
            .AddAttribute("SendWindow",
                          "Maximum accepted Write operations per QP.",
                          UintegerValue(16),
                          MakeUintegerAccessor(&RoceTransportService::m_sendWindow),
                          MakeUintegerChecker<uint32_t>(1))
            .AddAttribute("NextQpn",
                          "Next automatically allocated local QPN.",
                          UintegerValue(3),
                          MakeUintegerAccessor(&RoceTransportService::m_nextQpn),
                          MakeUintegerChecker<uint32_t>(3, 0xfffffe))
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
    if (m_qpnExhausted || m_nextQpn > 0xfffffe)
    {
        return nullptr;
    }
    return CreateQueuePair(m_nextQpn, peerQpn, peerAddress, sendPsn, receivePsn);
}

Ptr<RoceQueuePair>
RoceTransportService::CreateQueuePair(uint32_t localQpn,
                                      uint32_t peerQpn,
                                      Ipv4Address peerAddress,
                                      uint32_t sendPsn,
                                      uint32_t receivePsn)
{
    if (!*m_alive || !m_device || localQpn < 3 || localQpn > 0xfffffe || peerQpn < 3 ||
        peerQpn > 0xfffffe || sendPsn > 0xffffff || receivePsn > 0xffffff ||
        m_usedQpns.find(localQpn) != m_usedQpns.end())
    {
        return nullptr;
    }
    Ptr<RoceQueuePair> qp = CreateObject<RoceQueuePair>();
    qp->m_localQpn = localQpn;
    qp->m_peerQpn = peerQpn;
    qp->m_peerAddress = peerAddress;
    qp->m_sendPsn = sendPsn;
    qp->m_receivePsn = receivePsn;
    qp->m_udpSourcePort = 0xc000 | (qp->m_localQpn & 0x3fff);
    m_queuePairs.emplace(qp->GetQpn(), qp);
    m_usedQpns.emplace(localQpn);
    if (localQpn >= m_nextQpn)
    {
        if (localQpn == 0xfffffe)
        {
            m_qpnExhausted = true;
        }
        else
        {
            m_nextQpn = localQpn + 1;
        }
    }
    return qp;
}

bool
RoceTransportService::CloseQueuePair(uint32_t qpn)
{
    auto found = m_queuePairs.find(qpn);
    if (!*m_alive || found == m_queuePairs.end())
    {
        return false;
    }
    found->second->m_closed = true;
    MaybeReleaseQueuePair(qpn, found->second);
    return true;
}

bool
RoceTransportService::Write(uint32_t qpn,
                            uint64_t id,
                            uint64_t address,
                            uint32_t rkey,
                            Ptr<Packet> payload)
{
    auto found = m_queuePairs.find(qpn);
    if (!*m_alive || found == m_queuePairs.end() || !payload)
    {
        return false;
    }
    Ptr<RoceQueuePair> qp = found->second;
    if (qp->m_closed || qp->m_error || qp->m_requests.size() >= m_sendWindow)
    {
        return false;
    }

    const uint32_t bytes = payload->GetSize();
    const uint32_t segments = std::max(1u, (bytes + m_pmtu - 1) / m_pmtu);
    RoceQueuePair::WriteRequest request;
    request.workRequestId = id;
    request.address = address;
    request.rkey = rkey;
    request.bytes = bytes;
    request.firstPsn = qp->m_sendPsn;
    request.lastPsn = (request.firstPsn + segments - 1) & 0xffffff;
    request.segmentCount = segments;
    request.payload = payload->Copy();
    qp->m_requests.push_back(request);
    RoceQueuePair::WriteRequest& accepted = qp->m_requests.back();
    qp->m_sendPsn = (qp->m_sendPsn + segments) & 0xffffff;
    SendWriteRequest(qp, accepted);
    accepted.retryEvent = Simulator::Schedule(m_retryTimeout,
                                              &RoceTransportService::RetryRequest,
                                              this,
                                              qpn,
                                              accepted.workRequestId,
                                              accepted.firstPsn);
    return true;
}

bool
RoceTransportService::SendWriteSegment(Ptr<RoceQueuePair> qp,
                                       const RoceQueuePair::WriteRequest& request,
                                       uint32_t segment)
{
    const uint32_t offset = segment * m_pmtu;
    const uint32_t length = request.bytes == 0 ? 0 : std::min(m_pmtu, request.bytes - offset);
    Ptr<Packet> body = request.payload->CreateFragment(offset, length);
    const bool first = segment == 0;
    const bool last = segment + 1 == request.segmentCount;
    if (first)
    {
        RoceRethHeader reth;
        reth.SetVirtualAddress(request.address);
        reth.SetRkey(request.rkey);
        reth.SetLength(request.bytes);
        body->AddHeader(reth);
    }
    RoceBthHeader bth;
    bth.SetOpcode(request.segmentCount == 1
                      ? RoceBthHeader::RC_RDMA_WRITE_ONLY
                      : (first ? RoceBthHeader::RC_RDMA_WRITE_FIRST
                               : (last ? RoceBthHeader::RC_RDMA_WRITE_LAST
                                       : RoceBthHeader::RC_RDMA_WRITE_MIDDLE)));
    bth.SetDestinationQp(qp->m_peerQpn);
    bth.SetPsn((request.firstPsn + segment) & 0xffffff);
    bth.SetAckRequest(last);
    if (m_dropDataPackets != 0)
    {
        --m_dropDataPackets;
        return true;
    }
    return SendTransport(qp, bth, body);
}

bool
RoceTransportService::SendWriteRequest(Ptr<RoceQueuePair> qp, RoceQueuePair::WriteRequest& request)
{
    while (request.nextSegment < request.segmentCount)
    {
        const uint32_t segment = request.nextSegment;
        if (!SendWriteSegment(qp, request, segment))
        {
            return false;
        }
        ++request.nextSegment;
    }
    return true;
}

RoceQueuePair::WriteRequest*
RoceTransportService::FindRequest(Ptr<RoceQueuePair> qp, uint64_t workRequestId, uint32_t firstPsn)
{
    for (auto& request : qp->m_requests)
    {
        if (request.workRequestId == workRequestId && request.firstPsn == firstPsn)
        {
            return &request;
        }
    }
    return nullptr;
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
    const uint8_t opcode = bth.GetOpcode();
    const bool write = opcode == RoceBthHeader::RC_RDMA_WRITE_ONLY ||
                       opcode == RoceBthHeader::RC_RDMA_WRITE_FIRST ||
                       opcode == RoceBthHeader::RC_RDMA_WRITE_MIDDLE ||
                       opcode == RoceBthHeader::RC_RDMA_WRITE_LAST;
    if (write)
    {
        const uint32_t psn = bth.GetPsn();
        const bool terminal = opcode == RoceBthHeader::RC_RDMA_WRITE_ONLY ||
                              opcode == RoceBthHeader::RC_RDMA_WRITE_LAST;
        auto completed =
            std::find_if(qp->m_completedAcks.begin(),
                         qp->m_completedAcks.end(),
                         [psn](const RoceQueuePair::CompletedAck& ack) { return ack.psn == psn; });
        if (terminal && completed != qp->m_completedAcks.end())
        {
            SendAck(qp, psn, completed->success);
            return true;
        }
        if (psn != qp->m_receivePsn)
        {
            // A replay of an already accepted segment is harmless. A future
            // PSN is a gap and must not advance the receive window.
            return IsPsnBefore(psn, qp->m_receivePsn) ? true : reject();
        }
        if (qp->m_error)
        {
            return reject();
        }
        if (qp->m_closed &&
            (opcode == RoceBthHeader::RC_RDMA_WRITE_ONLY ||
             opcode == RoceBthHeader::RC_RDMA_WRITE_FIRST || !qp->m_incoming.active))
        {
            return reject();
        }
        if (opcode == RoceBthHeader::RC_RDMA_WRITE_ONLY ||
            opcode == RoceBthHeader::RC_RDMA_WRITE_FIRST)
        {
            if (packet->GetSize() < 16)
            {
                return reject();
            }
            RoceRethHeader reth;
            packet->RemoveHeader(reth);
            if (packet->GetSize() > m_pmtu ||
                (opcode == RoceBthHeader::RC_RDMA_WRITE_ONLY &&
                 packet->GetSize() != reth.GetLength()) ||
                (opcode == RoceBthHeader::RC_RDMA_WRITE_FIRST &&
                 packet->GetSize() >= reth.GetLength()))
            {
                return reject();
            }
            qp->m_incoming = {};
            qp->m_incoming.active = opcode == RoceBthHeader::RC_RDMA_WRITE_FIRST;
            qp->m_incoming.firstPsn = psn;
            qp->m_incoming.lastPsn = psn;
            qp->m_incoming.nextPsn = (psn + 1) & PSN_MASK;
            qp->m_incoming.totalBytes = reth.GetLength();
            qp->m_incoming.address = reth.GetVirtualAddress();
            qp->m_incoming.rkey = reth.GetRkey();
            qp->m_incoming.data = packet->Copy();
            qp->m_receivePsn = qp->m_incoming.nextPsn;
            if (opcode == RoceBthHeader::RC_RDMA_WRITE_ONLY)
            {
                qp->m_incoming.active = false;
                qp->m_incomingQueue.push_back(qp->m_incoming);
                qp->m_incoming = {};
                StartNextExecution(qp);
            }
            return true;
        }
        if (!qp->m_incoming.active || psn != qp->m_incoming.nextPsn || packet->GetSize() > m_pmtu)
        {
            return reject();
        }
        const uint32_t assembledBytes = qp->m_incoming.data->GetSize() + packet->GetSize();
        if (assembledBytes > qp->m_incoming.totalBytes ||
            (opcode == RoceBthHeader::RC_RDMA_WRITE_LAST &&
             assembledBytes != qp->m_incoming.totalBytes))
        {
            return reject();
        }
        qp->m_incoming.data->AddAtEnd(packet);
        qp->m_incoming.lastPsn = psn;
        qp->m_incoming.nextPsn = (psn + 1) & PSN_MASK;
        qp->m_receivePsn = qp->m_incoming.nextPsn;
        if (opcode == RoceBthHeader::RC_RDMA_WRITE_LAST)
        {
            qp->m_incoming.active = false;
            qp->m_incomingQueue.push_back(qp->m_incoming);
            qp->m_incoming = {};
            StartNextExecution(qp);
        }
        return true;
    }
    if (bth.GetOpcode() == RoceBthHeader::RC_ACK)
    {
        if (packet->GetSize() != 4)
        {
            return reject();
        }
        RoceAethHeader aeth;
        packet->RemoveHeader(aeth);
        if ((aeth.GetSyndrome() & 0xe0) == 0)
        {
            std::vector<uint32_t> completed;
            bool terminalAck = false;
            for (const auto& candidate : qp->m_requests)
            {
                terminalAck = terminalAck || candidate.lastPsn == bth.GetPsn();
                if (!IsPsnBefore(bth.GetPsn(), candidate.lastPsn) ||
                    candidate.lastPsn == bth.GetPsn())
                {
                    completed.push_back(candidate.lastPsn);
                }
            }
            if (!terminalAck || completed.empty())
            {
                return reject();
            }
            m_transportAcknowledged(qp->GetQpn(), bth.GetPsn());
            for (const uint32_t completedPsn : completed)
            {
                CompleteRequest(qp, RoceCompletionStatus::SUCCESS, completedPsn);
            }
            return true;
        }
        if (aeth.GetSyndrome() == 0x63)
        {
            bool foundRequest = false;
            for (const auto& candidate : qp->m_requests)
            {
                if (candidate.lastPsn == bth.GetPsn())
                {
                    foundRequest = true;
                    break;
                }
            }
            if (!foundRequest)
            {
                return reject();
            }
            FailQueuePair(qp, RoceCompletionStatus::EXECUTION_ERROR);
            return true;
        }
    }
    return reject();
}

void
RoceTransportService::StartNextExecution(Ptr<RoceQueuePair> qp)
{
    if (qp->m_executionPending || qp->m_incomingQueue.empty())
    {
        return;
    }
    qp->m_execution = qp->m_incomingQueue.front();
    qp->m_incomingQueue.pop_front();
    qp->m_executionPending = true;
    RoceExecutionRequest request{qp->GetQpn(),
                                 RoceOperation::WRITE,
                                 qp->m_execution.address,
                                 qp->m_execution.rkey,
                                 qp->m_execution.totalBytes,
                                 qp->m_execution.data};
    qp->m_executionEvent = Simulator::Schedule(m_executionDelay,
                                               &RoceTransportService::BeginExecution,
                                               this,
                                               qp->GetQpn(),
                                               qp->m_execution.lastPsn,
                                               request);
}

void
RoceTransportService::RetryRequest(uint32_t qpn, uint64_t workRequestId, uint32_t firstPsn)
{
    auto found = m_queuePairs.find(qpn);
    if (found == m_queuePairs.end() || !*m_alive)
    {
        return;
    }
    Ptr<RoceQueuePair> qp = found->second;
    RoceQueuePair::WriteRequest* request = FindRequest(qp, workRequestId, firstPsn);
    if (!request)
    {
        return;
    }
    if (!request->replayInProgress && request->nextSegment == request->segmentCount &&
        request->retries >= m_maxRetries)
    {
        FailQueuePair(qp, RoceCompletionStatus::RETRY_EXHAUSTED);
        return;
    }
    if (!request->replayInProgress && request->nextSegment == request->segmentCount)
    {
        request->nextSegment = 0;
        request->replayInProgress = true;
    }
    SendWriteRequest(qp, *request);
    if (request->replayInProgress && request->nextSegment == request->segmentCount)
    {
        ++request->retries;
        request->replayInProgress = false;
    }
    request->retryEvent = Simulator::Schedule(m_retryTimeout,
                                              &RoceTransportService::RetryRequest,
                                              this,
                                              qpn,
                                              workRequestId,
                                              firstPsn);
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
    if (!qp->m_executionPending || qp->m_execution.lastPsn != psn)
    {
        return;
    }
    qp->m_executionPending = false;
    RoceQueuePair::CompletedAck completed{psn, result.success};
    completed.expiryEvent = Simulator::Schedule(m_ackReplayTimeout,
                                                &RoceTransportService::ExpireCompletedAck,
                                                this,
                                                qpn,
                                                psn);
    qp->m_completedAcks.push_back(completed);
    ++qp->m_msn;
    if (result.success)
    {
        m_executionCompleted(qpn, psn);
    }
    SendAck(qp, psn, result.success);
    qp->m_execution = {};
    if (result.success)
    {
        StartNextExecution(qp);
    }
    else
    {
        qp->m_error = true;
        qp->m_incoming.active = false;
        qp->m_incoming = {};
        qp->m_incomingQueue.clear();
    }
    MaybeReleaseQueuePair(qpn, qp);
}

void
RoceTransportService::ExpireCompletedAck(uint32_t qpn, uint32_t psn)
{
    auto found = m_queuePairs.find(qpn);
    if (found == m_queuePairs.end() || !*m_alive)
    {
        return;
    }
    Ptr<RoceQueuePair> qp = found->second;
    auto ack = std::find_if(
        qp->m_completedAcks.begin(),
        qp->m_completedAcks.end(),
        [psn](const RoceQueuePair::CompletedAck& candidate) { return candidate.psn == psn; });
    if (ack != qp->m_completedAcks.end())
    {
        qp->m_completedAcks.erase(ack);
        MaybeReleaseQueuePair(qpn, qp);
    }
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
    if (m_dropAckPackets != 0)
    {
        --m_dropAckPackets;
        return;
    }
    SendTransport(qp, bth, body);
}

void
RoceTransportService::CompleteRequest(Ptr<RoceQueuePair> qp,
                                      RoceCompletionStatus status,
                                      uint32_t psn)
{
    auto request = std::find_if(
        qp->m_requests.begin(),
        qp->m_requests.end(),
        [psn](const RoceQueuePair::WriteRequest& candidate) { return candidate.lastPsn == psn; });
    if (request == qp->m_requests.end())
    {
        return;
    }
    request->retryEvent.Cancel();
    RoceCompletion completion{qp->GetQpn(),
                              request->workRequestId,
                              RoceOperation::WRITE,
                              status,
                              request->bytes,
                              nullptr};
    qp->m_requests.erase(request);
    if (!m_completion.IsNull())
    {
        m_completion(completion);
    }
    MaybeReleaseQueuePair(qp->GetQpn(), qp);
}

void
RoceTransportService::FailQueuePair(Ptr<RoceQueuePair> qp, RoceCompletionStatus status)
{
    qp->m_error = true;
    while (!qp->m_requests.empty())
    {
        auto request = qp->m_requests.begin();
        request->retryEvent.Cancel();
        RoceCompletion completion{qp->GetQpn(),
                                  request->workRequestId,
                                  RoceOperation::WRITE,
                                  status,
                                  request->bytes,
                                  nullptr};
        qp->m_requests.erase(request);
        if (!m_completion.IsNull())
        {
            m_completion(completion);
        }
    }
    MaybeReleaseQueuePair(qp->GetQpn(), qp);
}

void
RoceTransportService::MaybeReleaseQueuePair(uint32_t qpn, Ptr<RoceQueuePair> qp)
{
    if (!*m_alive || !qp->m_closed || !qp->IsIdle())
    {
        return;
    }
    auto found = m_queuePairs.find(qpn);
    if (found != m_queuePairs.end() && found->second == qp)
    {
        m_queuePairs.erase(found);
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
    for (auto it = m_queuePairs.begin(); it != m_queuePairs.end();)
    {
        Ptr<RoceQueuePair> qp = it->second;
        ++it;
        for (auto& ack : qp->m_completedAcks)
        {
            ack.expiryEvent.Cancel();
        }
        for (auto& request : qp->m_requests)
        {
            request.retryEvent.Cancel();
        }
        while (!qp->m_requests.empty())
        {
            CompleteRequest(qp, RoceCompletionStatus::ABORTED, qp->m_requests.front().lastPsn);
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
