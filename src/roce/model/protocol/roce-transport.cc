// SPDX-License-Identifier: GPL-2.0-only
#include "roce-transport.h"

#include "ns3/boolean.h"
#include "ns3/double.h"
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
IsAtomic(RoceOperation operation)
{
    return operation == RoceOperation::COMPARE_SWAP || operation == RoceOperation::FETCH_ADD;
}

bool
IsControlledData(uint8_t opcode)
{
    return opcode == RoceBthHeader::RC_SEND_FIRST || opcode == RoceBthHeader::RC_SEND_MIDDLE ||
           opcode == RoceBthHeader::RC_SEND_LAST || opcode == RoceBthHeader::RC_SEND_ONLY ||
           opcode == RoceBthHeader::RC_RDMA_WRITE_FIRST ||
           opcode == RoceBthHeader::RC_RDMA_WRITE_MIDDLE ||
           opcode == RoceBthHeader::RC_RDMA_WRITE_LAST ||
           opcode == RoceBthHeader::RC_RDMA_WRITE_ONLY ||
           (opcode >= RoceBthHeader::RC_RDMA_READ_RESPONSE_FIRST &&
            opcode <= RoceBthHeader::RC_RDMA_READ_RESPONSE_ONLY);
}

bool
IsResultOperation(RoceOperation operation)
{
    return operation == RoceOperation::READ || IsAtomic(operation);
}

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
    ipv4.EnableChecksum();
    packet->RemoveHeader(ipv4);
    if (!ipv4.IsChecksumOk())
    {
        return false;
    }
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
            .AddAttribute("DcqcnEnabled",
                          "Enable per-QP RoCE ECN/CNP rate control.",
                          BooleanValue(false),
                          MakeBooleanAccessor(&RoceTransportService::m_dcqcnEnabled),
                          MakeBooleanChecker())
            .AddAttribute("InitialRate",
                          "Initial wire rate; zero selects the local port line rate.",
                          DataRateValue(DataRate(0)),
                          MakeDataRateAccessor(&RoceTransportService::m_initialRate),
                          MakeDataRateChecker())
            .AddAttribute("CnpInterval",
                          "Minimum successful CNP submit interval per QP.",
                          TimeValue(MicroSeconds(50)),
                          MakeTimeAccessor(&RoceTransportService::m_cnpInterval),
                          MakeTimeChecker(NanoSeconds(1)))
            .AddAttribute("RateIncreaseTimer",
                          "DCQCN time recovery interval.",
                          TimeValue(MicroSeconds(55)),
                          MakeTimeAccessor(&RoceTransportService::m_rateIncreaseTimer),
                          MakeTimeChecker(NanoSeconds(1)))
            .AddAttribute("AlphaUpdateInterval",
                          "DCQCN alpha decay interval.",
                          TimeValue(MicroSeconds(55)),
                          MakeTimeAccessor(&RoceTransportService::m_alphaUpdateInterval),
                          MakeTimeChecker(NanoSeconds(1)))
            .AddAttribute("AlphaGain",
                          "DCQCN alpha EWMA gain.",
                          DoubleValue(1.0 / 256.0),
                          MakeDoubleAccessor(&RoceTransportService::m_alphaGain),
                          MakeDoubleChecker<double>(0., 1.))
            .AddAttribute("ByteCounterThreshold",
                          "Wire bytes per byte-driven recovery; zero disables.",
                          UintegerValue(10 * 1024 * 1024),
                          MakeUintegerAccessor(&RoceTransportService::m_byteCounterThreshold),
                          MakeUintegerChecker<uint64_t>())
            .AddAttribute("RateAi",
                          "Additive target rate recovery step.",
                          DataRateValue(DataRate("40Mbps")),
                          MakeDataRateAccessor(&RoceTransportService::m_rateAi),
                          MakeDataRateChecker())
            .AddAttribute("HyperAiRate",
                          "Hyper-additive target rate recovery step.",
                          DataRateValue(DataRate("100Mbps")),
                          MakeDataRateAccessor(&RoceTransportService::m_rateHai),
                          MakeDataRateChecker())
            .AddAttribute("FastRecoveryLimit",
                          "DCQCN timer/byte fast recovery threshold.",
                          UintegerValue(5),
                          MakeUintegerAccessor(&RoceTransportService::m_fastRecoveryLimit),
                          MakeUintegerChecker<uint32_t>())
            .AddTraceSource("DcqcnRate",
                            "Rate state update: QPN, alpha, current rate, target rate.",
                            MakeTraceSourceAccessor(&RoceTransportService::m_dcqcnRate),
                            "ns3::RoceTransportService::DcqcnRateCallback")
            .AddTraceSource(
                "PacedCommit",
                "Successful controlled submit: QPN, frame bytes, rate, next eligibility.",
                MakeTraceSourceAccessor(&RoceTransportService::m_pacedCommit),
                "ns3::RoceTransportService::PacedCommitCallback")
            .AddTraceSource("Cnp",
                            "CNP submitted or received: local QPN, true for TX.",
                            MakeTraceSourceAccessor(&RoceTransportService::m_cnp),
                            "ns3::RoceTransportService::CnpCallback")
            .AddAttribute("ExecutionDelay",
                          "One fixed delay before invoking the target executor.",
                          TimeValue(NanoSeconds(0)),
                          MakeTimeAccessor(&RoceTransportService::m_executionDelay),
                          MakeTimeChecker(Seconds(0)))
            .AddAttribute("PathMtu",
                          "Maximum payload bytes per Write/Send or Read response segment.",
                          UintegerValue(4096),
                          MakeUintegerAccessor(&RoceTransportService::m_pmtu),
                          MakeUintegerChecker<uint32_t>(1, 4096))
            .AddAttribute("RetryTimeout",
                          "RC timeout before retrying the oldest unacknowledged operation.",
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
            .AddAttribute(
                "MaxReadOutstanding",
                "Negotiated maximum outstanding Reads plus Atomics and shared replay FIFO depth; "
                "configure the same value at both peers.",
                UintegerValue(1),
                MakeUintegerAccessor(&RoceTransportService::m_maxReadOutstanding),
                MakeUintegerChecker<uint32_t>(1, 65536))
            .AddAttribute("NextQpn",
                          "Next automatically allocated local QPN.",
                          UintegerValue(3),
                          MakeUintegerAccessor(&RoceTransportService::m_nextQpn),
                          MakeUintegerChecker<uint32_t>(3, 0xfffffe))
            .AddTraceSource("ExecutionCompleted",
                            "Abstract target execution completed: QPN, PSN.",
                            MakeTraceSourceAccessor(&RoceTransportService::m_executionCompleted),
                            "ns3::TracedCallback::Uint32Uint32")
            .AddTraceSource(
                "TransportAcknowledged",
                "Requester accepted an RC ACK or Read/Atomic response confirmation: QPN, PSN.",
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
    const DataRate lineRate = m_device->GetDataRate();
    const uint64_t initial =
        m_initialRate.GetBitRate() == 0 ? lineRate.GetBitRate() : m_initialRate.GetBitRate();
    qp->m_rate.Start(DataRate(DcqcnRateState::ClampBitRate(initial, lineRate)), Simulator::Now());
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
RoceTransportService::ReleaseClosedQueuePair(uint32_t qpn)
{
    auto found = m_queuePairs.find(qpn);
    if (!*m_alive || found == m_queuePairs.end() || !found->second->m_closed ||
        !found->second->IsIdle())
    {
        return false;
    }
    CancelCongestionEvents(found->second);
    found->second->m_resultReplay.clear();
    m_queuePairs.erase(found);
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
RoceTransportService::Read(uint32_t qpn,
                           uint64_t id,
                           uint64_t address,
                           uint32_t rkey,
                           uint32_t bytes)
{
    return SubmitData(RoceOperation::READ, qpn, id, address, rkey, nullptr, bytes);
}

bool
RoceTransportService::CompareSwap(uint32_t qpn,
                                  uint64_t id,
                                  uint64_t address,
                                  uint32_t rkey,
                                  uint64_t compare,
                                  uint64_t swap)
{
    return SubmitData(RoceOperation::COMPARE_SWAP,
                      qpn,
                      id,
                      address,
                      rkey,
                      nullptr,
                      8,
                      swap,
                      compare);
}

bool
RoceTransportService::FetchAdd(uint32_t qpn,
                               uint64_t id,
                               uint64_t address,
                               uint32_t rkey,
                               uint64_t add)
{
    return SubmitData(RoceOperation::FETCH_ADD, qpn, id, address, rkey, nullptr, 8, add);
}

bool
RoceTransportService::SubmitData(RoceOperation operation,
                                 uint32_t qpn,
                                 uint64_t id,
                                 uint64_t address,
                                 uint32_t rkey,
                                 Ptr<Packet> payload,
                                 uint32_t resultBytes,
                                 uint64_t swapAdd,
                                 uint64_t compare)
{
    auto found = m_queuePairs.find(qpn);
    if (!*m_alive || found == m_queuePairs.end() || (!payload && !IsResultOperation(operation)))
    {
        return false;
    }
    Ptr<RoceQueuePair> qp = found->second;
    if (qp->m_closed || qp->m_error)
    {
        return false;
    }

    const auto resultOperations =
        std::count_if(qp->m_requests.begin(), qp->m_requests.end(), [](const auto& request) {
            return IsResultOperation(request.operation);
        });
    if ((IsAtomic(operation) && (address & 7u)) ||
        (operation == RoceOperation::READ && uint64_t(resultBytes) > UINT64_MAX - address) ||
        (IsResultOperation(operation) && resultOperations >= m_maxReadOutstanding) ||
        (!IsResultOperation(operation) && qp->m_requests.size() - resultOperations >= m_sendWindow))
    {
        return false;
    }
    const uint32_t bytes = IsResultOperation(operation) ? resultBytes : payload->GetSize();
    if (bytes > 0x80000000u)
    {
        return false;
    }
    const uint32_t segments = IsAtomic(operation) || bytes == 0 ? 1u : 1u + (bytes - 1) / m_pmtu;
    uint64_t reserved = segments;
    for (const auto& pending : qp->m_requests)
    {
        reserved += pending.segmentCount;
    }
    if (segments >= PSN_HALF_RANGE ||
        ((IsResultOperation(operation) || resultOperations > 0) && reserved >= PSN_HALF_RANGE))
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
    request.swapAdd = swapAdd;
    request.compare = compare;
    request.bytes = bytes;
    request.firstPsn = qp->m_nextPsn;
    request.lastPsn = (request.firstPsn + segments - 1) & 0xffffff;
    request.segmentCount = segments;
    request.payload = payload ? payload->Copy() : nullptr;
    if (IsResultOperation(operation))
    {
        request.resultData = Create<Packet>();
    }
    qp->m_requests.push_back(request);
    qp->m_nextPsn = (qp->m_nextPsn + segments) & PSN_MASK;
    EnqueueReadyQp(qpn);
    if (!m_pumpingData && !m_dataPumpEvent.IsPending())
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
    if (IsAtomic(request.operation))
    {
        RoceAtomicEthHeader atomic;
        atomic.SetVirtualAddress(request.address);
        atomic.SetRkey(request.rkey);
        atomic.SetSwapAdd(request.swapAdd);
        atomic.SetCompare(request.compare);
        auto body = Create<Packet>();
        body->AddHeader(atomic);
        RoceBthHeader bth;
        bth.SetOpcode(request.operation == RoceOperation::COMPARE_SWAP
                          ? RoceBthHeader::RC_COMPARE_SWAP
                          : RoceBthHeader::RC_FETCH_ADD);
        bth.SetDestinationQp(qp->m_peerQpn);
        bth.SetPsn(request.firstPsn);
        return SendTransport(qp, bth, body);
    }
    if (request.operation == RoceOperation::READ)
    {
        const uint32_t offset = request.resultNextSegment * m_pmtu;
        RoceRethHeader reth;
        reth.SetVirtualAddress(request.address + offset);
        reth.SetRkey(request.rkey);
        reth.SetDmaLength(request.bytes - offset);
        auto body = Create<Packet>();
        body->AddHeader(reth);
        RoceBthHeader bth;
        bth.SetOpcode(RoceBthHeader::RC_RDMA_READ_REQUEST);
        bth.SetDestinationQp(qp->m_peerQpn);
        bth.SetPsn((request.firstPsn + request.resultNextSegment) & PSN_MASK);
        return SendTransport(qp, bth, body);
    }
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
    Ptr<RoceTransportService> keepAlive(this);
    if (!*m_alive || m_pumpingData || m_readyQps.empty())
    {
        return;
    }
    m_dataPumpEvent = EventId();
    m_pumpingData = true;

    struct PumpScope
    {
        bool& active;

        ~PumpScope()
        {
            active = false;
        }
    } pumpScope{m_pumpingData};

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
        if (qp->m_error)
        {
            continue;
        }
        if (qp->m_cnpPending &&
            (!qp->m_hasSentCnp || Simulator::Now() >= qp->m_lastCnpSent + m_cnpInterval))
        {
            const bool sent = SendCnp(qp);
            if (!IsCurrentQueuePair(qp))
            {
                return;
            }
            if (!sent)
            {
                waitingForTxReady = true;
            }
            EnqueueReadyQp(qpn);
            if (sent)
            {
                MaybeReleaseQueuePair(qpn, qp);
                continue;
            }
        }
        bool responseEligible = true;
        if (m_dcqcnEnabled && HasResultResponse(qp) &&
            Simulator::Now() < qp->m_rate.nextAvailableSendTime)
        {
            const auto response =
                std::find_if(qp->m_resultReplay.begin(),
                             qp->m_resultReplay.end(),
                             [](const auto& record) {
                                 return record.data && record.nextSegment < record.endSegment;
                             });
            if (response->operation == RoceOperation::READ)
            {
                ArmPacing(qp);
                responseEligible = false;
            }
        }
        if (responseEligible && HasResultResponse(qp))
        {
            auto response =
                std::find_if(qp->m_resultReplay.begin(),
                             qp->m_resultReplay.end(),
                             [](const auto& record) {
                                 return record.data && record.nextSegment < record.endSegment;
                             });
            const uint32_t firstPsn = response->firstPsn;
            const uint32_t sentSegment = response->nextSegment;
            const bool sent = SendResultResponse(qp, *response);
            if (!*m_alive || qp->m_error)
            {
                return;
            }
            response = std::find_if(qp->m_resultReplay.begin(),
                                    qp->m_resultReplay.end(),
                                    [firstPsn](const auto& record) {
                                        return record.firstPsn == firstPsn && record.data &&
                                               record.nextSegment < record.endSegment;
                                    });
            if (response == qp->m_resultReplay.end())
            {
                continue;
            }
            if (sent && response->nextSegment == sentSegment)
            {
                ++response->nextSegment;
                if (response->nextSegment == response->endSegment)
                {
                    if (!response->pendingReadReplays.empty())
                    {
                        const auto range = response->pendingReadReplays.front();
                        response->pendingReadReplays.pop_front();
                        response->nextSegment = range.first;
                        response->endSegment = range.second;
                    }
                    else
                    {
                        StartNextExecution(qp);
                    }
                }
            }
            waitingForTxReady = waitingForTxReady || !sent;
            if (HasResultResponse(qp) || qp->m_protocolNak || qp->m_duplicateAckPending ||
                !qp->m_requests.empty() ||
                std::any_of(qp->m_responseReplayRecords.begin(),
                            qp->m_responseReplayRecords.end(),
                            [](const auto& ack) { return ack.pending; }))
            {
                EnqueueReadyQp(qpn);
            }
            MaybeReleaseQueuePair(qpn, qp);
            continue;
        }
        auto pendingAck = std::find_if(qp->m_responseReplayRecords.begin(),
                                       qp->m_responseReplayRecords.end(),
                                       [](const auto& response) { return response.pending; });
        if (pendingAck != qp->m_responseReplayRecords.end() && !HasResultResponse(qp))
        {
            const auto response = *pendingAck;
            pendingAck->pending = false;
            if (!pendingAck->replayExpiryEvent.IsPending())
            {
                pendingAck->replayExpiryEvent =
                    Simulator::Schedule(m_ackReplayTimeout,
                                        &RoceTransportService::ExpireResponseReplayRecord,
                                        this,
                                        qpn,
                                        response.psn);
            }
            const bool sent = SendAckOrNak(qp, response.psn, qp->m_msn, response.syndrome);
            if (!*m_alive || qp->m_error)
            {
                return;
            }
            if (!sent)
            {
                pendingAck = std::find_if(
                    qp->m_responseReplayRecords.begin(),
                    qp->m_responseReplayRecords.end(),
                    [psn = response.psn](const auto& candidate) { return candidate.psn == psn; });
                if (pendingAck != qp->m_responseReplayRecords.end())
                {
                    pendingAck->pending = true;
                }
                waitingForTxReady = true;
            }
            EnqueueReadyQp(qpn);
            continue;
        }
        if (!HasResultResponse(qp) && !qp->m_executionPending && qp->m_incomingQueue.empty())
        {
            if (qp->m_duplicateAckPending && qp->m_lastCompletedPsn)
            {
                qp->m_duplicateAckPending = false;
                const bool sent = SendAckOrNak(qp, *qp->m_lastCompletedPsn, qp->m_msn, 0x1f);
                if (!*m_alive)
                {
                    return;
                }
                if (!IsCurrentQueuePair(qp))
                {
                    continue;
                }
                qp->m_duplicateAckPending = qp->m_duplicateAckPending || !sent;
                waitingForTxReady = waitingForTxReady || !sent;
                EnqueueReadyQp(qpn);
                MaybeReleaseQueuePair(qpn, qp);
                continue;
            }
            if (qp->m_protocolNak)
            {
                const auto nak = *qp->m_protocolNak;
                const bool sent = SendAckOrNak(qp, nak.psn, qp->m_msn, nak.syndrome, nak.dscp);
                if (!*m_alive)
                {
                    return;
                }
                if (!IsCurrentQueuePair(qp))
                {
                    continue;
                }
                if (sent)
                {
                    // Sending invokes synchronous traces. Consume only the NAK
                    // actually submitted, preserving any callback's replacement.
                    if (qp->m_protocolNak && qp->m_protocolNak->psn == nak.psn &&
                        qp->m_protocolNak->syndrome == nak.syndrome &&
                        qp->m_protocolNak->dscp == nak.dscp)
                    {
                        qp->m_protocolNak.reset();
                    }
                    if (nak.syndrome == 0x61)
                    {
                        FailQueuePair(qp, RoceCompletionStatus::EXECUTION_ERROR);
                        if (!*m_alive)
                        {
                            return;
                        }
                    }
                    if (qp->m_protocolNak)
                    {
                        EnqueueReadyQp(qpn);
                    }
                    MaybeReleaseQueuePair(qpn, qp);
                }
                else
                {
                    waitingForTxReady = true;
                    EnqueueReadyQp(qpn);
                }
                continue;
            }
        }
        if (qp->m_requests.empty())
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
        const uint64_t id = request->workRequestId;
        const uint32_t firstPsn = request->firstPsn;
        const bool sent = SendDataSegment(qp, *request, segment);
        if (!*m_alive || qp->m_error)
        {
            return;
        }
        request =
            std::find_if(qp->m_requests.begin(),
                         qp->m_requests.end(),
                         [id, firstPsn](const auto& candidate) {
                             return candidate.workRequestId == id && candidate.firstPsn == firstPsn;
                         });
        if (request == qp->m_requests.end())
        {
            continue;
        }
        if (!sent)
        {
            blocked = true;
        }
        else
        {
            if (IsResultOperation(request->operation))
            {
                request->nextSegment = request->segmentCount;
                request->resultRequestSent = true;
                if (!request->replayInProgress)
                {
                    qp->m_nextPsnToTransmit = (request->lastPsn + 1) & PSN_MASK;
                }
            }
            else
            {
                ++request->nextSegment;
                if (!request->replayInProgress)
                {
                    qp->m_nextPsnToTransmit = (qp->m_nextPsnToTransmit + 1) & PSN_MASK;
                }
            }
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
RoceTransportService::SendTransport(Ptr<RoceQueuePair> qp,
                                    RoceBthHeader bth,
                                    Ptr<Packet> body,
                                    int32_t dscp)
{
    const bool controlled = m_dcqcnEnabled && IsControlledData(bth.GetOpcode());
    qp->m_pacingBlocked = controlled && Simulator::Now() < qp->m_rate.nextAvailableSendTime;
    if (qp->m_pacingBlocked)
    {
        ArmPacing(qp);
        return false;
    }
    uint8_t pad = (4 - body->GetSize() % 4) % 4;
    bth.SetPadCount(pad);
    if (bth.GetOpcode() != RoceBthHeader::CNP)
    {
        bth.SetPkey(qp->m_pkey);
    }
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
    const uint8_t selectedDscp = dscp < 0 ? qp->m_dscp : static_cast<uint8_t>(dscp);
    ipv4.SetTos((selectedDscp << 2) | (controlled ? 2 : 0));
    ipv4.SetPayloadSize(body->GetSize());
    ipv4.SetDontFragment();
    ipv4.EnableChecksum();
    body->AddHeader(ipv4);
    const uint32_t frameBytes = RoceNetDevice::GetFrameBytes(body->GetSize());
    const bool accepted =
        m_device->SendWithPriority(body, m_nextHop, 0x0800, GetDscpPriority(selectedDscp));
    if (accepted && controlled && IsCurrentQueuePair(qp))
    {
        const uint64_t rate = qp->m_rate.currentRate.GetBitRate();
        qp->m_rate.PacketSent(frameBytes + 20, Simulator::Now());
        m_pacedCommit(qp->GetQpn(), frameBytes, rate, qp->m_rate.nextAvailableSendTime);
        if (!IsCurrentQueuePair(qp))
        {
            return true;
        }
        while (m_byteCounterThreshold > 0 &&
               qp->m_rate.bytesSinceLastIncrease >= m_byteCounterThreshold)
        {
            qp->m_rate.bytesSinceLastIncrease -= m_byteCounterThreshold;
            qp->m_rate.Recover(true,
                               m_device->GetDataRate(),
                               m_fastRecoveryLimit,
                               m_rateAi,
                               m_rateHai);
            TraceRate(qp);
            if (!IsCurrentQueuePair(qp))
            {
                return true;
            }
        }
        ArmRateTimers(qp);
    }
    return accepted;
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
    const uint16_t pkey = bth.GetPkey();
    if (bth.GetTransportVersion() != 0 || (pkey & 0x7fff) == 0 ||
        (pkey & 0x7fff) != (qp->m_pkey & 0x7fff) || ((pkey | qp->m_pkey) & 0x8000) == 0 ||
        qp->m_peerAddress != ipv4.GetSource() || packet->GetSize() < 4u + bth.GetPadCount())
    {
        return reject();
    }
    packet->RemoveAtEnd(4 + bth.GetPadCount());
    const uint8_t opcode = bth.GetOpcode();
    qp->m_receivedDscp = ipv4.GetTos() >> 2;
    if (opcode == RoceBthHeader::CNP)
    {
        if (packet->GetSize() != 16 || bth.GetPadCount() != 0)
        {
            return reject();
        }
        if (m_dcqcnEnabled && !qp->m_error)
        {
            ReceiveCnp(qp);
            if (IsCurrentQueuePair(qp) && (ipv4.GetTos() & 3) == 3)
            {
                QueueCnp(qp, ipv4.GetTos() >> 2, bth.GetPkey());
            }
        }
        return true;
    }
    bool feedbackEligible = false;
    const auto dispatch = [&]() -> bool {
        if (opcode == RoceBthHeader::RC_RDMA_READ_REQUEST)
        {
            return ReceiveResultRequest(qp,
                                        bth.GetPsn(),
                                        RoceOperation::READ,
                                        packet,
                                        feedbackEligible)
                       ? true
                       : reject();
        }
        if (opcode == RoceBthHeader::RC_COMPARE_SWAP || opcode == RoceBthHeader::RC_FETCH_ADD)
        {
            const auto operation = opcode == RoceBthHeader::RC_COMPARE_SWAP
                                       ? RoceOperation::COMPARE_SWAP
                                       : RoceOperation::FETCH_ADD;
            return ReceiveResultRequest(qp, bth.GetPsn(), operation, packet, feedbackEligible)
                       ? true
                       : reject();
        }
        if ((opcode >= RoceBthHeader::RC_RDMA_READ_RESPONSE_FIRST &&
             opcode <= RoceBthHeader::RC_RDMA_READ_RESPONSE_ONLY) ||
            opcode == RoceBthHeader::RC_ATOMIC_ACK)
        {
            return ReceiveResultResponse(qp, bth, packet, feedbackEligible) ? true : reject();
        }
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
            if (qp->m_protocolNak && qp->m_protocolNak->syndrome == 0x61)
            {
                return reject();
            }
            // Parse the same payload once, before RC sequence classification. A valid
            // CE packet can signal congestion even when an earlier PSN was lost.
            RoceRethHeader reth;
            bool validData = true;
            if (first && write)
            {
                validData = packet->GetSize() >= 16;
                if (validData)
                {
                    packet->RemoveHeader(reth);
                    validData = terminal ? packet->GetSize() == reth.GetDmaLength()
                                         : packet->GetSize() < reth.GetDmaLength();
                }
            }
            validData = validData && packet->GetSize() <= m_pmtu &&
                        (terminal || packet->GetSize() == m_pmtu) &&
                        (first || packet->GetSize() > 0);
            feedbackEligible = validData;
            auto completed =
                std::find_if(qp->m_responseReplayRecords.begin(),
                             qp->m_responseReplayRecords.end(),
                             [psn, operation](const auto& response) {
                                 return response.psn == psn && response.operation == operation;
                             });
            if (terminal && completed != qp->m_responseReplayRecords.end())
            {
                if (completed->success)
                {
                    qp->m_duplicateAckPending = true;
                    EnqueueReadyQp(qp->GetQpn());
                    ScheduleDataPump();
                }
                return true;
            }
            if (psn != qp->m_expectedPsn)
            {
                // A replay of an already accepted segment is harmless. A future
                // PSN is a gap and must not advance the receive window.
                if (IsPsnBefore(psn, qp->m_expectedPsn))
                {
                    if (validData && qp->m_lastCompletedPsn &&
                        !IsPsnBefore(*qp->m_lastCompletedPsn, psn))
                    {
                        qp->m_duplicateAckPending = true;
                        EnqueueReadyQp(qp->GetQpn());
                        ScheduleDataPump();
                    }
                    return true;
                }
                QueueProtocolNak(qp, 0x60);
                return reject();
            }
            if (qp->m_error)
            {
                feedbackEligible = false;
                return reject();
            }
            if (qp->m_closed && (first || !qp->m_incoming.active))
            {
                feedbackEligible = false;
                return reject();
            }
            if (first)
            {
                if (qp->m_incoming.active)
                {
                    feedbackEligible = false;
                    QueueProtocolNak(qp, 0x61);
                    return reject();
                }
                if (!validData)
                {
                    QueueProtocolNak(qp, 0x61);
                    return reject();
                }
                qp->m_incoming = {};
                qp->m_incoming.dscp = qp->m_receivedDscp;
                qp->m_incoming.operation = operation;
                qp->m_incoming.active = true;
                qp->m_incoming.firstPsn = psn;
                qp->m_incoming.lastPsn = psn;
                qp->m_incoming.nextPsn = (psn + 1) & PSN_MASK;
                qp->m_incoming.totalBytes = send ? packet->GetSize() : reth.GetDmaLength();
                qp->m_incoming.address = reth.GetVirtualAddress();
                qp->m_incoming.rkey = reth.GetRkey();
                qp->m_incoming.data = packet->Copy();
                AcceptExpectedRequest(qp);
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
                    RoceReceiveResource resource = decision.IsNull()
                                                       ? RoceReceiveResource{Create<Packet>()}
                                                       : decision(context);
                    if (!*m_alive || qp->m_error)
                    {
                        return true;
                    }
                    NS_ABORT_MSG_IF(
                        !resource.buffer || resource.capacity < packet->GetSize(),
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
                    psn != qp->m_incoming.nextPsn || !validData)
                {
                    feedbackEligible = false;
                    QueueProtocolNak(qp, 0x61);
                    return reject();
                }
                const uint64_t assembledBytes =
                    uint64_t(qp->m_incoming.data->GetSize()) + packet->GetSize();
                if (send)
                {
                    NS_ABORT_MSG_IF(
                        assembledBytes > qp->m_incoming.receiveCapacity,
                        "Send exceeds its abstract receive capacity; RNR is not modeled");
                    qp->m_incoming.totalBytes = assembledBytes;
                }
                else if (assembledBytes > qp->m_incoming.totalBytes ||
                         (terminal && assembledBytes != qp->m_incoming.totalBytes))
                {
                    feedbackEligible = false;
                    QueueProtocolNak(qp, 0x61);
                    return reject();
                }
                qp->m_incoming.data->AddAtEnd(packet);
                qp->m_incoming.lastPsn = psn;
                qp->m_incoming.nextPsn = (psn + 1) & PSN_MASK;
                AcceptExpectedRequest(qp);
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
                    IsResultOperation(terminalRequest->operation) ||
                    terminalRequest->nextSegment != terminalRequest->segmentCount ||
                    terminalRequest->replayInProgress ||
                    Is24BitSequenceBefore(aeth.GetMsn(), terminalRequest->ssn))
                {
                    return reject();
                }

                std::vector<uint32_t> completed;
                for (auto candidate = qp->m_requests.begin();; ++candidate)
                {
                    if (IsResultOperation(candidate->operation) ||
                        candidate->nextSegment != candidate->segmentCount ||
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
                    if (!*m_alive || qp->m_error)
                    {
                        return true;
                    }
                    CompleteRequest(qp, RoceCompletionStatus::SUCCESS, completedPsn);
                }
                CompleteReadyResults(qp);
                return true;
            }
            if (aeth.GetSyndrome() == 0x60)
            {
                if (qp->m_requests.empty() || !IsPsnInWindow(bth.GetPsn(),
                                                             qp->m_requests.front().firstPsn,
                                                             qp->m_nextPsnToTransmit))
                {
                    return reject();
                }
                AcknowledgeDataBefore(qp, bth.GetPsn(), aeth.GetMsn());
                if (!IsCurrentQueuePair(qp) || qp->m_requests.empty())
                {
                    return true;
                }
                const auto request = qp->m_requests.front();
                qp->m_requests.front().retryEvent.Cancel();
                RetryRequest(qp->GetQpn(), request.workRequestId, request.firstPsn);
                return true;
            }
            if (aeth.GetSyndrome() == 0x63 || aeth.GetSyndrome() == 0x61)
            {
                if (qp->m_requests.empty() || !IsPsnInWindow(bth.GetPsn(),
                                                             qp->m_requests.front().firstPsn,
                                                             qp->m_nextPsnToTransmit))
                {
                    return reject();
                }
                auto request =
                    std::find_if(qp->m_requests.begin(),
                                 qp->m_requests.end(),
                                 [psn = bth.GetPsn()](const RoceQueuePair::DataRequest& candidate) {
                                     return IsPsnInWindow(psn,
                                                          candidate.firstPsn,
                                                          (candidate.lastPsn + 1) & PSN_MASK);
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
    };
    const bool accepted = dispatch();
    if (accepted && opcode == RoceBthHeader::RC_ACK)
    {
        feedbackEligible = true;
    }
    if (feedbackEligible && m_dcqcnEnabled && (ipv4.GetTos() & 3) == 3 && IsCurrentQueuePair(qp))
    {
        QueueCnp(qp, ipv4.GetTos() >> 2, bth.GetPkey());
    }
    return accepted;
}

bool
RoceTransportService::HasResultResponse(Ptr<RoceQueuePair> qp) const
{
    return std::any_of(
        qp->m_resultReplay.begin(),
        qp->m_resultReplay.end(),
        [](const auto& record) { return record.data && record.nextSegment < record.endSegment; });
}

void
RoceTransportService::QueueProtocolNak(Ptr<RoceQueuePair> qp, uint8_t syndrome)
{
    if (qp->m_error || (qp->m_protocolNak && qp->m_protocolNak->syndrome == 0x61) ||
        (syndrome == 0x60 && qp->m_sequenceNakSuppressed))
    {
        return;
    }
    qp->m_protocolNak = RoceQueuePair::ProtocolNak{qp->m_expectedPsn, syndrome, qp->m_receivedDscp};
    if (syndrome == 0x60)
    {
        qp->m_sequenceNakSuppressed = true;
    }
    EnqueueReadyQp(qp->GetQpn());
    ScheduleDataPump();
}

void
RoceTransportService::AcceptExpectedRequest(Ptr<RoceQueuePair> qp)
{
    qp->m_sequenceNakSuppressed = false;
    // A corrected packet can arrive while a gap NAK waits for earlier execution.
    // Its acceptance supersedes that unsent NAK; never send an obsolete ePSN.
    if (qp->m_protocolNak && qp->m_protocolNak->syndrome == 0x60)
    {
        qp->m_protocolNak.reset();
    }
}

bool
RoceTransportService::SendResultResponse(Ptr<RoceQueuePair> qp,
                                         const RoceQueuePair::ResultReplayRecord& response)
{
    const bool atomic = IsAtomic(response.operation);
    const uint32_t segment = response.nextSegment;
    const uint32_t offset = atomic ? 0 : segment * m_pmtu;
    const uint32_t length = atomic                ? 8
                            : response.bytes == 0 ? 0
                                                  : std::min(m_pmtu, response.bytes - offset);
    auto body = response.data->CreateFragment(offset, length);
    const bool first = segment == 0;
    const bool last = segment + 1 == response.segmentCount;
    if (first || last)
    {
        RoceAethHeader aeth;
        // Every AETH, including a duplicate Read response, uses the current MSN (C9-149).
        aeth.SetMsn(qp->m_msn);
        aeth.SetSyndrome(0x1f);
        body->AddHeader(aeth);
    }
    RoceBthHeader bth;
    bth.SetOpcode(atomic                       ? RoceBthHeader::RC_ATOMIC_ACK
                  : response.segmentCount == 1 ? RoceBthHeader::RC_RDMA_READ_RESPONSE_ONLY
                  : first                      ? RoceBthHeader::RC_RDMA_READ_RESPONSE_FIRST
                  : last                       ? RoceBthHeader::RC_RDMA_READ_RESPONSE_LAST
                                               : RoceBthHeader::RC_RDMA_READ_RESPONSE_MIDDLE);
    bth.SetDestinationQp(qp->m_peerQpn);
    bth.SetPsn((response.firstPsn + segment) & PSN_MASK);
    return SendTransport(qp, bth, body);
}

bool
RoceTransportService::ReceiveResultRequest(Ptr<RoceQueuePair> qp,
                                           uint32_t psn,
                                           RoceOperation operation,
                                           Ptr<Packet> packet,
                                           bool& feedbackEligible)
{
    const bool atomic = IsAtomic(operation);
    if (qp->m_protocolNak && qp->m_protocolNak->syndrome == 0x61)
    {
        return false;
    }
    if (packet->GetSize() != (atomic ? 28u : 16u))
    {
        return false;
    }
    RoceRethHeader reth;
    RoceAtomicEthHeader atomicEth;
    if (atomic)
    {
        packet->RemoveHeader(atomicEth);
        reth.SetVirtualAddress(atomicEth.GetVirtualAddress());
        reth.SetRkey(atomicEth.GetRkey());
        reth.SetDmaLength(8);
    }
    else
    {
        packet->RemoveHeader(reth);
        if (uint64_t(reth.GetDmaLength()) > UINT64_MAX - reth.GetVirtualAddress())
        {
            return false;
        }
    }
    feedbackEligible = (!atomic || (reth.GetVirtualAddress() & 7u) == 0);
    auto failed = std::find_if(qp->m_responseReplayRecords.begin(),
                               qp->m_responseReplayRecords.end(),
                               [psn, operation](const auto& response) {
                                   return response.psn == psn && !response.success &&
                                          response.operation == operation;
                               });
    // Errors detected while handling duplicates must never generate another NAK (C9-115).
    if (failed != qp->m_responseReplayRecords.end())
    {
        return true;
    }
    if (qp->m_error)
    {
        return false;
    }
    // Classify against current ePSN before consulting records from an older PSN cycle.
    if (psn != qp->m_expectedPsn)
    {
        if (!IsPsnBefore(psn, qp->m_expectedPsn))
        {
            QueueProtocolNak(qp, 0x60);
            return false;
        }
        // A repeated Read may request any complete original packet subset (9.4.4).
        for (auto it = qp->m_resultReplay.rbegin(); it != qp->m_resultReplay.rend(); ++it)
        {
            auto& response = *it;
            if (response.operation != operation)
            {
                continue;
            }
            if (atomic)
            {
                if (response.firstPsn != psn)
                {
                    continue;
                }
                // A retained Atomic PSN identifies the operation. Never revalidate its
                // address/key/operands or invoke the executor on a duplicate (9.4.5.3).
                if (response.data)
                {
                    response.nextSegment = 0;
                    response.endSegment = response.segmentCount;
                    EnqueueReadyQp(qp->GetQpn());
                    ScheduleDataPump();
                }
                return true;
            }
            const uint32_t segment = (psn - response.firstPsn) & PSN_MASK;
            if (segment >= response.segmentCount)
            {
                continue;
            }
            const uint64_t offset = uint64_t(segment) * m_pmtu;
            const uint64_t end = offset + reth.GetDmaLength();
            if (reth.GetVirtualAddress() != response.address + offset ||
                reth.GetRkey() != response.rkey || end > response.bytes ||
                (response.bytes != 0 && reth.GetDmaLength() == 0) ||
                (end != response.bytes && reth.GetDmaLength() % m_pmtu != 0))
            {
                feedbackEligible = false;
                return false;
            }
            if (response.data)
            {
                // Merge overlapping packet ranges; retain disjoint subsets without
                // emitting packets in the gaps. The number of ranges is bounded by
                // the original response's packet count, not the duplicate count.
                auto ranges = std::move(response.pendingReadReplays);
                if (response.nextSegment < response.endSegment)
                {
                    ranges.emplace_back(response.nextSegment, response.endSegment);
                }
                ranges.emplace_back(segment, response.bytes == 0 ? 1 : 1 + (end - 1) / m_pmtu);
                std::sort(ranges.begin(), ranges.end());
                response.pendingReadReplays.clear();
                for (const auto& range : ranges)
                {
                    auto& pending = response.pendingReadReplays;
                    if (!pending.empty() && range.first <= pending.back().second)
                    {
                        pending.back().second = std::max(pending.back().second, range.second);
                    }
                    else
                    {
                        pending.push_back(range);
                    }
                }
                const auto range = response.pendingReadReplays.front();
                response.pendingReadReplays.pop_front();
                response.nextSegment = range.first;
                response.endSegment = range.second;
                EnqueueReadyQp(qp->GetQpn());
                ScheduleDataPump();
            }
            return true; // Pending execution still owns the one original operation.
        }
        return atomic; // Retired/unknown duplicate Atomic: silent discard (o9-67).
    }
    if (qp->m_closed || qp->m_incoming.active || (atomic && (reth.GetVirtualAddress() & 7u)))
    {
        if (!qp->m_closed)
        {
            QueueProtocolNak(qp, 0x61);
        }
        return false;
    }
    const uint32_t bytes = reth.GetDmaLength();
    const uint32_t count = atomic || bytes == 0 ? 1u : 1u + (bytes - 1) / m_pmtu;
    if (count >= PSN_HALF_RANGE)
    {
        return false;
    }
    if (qp->m_resultReplay.size() >= m_maxReadOutstanding)
    {
        const auto& oldest = qp->m_resultReplay.front();
        if (!oldest.data || oldest.nextSegment != oldest.endSegment)
        {
            return false;
        }
        qp->m_resultReplay.pop_front();
    }
    RoceQueuePair::ResultReplayRecord response;
    response.operation = operation;
    response.firstPsn = psn;
    response.segmentCount = count;
    response.address = reth.GetVirtualAddress();
    response.rkey = reth.GetRkey();
    response.bytes = bytes;
    response.nextSegment = count;
    response.endSegment = count;
    qp->m_resultReplay.push_back(response);
    RoceQueuePair::IncomingData incoming;
    incoming.dscp = qp->m_receivedDscp;
    incoming.operation = operation;
    incoming.firstPsn = psn;
    incoming.lastPsn = (psn + count - 1) & PSN_MASK;
    incoming.totalBytes = bytes;
    incoming.address = response.address;
    incoming.rkey = response.rkey;
    incoming.swapAdd = atomicEth.GetSwapAdd();
    incoming.compare = atomicEth.GetCompare();
    qp->m_expectedPsn = (incoming.lastPsn + 1) & PSN_MASK;
    AcceptExpectedRequest(qp);
    qp->m_incomingQueue.push_back(incoming);
    StartNextExecution(qp);
    return true;
}

bool
RoceTransportService::AcknowledgeDataBefore(Ptr<RoceQueuePair> qp, uint32_t psn, uint32_t msn)
{
    std::vector<uint32_t> completed;
    for (const auto& request : qp->m_requests)
    {
        if (!IsPsnBefore(request.lastPsn, psn) || IsResultOperation(request.operation) ||
            (request.nextSegment != request.segmentCount && !request.replayInProgress) ||
            Is24BitSequenceBefore(msn, request.ssn))
        {
            break;
        }
        completed.push_back(request.lastPsn);
    }
    if (!completed.empty() && !Is24BitSequenceBefore(msn, qp->m_lastObservedMsn))
    {
        qp->m_lastObservedMsn = msn;
    }
    if (!completed.empty())
    {
        m_transportAcknowledged(qp->GetQpn(), psn);
    }
    for (auto last : completed)
    {
        if (!*m_alive || qp->m_error)
        {
            return false;
        }
        CompleteRequest(qp, RoceCompletionStatus::SUCCESS, last);
    }
    return !completed.empty();
}

bool
RoceTransportService::ReceiveResultResponse(Ptr<RoceQueuePair> qp,
                                            const RoceBthHeader& bth,
                                            Ptr<Packet> packet,
                                            bool& feedbackEligible)
{
    if (qp->m_error)
    {
        return false;
    }
    const uint32_t psn = bth.GetPsn();
    auto request =
        std::find_if(qp->m_requests.begin(), qp->m_requests.end(), [psn](const auto& entry) {
            return IsResultOperation(entry.operation) &&
                   ((psn - entry.firstPsn) & PSN_MASK) < entry.segmentCount;
        });
    if (request == qp->m_requests.end() || !request->resultRequestSent)
    {
        return false;
    }
    const uint32_t segment = (psn - request->firstPsn) & PSN_MASK;
    const bool first = segment == 0;
    const bool last = segment + 1 == request->segmentCount;
    const uint8_t expected = IsAtomic(request->operation) ? RoceBthHeader::RC_ATOMIC_ACK
                             : request->segmentCount == 1
                                 ? RoceBthHeader::RC_RDMA_READ_RESPONSE_ONLY
                             : first ? RoceBthHeader::RC_RDMA_READ_RESPONSE_FIRST
                             : last  ? RoceBthHeader::RC_RDMA_READ_RESPONSE_LAST
                                     : RoceBthHeader::RC_RDMA_READ_RESPONSE_MIDDLE;
    if (bth.GetOpcode() != expected)
    {
        return false;
    }
    uint32_t msn = 0;
    if (first || last)
    {
        if (packet->GetSize() < 4)
        {
            return false;
        }
        RoceAethHeader aeth;
        packet->RemoveHeader(aeth);
        // First may carry the pre-increment MSN (C9-148). Only Last/Only,
        // including Atomic ACK, explicitly acknowledges this operation.
        if ((aeth.GetSyndrome() & 0xe0) != 0 ||
            (last && Is24BitSequenceBefore(aeth.GetMsn(), request->ssn)))
        {
            return false;
        }
        msn = aeth.GetMsn();
    }
    const uint32_t length = IsAtomic(request->operation) ? 8
                            : request->bytes == 0
                                ? 0
                                : std::min(m_pmtu, request->bytes - segment * m_pmtu);
    if (packet->GetSize() != length)
    {
        return false;
    }
    feedbackEligible = true;
    if (segment > request->resultNextSegment)
    {
        return false;
    }
    if (segment < request->resultNextSegment)
    {
        return true;
    }
    if (first || last)
    {
        request->resultAckMsn = msn;
    }
    request->resultData->AddAtEnd(packet);
    ++request->resultNextSegment;
    request->retryEvent.Cancel();
    const uint32_t firstPsn = request->firstPsn;
    const uint64_t id = request->workRequestId;
    if (!last)
    {
        request->retryEvent = Simulator::Schedule(m_retryTimeout,
                                                  &RoceTransportService::RetryRequest,
                                                  this,
                                                  qp->GetQpn(),
                                                  id,
                                                  firstPsn);
    }
    if (first)
    {
        AcknowledgeDataBefore(qp, firstPsn, msn);
    }
    if (!*m_alive || qp->m_error)
    {
        return true;
    }
    CompleteReadyResults(qp);
    return true;
}

void
RoceTransportService::CompleteReadyResults(Ptr<RoceQueuePair> qp)
{
    // A later ordinary ACK must never stand in for missing Read/Atomic result bytes.
    // Complete only the contiguous ready operation prefix, in submission order.
    while (*m_alive && !qp->m_error && !qp->m_requests.empty())
    {
        const auto& front = qp->m_requests.front();
        if (!IsResultOperation(front.operation))
        {
            auto result =
                std::find_if(qp->m_requests.begin(), qp->m_requests.end(), [](const auto& r) {
                    return IsResultOperation(r.operation);
                });
            if (result == qp->m_requests.end() || !result->resultAckMsn)
            {
                break;
            }
            const uint32_t psn = result->firstPsn;
            const uint32_t msn = *result->resultAckMsn;
            if (!AcknowledgeDataBefore(qp, psn, msn))
            {
                break;
            }
            continue;
        }
        if (front.resultNextSegment != front.segmentCount)
        {
            break;
        }
        const uint32_t lastPsn = front.lastPsn;
        if (front.resultAckMsn &&
            !Is24BitSequenceBefore(*front.resultAckMsn, qp->m_lastObservedMsn))
        {
            qp->m_lastObservedMsn = *front.resultAckMsn;
        }
        m_transportAcknowledged(qp->GetQpn(), lastPsn);
        if (!*m_alive || qp->m_error)
        {
            break;
        }
        CompleteRequest(qp, RoceCompletionStatus::SUCCESS, lastPsn);
        if (!*m_alive || qp->m_error)
        {
            break;
        }
    }
}

void
RoceTransportService::StartNextExecution(Ptr<RoceQueuePair> qp)
{
    if (qp->m_error || qp->m_executionPending || qp->m_incomingQueue.empty() ||
        HasResultResponse(qp))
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
                                 qp->m_execution.receiveBuffer,
                                 qp->m_execution.swapAdd,
                                 qp->m_execution.compare};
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
    const bool returnsData = IsResultOperation(qp->m_execution.operation);
    const bool success = result.success && (!returnsData || !result.data ||
                                            result.data->GetSize() == qp->m_execution.totalBytes);
    const uint8_t syndrome = success ? 0x1f : 0x63;
    const uint32_t msn = success ? ((qp->m_msn + 1) & PSN_MASK) : qp->m_msn;
    if (success)
    {
        qp->m_msn = msn;
        qp->m_lastCompletedPsn = psn;
    }
    if (returnsData && success)
    {
        auto response = std::find_if(qp->m_resultReplay.rbegin(),
                                     qp->m_resultReplay.rend(),
                                     [first = qp->m_execution.firstPsn](const auto& record) {
                                         return record.firstPsn == first;
                                     });
        NS_ASSERT(response != qp->m_resultReplay.rend());
        response->data = result.data ? result.data->Copy() : Create<Packet>(response->bytes);
        response->nextSegment = 0;
        qp->m_execution = {};
        m_executionCompleted(qpn, psn);
        if (!*m_alive || qp->m_error)
        {
            return;
        }
        EnqueueReadyQp(qpn);
        ScheduleDataPump();
        return;
    }
    const uint32_t responsePsn = returnsData ? qp->m_execution.firstPsn : psn;
    RoceQueuePair::ResponseReplayRecord response{responsePsn,
                                                 msn,
                                                 syndrome,
                                                 success,
                                                 qp->m_execution.operation};
    response.dscp = qp->m_execution.dscp;
    response.replayExpiryEvent =
        Simulator::Schedule(m_ackReplayTimeout,
                            &RoceTransportService::ExpireResponseReplayRecord,
                            this,
                            qpn,
                            responsePsn);
    qp->m_responseReplayRecords.push_back(response);
    if (success)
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
    SendAckOrNak(qp, responsePsn, msn, syndrome);
    if (!*m_alive || qp->m_error)
    {
        return;
    }
    qp->m_execution = {};
    if (success)
    {
        StartNextExecution(qp);
    }
    else
    {
        FailQueuePair(qp, RoceCompletionStatus::EXECUTION_ERROR);
    }
    MaybeReleaseQueuePair(qpn, qp);
    if (qp->m_protocolNak || qp->m_duplicateAckPending)
    {
        EnqueueReadyQp(qpn);
        ScheduleDataPump();
    }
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
        if (ack->pending)
        {
            ack->replayExpiryEvent = EventId();
            return;
        }
        qp->m_responseReplayRecords.erase(ack);
        MaybeReleaseQueuePair(qpn, qp);
    }
}

bool
RoceTransportService::SendAckOrNak(Ptr<RoceQueuePair> qp,
                                   uint32_t psn,
                                   uint32_t msn,
                                   uint8_t syndrome,
                                   int32_t dscp)
{
    if ((syndrome & 0xe0) == 0 && HasResultResponse(qp))
    {
        auto response = std::find_if(qp->m_responseReplayRecords.begin(),
                                     qp->m_responseReplayRecords.end(),
                                     [psn](const auto& candidate) { return candidate.psn == psn; });
        NS_ASSERT(response != qp->m_responseReplayRecords.end());
        response->pending = true;
        EnqueueReadyQp(qp->GetQpn());
        ScheduleDataPump();
        return true;
    }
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
        return true;
    }
    auto response = std::find_if(qp->m_responseReplayRecords.begin(),
                                 qp->m_responseReplayRecords.end(),
                                 [psn](const auto& record) { return record.psn == psn; });
    const uint8_t dataDscp = dscp >= 0 ? static_cast<uint8_t>(dscp)
                             : response == qp->m_responseReplayRecords.end() ? qp->m_receivedDscp
                                                                             : response->dscp;
    return SendTransport(qp, bth, body, qp->m_ackDscp < 0 ? dataDscp : qp->m_ackDscp);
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
                              IsResultOperation(request->operation) &&
                                      status == RoceCompletionStatus::SUCCESS
                                  ? request->resultData
                                  : nullptr};
    qp->m_requests.erase(request);
    if (!m_completion.IsNull())
    {
        auto complete = m_completion;
        complete(completion);
    }
    if (!*m_alive || qp->m_error)
    {
        return;
    }
    EnqueueReadyQp(qp->GetQpn());
    ScheduleDataPump();
    MaybeReleaseQueuePair(qp->GetQpn(), qp);
}

void
RoceTransportService::FailQueuePair(Ptr<RoceQueuePair> qp, RoceCompletionStatus status)
{
    qp->m_error = true;
    qp->m_protocolNak.reset();
    qp->m_duplicateAckPending = false;
    CancelCongestionEvents(qp);
    for (auto& response : qp->m_responseReplayRecords)
    {
        if (response.pending)
        {
            response.pending = false;
            if (!response.replayExpiryEvent.IsPending())
            {
                response.replayExpiryEvent =
                    Simulator::Schedule(m_ackReplayTimeout,
                                        &RoceTransportService::ExpireResponseReplayRecord,
                                        this,
                                        qp->GetQpn(),
                                        response.psn);
            }
        }
    }
    qp->m_executionEvent.Cancel();
    qp->m_executionPending = false;
    qp->m_execution = {};
    qp->m_incoming.active = false;
    qp->m_incoming = {};
    qp->m_incomingQueue.clear();
    qp->m_resultReplay.clear();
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
    if (!*m_alive || !qp->m_closed || !qp->IsIdle() ||
        std::any_of(qp->m_resultReplay.begin(), qp->m_resultReplay.end(), [](const auto& record) {
            return IsAtomic(record.operation);
        }))
    {
        // First response submission does not establish that the peer received
        // the original Atomic value. The manager releases a drained pair explicitly.
        return;
    }
    auto found = m_queuePairs.find(qpn);
    if (found != m_queuePairs.end() && found->second == qp)
    {
        ReleaseClosedQueuePair(qpn);
    }
}

void
RoceTransportService::SetDscpPriority(uint8_t dscp, uint8_t priority)
{
    NS_ABORT_MSG_IF(dscp > 63 || priority > 7, "Invalid DSCP or Ethernet priority");
    m_dscpPriority[dscp] = priority;
}

uint8_t
RoceTransportService::GetDscpPriority(uint8_t dscp) const
{
    NS_ABORT_MSG_IF(dscp > 63, "DSCP must be in range 0..63");
    return m_dscpPriority[dscp];
}

bool
RoceTransportService::IsCurrentQueuePair(Ptr<RoceQueuePair> qp) const
{
    if (!*m_alive || qp->m_error)
    {
        return false;
    }
    const auto found = m_queuePairs.find(qp->GetQpn());
    return found != m_queuePairs.end() && found->second == qp;
}

void
RoceTransportService::ArmPacing(Ptr<RoceQueuePair> qp)
{
    if (qp->m_pacingEvent.IsPending())
    {
        return;
    }
    const Time delay = std::max(Time(0), qp->m_rate.nextAvailableSendTime - Simulator::Now());
    qp->m_pacingEvent =
        Simulator::Schedule(delay, &RoceTransportService::WakeQueuePair, this, qp->GetQpn());
}

void
RoceTransportService::WakeQueuePair(uint32_t qpn)
{
    auto found = m_queuePairs.find(qpn);
    if (!*m_alive || found == m_queuePairs.end() || found->second->m_error)
    {
        return;
    }
    EnqueueReadyQp(qpn);
    ScheduleDataPump();
}

void
RoceTransportService::QueueCnp(Ptr<RoceQueuePair> qp, uint8_t dscp, uint16_t pkey)
{
    qp->m_cnpPending = true;
    qp->m_cnpDataDscp = dscp;
    qp->m_cnpPkey = pkey;
    const Time earliest = qp->m_hasSentCnp ? qp->m_lastCnpSent + m_cnpInterval : Simulator::Now();
    if (earliest > Simulator::Now())
    {
        if (!qp->m_cnpEvent.IsPending())
        {
            qp->m_cnpEvent = Simulator::Schedule(earliest - Simulator::Now(),
                                                 &RoceTransportService::WakeQueuePair,
                                                 this,
                                                 qp->GetQpn());
        }
    }
    else
    {
        EnqueueReadyQp(qp->GetQpn());
        ScheduleDataPump();
    }
}

bool
RoceTransportService::SendCnp(Ptr<RoceQueuePair> qp)
{
    RoceBthHeader bth;
    bth.SetOpcode(RoceBthHeader::CNP);
    bth.SetDestinationQp(qp->m_peerQpn);
    bth.SetPkey(qp->m_cnpPkey);
    const uint8_t dscp = qp->m_cnpDscp < 0 ? qp->m_cnpDataDscp : qp->m_cnpDscp;
    qp->m_cnpPending = false;
    const bool sent = SendTransport(qp, bth, Create<Packet>(16), dscp);
    if (!IsCurrentQueuePair(qp))
    {
        return sent;
    }
    if (sent)
    {
        qp->m_lastCnpSent = Simulator::Now();
        qp->m_hasSentCnp = true;
        m_cnp(qp->GetQpn(), true);
    }
    else
    {
        qp->m_cnpPending = true;
    }
    return sent;
}

void
RoceTransportService::TraceRate(Ptr<RoceQueuePair> qp)
{
    m_dcqcnRate(qp->GetQpn(),
                qp->m_rate.alpha,
                qp->m_rate.currentRate.GetBitRate(),
                qp->m_rate.targetRate.GetBitRate());
}

void
RoceTransportService::ReceiveCnp(Ptr<RoceQueuePair> qp)
{
    qp->m_rate.Congestion(m_device->GetDataRate(), m_alphaGain, Simulator::Now());
    qp->m_pacingEvent.Cancel();
    if (qp->m_rate.nextAvailableSendTime > Simulator::Now())
    {
        ArmPacing(qp);
    }
    qp->m_rate.timeRecoveryEvents = qp->m_rate.byteRecoveryEvents = 0;
    qp->m_rate.bytesSinceLastIncrease = 0;
    qp->m_rateRecoveryStarted = true;
    qp->m_rateIncreaseEvent.Cancel();
    qp->m_alphaEvent.Cancel();
    ArmRateTimers(qp);
    m_cnp(qp->GetQpn(), false);
    if (IsCurrentQueuePair(qp))
    {
        TraceRate(qp);
    }
}

void
RoceTransportService::ArmRateTimers(Ptr<RoceQueuePair> qp)
{
    if (!qp->m_rateRecoveryStarted || !IsCurrentQueuePair(qp))
    {
        return;
    }
    if (!qp->m_rateIncreaseEvent.IsPending())
    {
        qp->m_rateIncreaseEvent = Simulator::Schedule(m_rateIncreaseTimer,
                                                      &RoceTransportService::RateTimer,
                                                      this,
                                                      qp->GetQpn(),
                                                      false);
    }
    if (!qp->m_alphaEvent.IsPending())
    {
        qp->m_alphaEvent = Simulator::Schedule(m_alphaUpdateInterval,
                                               &RoceTransportService::RateTimer,
                                               this,
                                               qp->GetQpn(),
                                               true);
    }
}

void
RoceTransportService::RateTimer(uint32_t qpn, bool alpha)
{
    Ptr<RoceTransportService> keepAlive(this);
    const auto found = m_queuePairs.find(qpn);
    if (!*m_alive || found == m_queuePairs.end() || found->second->m_error)
    {
        return;
    }
    Ptr<RoceQueuePair> qp = found->second;
    // An idle connection retains its rate but does not keep the simulator alive.
    // The next successful controlled submit resumes owner timers.
    if (qp->IsIdle() && Simulator::Now() >= qp->m_rate.nextAvailableSendTime)
    {
        return;
    }
    if (alpha)
    {
        qp->m_rate.DecayAlpha(m_alphaGain);
    }
    else
    {
        qp->m_rate.Recover(false,
                           m_device->GetDataRate(),
                           m_fastRecoveryLimit,
                           m_rateAi,
                           m_rateHai);
    }
    TraceRate(qp);
    if (!IsCurrentQueuePair(qp))
    {
        return;
    }
    if (alpha)
    {
        qp->m_alphaEvent = Simulator::Schedule(m_alphaUpdateInterval,
                                               &RoceTransportService::RateTimer,
                                               this,
                                               qpn,
                                               true);
    }
    else
    {
        qp->m_rateIncreaseEvent = Simulator::Schedule(m_rateIncreaseTimer,
                                                      &RoceTransportService::RateTimer,
                                                      this,
                                                      qpn,
                                                      false);
    }
}

void
RoceTransportService::CancelCongestionEvents(Ptr<RoceQueuePair> qp)
{
    qp->m_pacingEvent.Cancel();
    qp->m_rateIncreaseEvent.Cancel();
    qp->m_alphaEvent.Cancel();
    qp->m_cnpEvent.Cancel();
    qp->m_cnpPending = false;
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
