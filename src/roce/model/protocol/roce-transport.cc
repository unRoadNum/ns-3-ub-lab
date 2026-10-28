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
Is24BitSequenceBefore(uint32_t value, uint32_t frontier)
{
    const uint32_t distance = (frontier - value) & PSN_MASK;
    return distance != 0 && distance < PSN_HALF_RANGE;
}

bool
IsPsnBefore(uint32_t psn, uint32_t expected)
{
    return Is24BitSequenceBefore(psn, expected);
}

bool
IsPsnInWindow(uint32_t psn, uint32_t first, uint32_t next)
{
    const uint32_t width = (next - first) & PSN_MASK;
    const uint32_t offset = (psn - first) & PSN_MASK;
    return width != 0 && width < PSN_HALF_RANGE && offset < width;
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
                          "Maximum payload bytes carried by one Write/Send segment.",
                          UintegerValue(4096),
                          MakeUintegerAccessor(&RoceTransportService::m_pmtu),
                          MakeUintegerChecker<uint32_t>(1, 4096))
            .AddAttribute("RetryTimeout",
                          "RC timeout before replaying the oldest unacknowledged Write/Send.",
                          TimeValue(MicroSeconds(1)),
                          MakeTimeAccessor(&RoceTransportService::m_retryTimeout),
                          MakeTimeChecker(Time(0)))
            .AddAttribute("AckReplayTimeout",
                          "How long a responder retains completed ACKs for peer retries.",
                          TimeValue(MilliSeconds(1)),
                          MakeTimeAccessor(&RoceTransportService::m_ackReplayTimeout),
                          MakeTimeChecker(Time(0)))
            .AddAttribute("MaxRetries",
                          "Maximum RC data replays after the initial transmission.",
                          UintegerValue(3),
                          MakeUintegerAccessor(&RoceTransportService::m_maxRetries),
                          MakeUintegerChecker<uint32_t>())
            .AddAttribute("SendWindow",
                          "Maximum accepted Write/Send operations per QP.",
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
            .AddTraceSource(
                "AbstractReceiveAllocated",
                "Send abstract receive accepted: local QPN, first PSN, arrived bytes; "
                "RQ capacity and RNR are not modeled.",
                MakeTraceSourceAccessor(&RoceTransportService::m_abstractReceiveAllocated),
                "ns3::TracedCallback::Uint32Uint32Uint32")
            .AddTraceSource(
                "AbstractReceiveCompleted",
                "Send abstract receive executed successfully: local QPN, first PSN, "
                "final bytes; RQ/CQ and RNR are not modeled.",
                MakeTraceSourceAccessor(&RoceTransportService::m_abstractReceiveCompleted),
                "ns3::TracedCallback::Uint32Uint32Uint32")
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
    device->SetTxReadyCallback(MakeCallback(&RoceTransportService::OnDeviceTxReady, this));
}

Ptr<RoceQueuePair>
RoceTransportService::CreateQueuePair(uint32_t peerQpn,
                                      Ipv4Address peerAddress,
                                      uint32_t nextPsn,
                                      uint32_t expectedPsn)
{
    if (m_qpnExhausted || m_nextQpn > 0xfffffe)
    {
        return nullptr;
    }
    return CreateQueuePair(m_nextQpn, peerQpn, peerAddress, nextPsn, expectedPsn);
}

Ptr<RoceQueuePair>
RoceTransportService::CreateQueuePair(uint32_t localQpn,
                                      uint32_t peerQpn,
                                      Ipv4Address peerAddress,
                                      uint32_t nextPsn,
                                      uint32_t expectedPsn)
{
    if (!*m_alive || !m_device || localQpn < 3 || localQpn > 0xfffffe || peerQpn < 3 ||
        peerQpn > 0xfffffe || nextPsn > 0xffffff || expectedPsn > 0xffffff ||
        m_usedQpns.find(localQpn) != m_usedQpns.end())
    {
        return nullptr;
    }
    Ptr<RoceQueuePair> qp = CreateObject<RoceQueuePair>();
    qp->m_localQpn = localQpn;
    qp->m_peerQpn = peerQpn;
    qp->m_peerAddress = peerAddress;
    qp->m_nextPsn = nextPsn;
    qp->m_nextPsnToTransmit = nextPsn;
    qp->m_expectedPsn = expectedPsn;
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
    return SubmitData(RoceOperation::WRITE, qpn, id, address, rkey, payload);
}

bool
RoceTransportService::Send(uint32_t qpn, uint64_t id, Ptr<Packet> payload)
{
    return SubmitData(RoceOperation::SEND, qpn, id, 0, 0, payload);
}

bool
RoceTransportService::SubmitData(RoceOperation operation,
                                 uint32_t qpn,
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
    const uint32_t segments = bytes == 0 ? 1u : 1u + (bytes - 1) / m_pmtu;
    if (segments >= PSN_HALF_RANGE)
    {
        return false;
    }
    RoceQueuePair::DataRequest request;
    request.operation = operation;
    request.workRequestId = id;
    request.ssn = qp->m_nextSsn;
    qp->m_nextSsn = (qp->m_nextSsn + 1) & PSN_MASK;
    request.address = address;
    request.rkey = rkey;
    request.bytes = bytes;
    request.firstPsn = qp->m_nextPsn;
    request.lastPsn = (request.firstPsn + segments - 1) & 0xffffff;
    request.segmentCount = segments;
    request.payload = payload->Copy();
    qp->m_requests.push_back(request);
    qp->m_nextPsn = (qp->m_nextPsn + segments) & PSN_MASK;
    EnqueueReadyQp(qpn);
    if (!m_dataPumpEvent.IsPending())
    {
        PumpReadyData();
    }
    return true;
}

bool
RoceTransportService::SendDataSegment(Ptr<RoceQueuePair> qp,
                                      const RoceQueuePair::DataRequest& request,
                                      uint32_t segment)
{
    const uint32_t offset = segment * m_pmtu;
    const uint32_t length = request.bytes == 0 ? 0 : std::min(m_pmtu, request.bytes - offset);
    Ptr<Packet> body = request.payload->CreateFragment(offset, length);
    const bool first = segment == 0;
    const bool last = segment + 1 == request.segmentCount;
    if (first && request.operation == RoceOperation::WRITE)
    {
        RoceRethHeader reth;
        reth.SetVirtualAddress(request.address);
        reth.SetRkey(request.rkey);
        reth.SetDmaLength(request.bytes);
        body->AddHeader(reth);
    }
    RoceBthHeader bth;
    if (request.operation == RoceOperation::SEND)
    {
        bth.SetOpcode(request.segmentCount == 1 ? RoceBthHeader::RC_SEND_ONLY
                                                : (first ? RoceBthHeader::RC_SEND_FIRST
                                                         : (last ? RoceBthHeader::RC_SEND_LAST
                                                                 : RoceBthHeader::RC_SEND_MIDDLE)));
    }
    else
    {
        bth.SetOpcode(request.segmentCount == 1
                          ? RoceBthHeader::RC_RDMA_WRITE_ONLY
                          : (first ? RoceBthHeader::RC_RDMA_WRITE_FIRST
                                   : (last ? RoceBthHeader::RC_RDMA_WRITE_LAST
                                           : RoceBthHeader::RC_RDMA_WRITE_MIDDLE)));
    }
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

void
RoceTransportService::OnDeviceTxReady()
{
    ScheduleDataPump();
}

void
RoceTransportService::ScheduleDataPump(Time delay)
{
    if (!*m_alive || m_dataPumpEvent.IsPending())
    {
        return;
    }
    m_dataPumpEvent = Simulator::Schedule(delay, &RoceTransportService::PumpReadyData, this);
}

void
RoceTransportService::EnqueueReadyQp(uint32_t qpn)
{
    if (m_readyQpSet.insert(qpn).second)
    {
        m_readyQps.push_back(qpn);
    }
}

void
RoceTransportService::PumpReadyData()
{
    m_dataPumpEvent = EventId();
    if (!*m_alive || m_readyQps.empty())
    {
        return;
    }

    const size_t rounds = m_readyQps.size();
    bool waitingForTxReady = false;
    for (size_t i = 0; i < rounds; ++i)
    {
        const uint32_t qpn = m_readyQps.front();
        m_readyQps.pop_front();
        m_readyQpSet.erase(qpn);

        auto found = m_queuePairs.find(qpn);
        if (found == m_queuePairs.end())
        {
            continue;
        }
        Ptr<RoceQueuePair> qp = found->second;
        if (qp->m_error || qp->m_requests.empty())
        {
            continue;
        }

        auto request = qp->m_requests.begin();
        while (request != qp->m_requests.end() && request->nextSegment == request->segmentCount)
        {
            ++request;
        }
        if (request == qp->m_requests.end())
        {
            continue;
        }

        bool blocked = false;
        const uint32_t segment = request->nextSegment;
        if (!SendDataSegment(qp, *request, segment))
        {
            blocked = true;
        }
        else
        {
            ++request->nextSegment;
            qp->m_nextPsnToTransmit = (qp->m_nextPsnToTransmit + 1) & PSN_MASK;
        }
        if (request->nextSegment == request->segmentCount)
        {
            if (request->replayInProgress)
            {
                ++request->retries;
                request->replayInProgress = false;
            }
            if (!request->retryEvent.IsPending())
            {
                request->retryEvent = Simulator::Schedule(m_retryTimeout,
                                                          &RoceTransportService::RetryRequest,
                                                          this,
                                                          qpn,
                                                          request->workRequestId,
                                                          request->firstPsn);
            }
        }

        if (blocked || request->nextSegment < request->segmentCount)
        {
            EnqueueReadyQp(qpn);
            waitingForTxReady = waitingForTxReady || blocked;
        }
        else
        {
            auto nextRequest = std::next(request);
            if (nextRequest != qp->m_requests.end() &&
                nextRequest->nextSegment < nextRequest->segmentCount)
            {
                EnqueueReadyQp(qpn);
            }
        }
    }

    if (!m_readyQps.empty() && !waitingForTxReady)
    {
        ScheduleDataPump();
    }
}

RoceQueuePair::DataRequest*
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
    Ptr<RoceTransportService> keepAlive(this);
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
    const bool send =
        opcode == RoceBthHeader::RC_SEND_ONLY || opcode == RoceBthHeader::RC_SEND_FIRST ||
        opcode == RoceBthHeader::RC_SEND_MIDDLE || opcode == RoceBthHeader::RC_SEND_LAST;
    if (write || send)
    {
        const uint32_t psn = bth.GetPsn();
        const bool first = opcode == RoceBthHeader::RC_RDMA_WRITE_ONLY ||
                           opcode == RoceBthHeader::RC_RDMA_WRITE_FIRST ||
                           opcode == RoceBthHeader::RC_SEND_ONLY ||
                           opcode == RoceBthHeader::RC_SEND_FIRST;
        const bool terminal = opcode == RoceBthHeader::RC_RDMA_WRITE_ONLY ||
                              opcode == RoceBthHeader::RC_RDMA_WRITE_LAST ||
                              opcode == RoceBthHeader::RC_SEND_ONLY ||
                              opcode == RoceBthHeader::RC_SEND_LAST;
        const auto operation = send ? RoceOperation::SEND : RoceOperation::WRITE;
        auto completed = std::find_if(qp->m_responseReplayRecords.begin(),
                                      qp->m_responseReplayRecords.end(),
                                      [psn](const RoceQueuePair::ResponseReplayRecord& response) {
                                          return response.psn == psn;
                                      });
        if (terminal && completed != qp->m_responseReplayRecords.end())
        {
            SendAckOrNak(qp, psn, completed->msn, completed->syndrome);
            return true;
        }
        if (psn != qp->m_expectedPsn)
        {
            // A replay of an already accepted segment is harmless. A future
            // PSN is a gap and must not advance the receive window.
            return IsPsnBefore(psn, qp->m_expectedPsn) ? true : reject();
        }
        if (qp->m_error)
        {
            return reject();
        }
        if (qp->m_closed && (first || !qp->m_incoming.active))
        {
            return reject();
        }
        if (first)
        {
            if (qp->m_incoming.active)
            {
                return reject();
            }
            RoceRethHeader reth;
            if (write)
            {
                if (packet->GetSize() < 16)
                {
                    return reject();
                }
                packet->RemoveHeader(reth);
                if ((terminal && packet->GetSize() != reth.GetDmaLength()) ||
                    (!terminal && packet->GetSize() >= reth.GetDmaLength()))
                {
                    return reject();
                }
            }
            if (packet->GetSize() > m_pmtu || (send && !terminal && packet->GetSize() != m_pmtu))
            {
                return reject();
            }
            qp->m_incoming = {};
            qp->m_incoming.operation = operation;
            qp->m_incoming.active = true;
            qp->m_incoming.firstPsn = psn;
            qp->m_incoming.lastPsn = psn;
            qp->m_incoming.nextPsn = (psn + 1) & PSN_MASK;
            qp->m_incoming.totalBytes = send ? packet->GetSize() : reth.GetDmaLength();
            qp->m_incoming.address = reth.GetVirtualAddress();
            qp->m_incoming.rkey = reth.GetRkey();
            qp->m_incoming.data = packet->Copy();
            qp->m_expectedPsn = qp->m_incoming.nextPsn;
            if (send)
            {
                RoceReceiveContext context{qp->GetQpn(), psn, packet->GetSize(), std::nullopt};
                if (terminal)
                {
                    context.totalBytes = packet->GetSize();
                }
                // Register the in-flight message before callbacks can close its QP.
                auto decision = m_receiveResourceDecision;
                RoceReceiveResource resource =
                    decision.IsNull() ? RoceReceiveResource{Create<Packet>()} : decision(context);
                if (!*m_alive || qp->m_error)
                {
                    return true;
                }
                NS_ABORT_MSG_IF(!resource.buffer || resource.capacity < packet->GetSize(),
                                "Send requires an available receive resource; RNR is not modeled");
                qp->m_incoming.receiveBuffer = resource.buffer;
                qp->m_incoming.receiveCapacity = resource.capacity;
                m_abstractReceiveAllocated(qp->GetQpn(), psn, packet->GetSize());
                if (!*m_alive || qp->m_error)
                {
                    return true;
                }
            }
        }
        else
        {
            if (!qp->m_incoming.active || qp->m_incoming.operation != operation ||
                psn != qp->m_incoming.nextPsn || packet->GetSize() > m_pmtu ||
                (send && (packet->GetSize() == 0 || (!terminal && packet->GetSize() != m_pmtu))))
            {
                return reject();
            }
            const uint64_t assembledBytes =
                uint64_t(qp->m_incoming.data->GetSize()) + packet->GetSize();
            if (send)
            {
                NS_ABORT_MSG_IF(assembledBytes > qp->m_incoming.receiveCapacity,
                                "Send exceeds its abstract receive capacity; RNR is not modeled");
                qp->m_incoming.totalBytes = assembledBytes;
            }
            else if (assembledBytes > qp->m_incoming.totalBytes ||
                     (terminal && assembledBytes != qp->m_incoming.totalBytes))
            {
                return reject();
            }
            qp->m_incoming.data->AddAtEnd(packet);
            qp->m_incoming.lastPsn = psn;
            qp->m_incoming.nextPsn = (psn + 1) & PSN_MASK;
            qp->m_expectedPsn = qp->m_incoming.nextPsn;
        }
        if (terminal)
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
            if (qp->m_requests.empty() ||
                !IsPsnInWindow(bth.GetPsn(),
                               qp->m_requests.front().firstPsn,
                               qp->m_nextPsnToTransmit) ||
                Is24BitSequenceBefore(aeth.GetMsn(), qp->m_lastObservedMsn))
            {
                return reject();
            }

            auto terminalRequest =
                std::find_if(qp->m_requests.begin(),
                             qp->m_requests.end(),
                             [psn = bth.GetPsn()](const RoceQueuePair::DataRequest& candidate) {
                                 return candidate.lastPsn == psn;
                             });
            if (terminalRequest == qp->m_requests.end() ||
                terminalRequest->nextSegment != terminalRequest->segmentCount ||
                terminalRequest->replayInProgress ||
                Is24BitSequenceBefore(aeth.GetMsn(), terminalRequest->ssn))
            {
                return reject();
            }

            std::vector<uint32_t> completed;
            for (auto candidate = qp->m_requests.begin();; ++candidate)
            {
                if (candidate->nextSegment != candidate->segmentCount ||
                    candidate->replayInProgress ||
                    Is24BitSequenceBefore(aeth.GetMsn(), candidate->ssn))
                {
                    return reject();
                }
                completed.push_back(candidate->lastPsn);
                if (candidate == terminalRequest)
                {
                    break;
                }
            }
            qp->m_lastObservedMsn = aeth.GetMsn();
            m_transportAcknowledged(qp->GetQpn(), bth.GetPsn());
            for (const uint32_t completedPsn : completed)
            {
                CompleteRequest(qp, RoceCompletionStatus::SUCCESS, completedPsn);
            }
            return true;
        }
        if (aeth.GetSyndrome() == 0x63)
        {
            auto request =
                std::find_if(qp->m_requests.begin(),
                             qp->m_requests.end(),
                             [psn = bth.GetPsn()](const RoceQueuePair::DataRequest& candidate) {
                                 return candidate.lastPsn == psn &&
                                        candidate.nextSegment == candidate.segmentCount &&
                                        !candidate.replayInProgress;
                             });
            if (request == qp->m_requests.end())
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
    if (qp->m_error || qp->m_executionPending || qp->m_incomingQueue.empty())
    {
        return;
    }
    qp->m_execution = qp->m_incomingQueue.front();
    qp->m_incomingQueue.pop_front();
    qp->m_executionPending = true;
    RoceExecutionRequest request{qp->GetQpn(),
                                 qp->m_execution.operation,
                                 qp->m_execution.address,
                                 qp->m_execution.rkey,
                                 qp->m_execution.totalBytes,
                                 qp->m_execution.data,
                                 qp->m_execution.receiveBuffer};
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
    RoceQueuePair::DataRequest* request = FindRequest(qp, workRequestId, firstPsn);
    if (!request)
    {
        return;
    }
    if (qp->m_error || qp->m_requests.empty())
    {
        return;
    }
    if (&qp->m_requests.front() != request)
    {
        request->retryEvent = Simulator::Schedule(m_retryTimeout,
                                                  &RoceTransportService::RetryRequest,
                                                  this,
                                                  qpn,
                                                  workRequestId,
                                                  firstPsn);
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
    request->retryEvent = EventId();
    EnqueueReadyQp(qp->GetQpn());
    ScheduleDataPump();
}

void
RoceTransportService::BeginExecution(uint32_t qpn, uint32_t psn, RoceExecutionRequest request)
{
    auto found = m_queuePairs.find(qpn);
    if (found == m_queuePairs.end() || found->second->m_error || !found->second->m_executionPending)
    {
        return;
    }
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
    Ptr<RoceTransportService> keepAlive(this);
    auto found = m_queuePairs.find(qpn);
    if (found == m_queuePairs.end())
    {
        return;
    }
    Ptr<RoceQueuePair> qp = found->second;
    if (qp->m_error || !qp->m_executionPending || qp->m_execution.lastPsn != psn)
    {
        return;
    }
    qp->m_executionPending = false;
    const uint8_t syndrome = result.success ? 0x1f : 0x63;
    const uint32_t msn = result.success ? ((qp->m_msn + 1) & PSN_MASK) : qp->m_msn;
    if (result.success)
    {
        qp->m_msn = msn;
    }
    RoceQueuePair::ResponseReplayRecord response{psn, msn, syndrome, result.success};
    response.replayExpiryEvent =
        Simulator::Schedule(m_ackReplayTimeout,
                            &RoceTransportService::ExpireResponseReplayRecord,
                            this,
                            qpn,
                            psn);
    qp->m_responseReplayRecords.push_back(response);
    if (result.success)
    {
        m_executionCompleted(qpn, psn);
        if (!*m_alive || qp->m_error)
        {
            return;
        }
        if (qp->m_execution.operation == RoceOperation::SEND)
        {
            m_abstractReceiveCompleted(qpn, qp->m_execution.firstPsn, qp->m_execution.totalBytes);
            if (!*m_alive || qp->m_error)
            {
                return;
            }
        }
    }
    SendAckOrNak(qp, psn, msn, syndrome);
    qp->m_execution = {};
    if (result.success)
    {
        StartNextExecution(qp);
    }
    else
    {
        FailQueuePair(qp, RoceCompletionStatus::EXECUTION_ERROR);
    }
    MaybeReleaseQueuePair(qpn, qp);
}

void
RoceTransportService::ExpireResponseReplayRecord(uint32_t qpn, uint32_t psn)
{
    auto found = m_queuePairs.find(qpn);
    if (found == m_queuePairs.end() || !*m_alive)
    {
        return;
    }
    Ptr<RoceQueuePair> qp = found->second;
    auto ack = std::find_if(qp->m_responseReplayRecords.begin(),
                            qp->m_responseReplayRecords.end(),
                            [psn](const RoceQueuePair::ResponseReplayRecord& candidate) {
                                return candidate.psn == psn;
                            });
    if (ack != qp->m_responseReplayRecords.end())
    {
        qp->m_responseReplayRecords.erase(ack);
        MaybeReleaseQueuePair(qpn, qp);
    }
}

void
RoceTransportService::SendAckOrNak(Ptr<RoceQueuePair> qp,
                                   uint32_t psn,
                                   uint32_t msn,
                                   uint8_t syndrome)
{
    RoceAethHeader aeth;
    aeth.SetMsn(msn);
    aeth.SetSyndrome(syndrome); // ACK/invalid credit or remote operation error NAK.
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
        [psn](const RoceQueuePair::DataRequest& candidate) { return candidate.lastPsn == psn; });
    if (request == qp->m_requests.end())
    {
        return;
    }
    request->retryEvent.Cancel();
    RoceCompletion completion{qp->GetQpn(),
                              request->workRequestId,
                              request->operation,
                              status,
                              request->bytes,
                              nullptr};
    qp->m_requests.erase(request);
    if (!m_completion.IsNull())
    {
        m_completion(completion);
    }
    EnqueueReadyQp(qp->GetQpn());
    ScheduleDataPump();
    MaybeReleaseQueuePair(qp->GetQpn(), qp);
}

void
RoceTransportService::FailQueuePair(Ptr<RoceQueuePair> qp, RoceCompletionStatus status)
{
    qp->m_error = true;
    qp->m_executionEvent.Cancel();
    qp->m_executionPending = false;
    qp->m_execution = {};
    qp->m_incoming.active = false;
    qp->m_incoming = {};
    qp->m_incomingQueue.clear();
    while (!qp->m_requests.empty())
    {
        auto request = qp->m_requests.begin();
        request->retryEvent.Cancel();
        RoceCompletion completion{qp->GetQpn(),
                                  request->workRequestId,
                                  request->operation,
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
    m_dataPumpEvent.Cancel();
    m_readyQps.clear();
    m_readyQpSet.clear();
    if (m_device)
    {
        m_device->SetReceiveCallback(NetDevice::ReceiveCallback());
        m_device->SetTxReadyCallback(RoceNetDevice::TxReadyCallback());
    }
    for (auto it = m_queuePairs.begin(); it != m_queuePairs.end();)
    {
        Ptr<RoceQueuePair> qp = it->second;
        ++it;
        for (auto& response : qp->m_responseReplayRecords)
        {
            response.replayExpiryEvent.Cancel();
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
    m_receiveResourceDecision = ReceiveResourceDecision();
    m_executor = Executor();
    m_completion = CompletionCallback();
    Object::DoDispose();
}
} // namespace ns3
