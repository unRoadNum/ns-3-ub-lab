// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_TRANSPORT_H
#define ROCE_TRANSPORT_H

#include "ns3/ipv4-header.h"
#include "ns3/roce-header.h"
#include "ns3/roce-net-device.h"
#include "ns3/roce-queue-pair.h"
#include "ns3/udp-header.h"

#include <cstdint>
#include <deque>
#include <limits>
#include <memory>
#include <optional>
#include <unordered_map>
#include <unordered_set>

namespace ns3
{

enum class RoceCompletionStatus : uint8_t
{
    SUCCESS,
    EXECUTION_ERROR,
    RETRY_EXHAUSTED,
    ABORTED
};

/** Receiver-local identity and bytes available at Send First/Only. */
struct RoceReceiveContext
{
    uint32_t qpn{0};
    uint32_t firstPsn{0};
    uint32_t arrivedBytes{0};
    // Ordinary SEND First has no total-length field.
    std::optional<uint32_t> totalBytes;
};

enum class RoceReceiveAcceptance : uint8_t
{
    ACCEPTED
};

/** Abstract receive reference; resource shortage/RNR is not modeled. */
struct RoceReceiveResource
{
    Ptr<Packet> buffer;
    uint32_t capacity{std::numeric_limits<uint32_t>::max()};
    RoceReceiveAcceptance acceptance{RoceReceiveAcceptance::ACCEPTED};
};

/** Semantic memory request; the executor need not inspect network headers. */
struct RoceExecutionRequest
{
    uint32_t qpn{0};
    RoceOperation operation{RoceOperation::WRITE};
    uint64_t address{0};
    uint32_t rkey{0};
    uint32_t bytes{0};
    Ptr<Packet> data;
    Ptr<Packet> receiveBuffer; // Send-only abstract target resource, not a wire field.
    uint64_t swapAdd{0};       // CAS replacement or FAA addend.
    uint64_t compare{0};       // CAS comparison; zero for FAA.
};

struct RoceExecutionResult
{
    bool success{true};
    Ptr<Packet> data;
};

/** Completion boundary for workload callbacks and a later CQ implementation. */
struct RoceCompletion
{
    uint32_t qpn{0};
    uint64_t workRequestId{0};
    RoceOperation operation{RoceOperation::WRITE};
    RoceCompletionStatus status{RoceCompletionStatus::SUCCESS};
    uint32_t bytes{0};
    Ptr<Packet> data;
};

/** Node-local RC Write/Send/Read/Atomic service, replay and completion. */
class RoceTransportService : public Object
{
  public:
    using CompletionCallback = Callback<void, const RoceCompletion&>;
    using ExecutionDone = Callback<void, const RoceExecutionResult&>;
    using ReceiveResourceDecision = Callback<RoceReceiveResource, const RoceReceiveContext&>;
    using Executor = Callback<void, const RoceExecutionRequest&, ExecutionDone>;
    static TypeId GetTypeId();
    ~RoceTransportService() override;

    /** Bind the service to its node-local port; configuration is single-use. */
    void Configure(Ptr<RoceNetDevice> device, Ipv4Address localAddress, Mac48Address nextHop);
    /** Create a local QPN with requester Next PSN and responder Expected PSN. */
    Ptr<RoceQueuePair> CreateQueuePair(uint32_t peerQpn,
                                       Ipv4Address peerAddress,
                                       uint32_t nextPsn = 0,
                                       uint32_t expectedPsn = 0);
    Ptr<RoceQueuePair> CreateQueuePair(uint32_t localQpn,
                                       uint32_t peerQpn,
                                       Ipv4Address peerAddress,
                                       uint32_t nextPsn = 0,
                                       uint32_t expectedPsn = 0);

    /** Stop admission and drain accepted work. Atomic results await explicit release. */
    bool CloseQueuePair(uint32_t qpn);

    /**
     * Release a locally closed, idle QP, including retained Atomic results.
     * The connection manager must first stop paired admission and establish
     * that accepted peer work has reached its terminal state and drained.
     */
    bool ReleaseClosedQueuePair(uint32_t qpn);

    void SetDropNextDataPackets(uint32_t count)
    {
        m_dropDataPackets = count;
    }

    void SetDropNextAckPackets(uint32_t count)
    {
        m_dropAckPackets = count;
    }

    void SetExecutor(Executor executor)
    {
        m_executor = executor;
    }

    /** Called once at Send First/Only. Empty selects an always-available resource. */
    void SetReceiveResourceDecision(ReceiveResourceDecision decision)
    {
        m_receiveResourceDecision = decision;
    }

    void SetCompletionCallback(CompletionCallback callback)
    {
        m_completion = callback;
    }

    void SetDscpPriority(uint8_t dscp, uint8_t priority);
    uint8_t GetDscpPriority(uint8_t dscp) const;

    /** Admit one RC Write; returns false for closed, failed, or full QPs. */
    bool Write(uint32_t qpn,
               uint64_t workRequestId,
               uint64_t address,
               uint32_t rkey,
               Ptr<Packet> payload);

    /** Admit an ordinary RC Send, sharing the QP's Write send window. */
    bool Send(uint32_t qpn, uint64_t workRequestId, Ptr<Packet> payload);

    /** 64-bit Atomic; result data is the original value in eight network-order bytes. */
    bool CompareSwap(uint32_t qpn,
                     uint64_t workRequestId,
                     uint64_t address,
                     uint32_t rkey,
                     uint64_t compare,
                     uint64_t swap);
    bool FetchAdd(uint32_t qpn,
                  uint64_t workRequestId,
                  uint64_t address,
                  uint32_t rkey,
                  uint64_t add);

    /** Read reserves response PSNs; completion.data contains the received payload. */
    bool Read(uint32_t qpn,
              uint64_t workRequestId,
              uint64_t address,
              uint32_t rkey,
              uint32_t bytes);

  protected:
    void DoDispose() override;

  private:
    bool SubmitData(RoceOperation operation,
                    uint32_t qpn,
                    uint64_t workRequestId,
                    uint64_t address,
                    uint32_t rkey,
                    Ptr<Packet> payload,
                    uint32_t resultBytes = 0,
                    uint64_t swapAdd = 0,
                    uint64_t compare = 0);
    bool ReceiveResultRequest(Ptr<RoceQueuePair> qp,
                              uint32_t psn,
                              RoceOperation operation,
                              Ptr<Packet> packet,
                              bool& feedbackEligible);
    bool ReceiveResultResponse(Ptr<RoceQueuePair> qp,
                               const RoceBthHeader& bth,
                               Ptr<Packet> packet,
                               bool& feedbackEligible);
    bool SendResultResponse(Ptr<RoceQueuePair> qp,
                            const RoceQueuePair::ResultReplayRecord& response);
    bool HasResultResponse(Ptr<RoceQueuePair> qp) const;
    void QueueProtocolNak(Ptr<RoceQueuePair> qp, uint8_t syndrome);
    void AcceptExpectedRequest(Ptr<RoceQueuePair> qp);
    bool AcknowledgeDataBefore(Ptr<RoceQueuePair> qp, uint32_t psn, uint32_t msn);
    void CompleteReadyResults(Ptr<RoceQueuePair> qp);
    bool Receive(Ptr<NetDevice> device,
                 Ptr<const Packet> packet,
                 uint16_t protocol,
                 const Address& source);
    void OnDeviceTxReady();
    void ScheduleDataPump(Time delay = Seconds(0));
    void PumpReadyData();
    void EnqueueReadyQp(uint32_t qpn);
    bool SendTransport(Ptr<RoceQueuePair> qp,
                       RoceBthHeader bth,
                       Ptr<Packet> body,
                       int32_t dscp = -1);
    bool IsCurrentQueuePair(Ptr<RoceQueuePair> qp) const;
    void ArmPacing(Ptr<RoceQueuePair> qp);
    void WakeQueuePair(uint32_t qpn);
    void QueueCnp(Ptr<RoceQueuePair> qp, uint8_t dscp, uint16_t pkey);
    bool SendCnp(Ptr<RoceQueuePair> qp);
    void ReceiveCnp(Ptr<RoceQueuePair> qp);
    void ArmRateTimers(Ptr<RoceQueuePair> qp);
    void RateTimer(uint32_t qpn, bool alpha);
    void TraceRate(Ptr<RoceQueuePair> qp);
    void CancelCongestionEvents(Ptr<RoceQueuePair> qp);
    void BeginExecution(uint32_t qpn, uint32_t psn, RoceExecutionRequest request);
    void CompleteExecution(uint32_t qpn, uint32_t psn, const RoceExecutionResult& result);
    void CompleteRequest(Ptr<RoceQueuePair> qp, RoceCompletionStatus status, uint32_t psn);
    void FailQueuePair(Ptr<RoceQueuePair> qp, RoceCompletionStatus status);
    bool SendAckOrNak(Ptr<RoceQueuePair> qp,
                      uint32_t psn,
                      uint32_t msn,
                      uint8_t syndrome,
                      int32_t dscp = -1);
    void StartNextExecution(Ptr<RoceQueuePair> qp);
    void RetryRequest(uint32_t qpn, uint64_t workRequestId, uint32_t firstPsn);
    void ExpireResponseReplayRecord(uint32_t qpn, uint32_t psn);
    void MaybeReleaseQueuePair(uint32_t qpn, Ptr<RoceQueuePair> qp);
    bool SendDataSegment(Ptr<RoceQueuePair> qp,
                         const RoceQueuePair::DataRequest& request,
                         uint32_t segment);
    RoceQueuePair::DataRequest* FindRequest(Ptr<RoceQueuePair> qp,
                                            uint64_t workRequestId,
                                            uint32_t firstPsn);

    bool m_dcqcnEnabled{false};
    DataRate m_initialRate{0}, m_rateAi{40000000}, m_rateHai{100000000};
    Time m_cnpInterval{MicroSeconds(50)}, m_rateIncreaseTimer{MicroSeconds(55)},
        m_alphaUpdateInterval{MicroSeconds(55)};
    double m_alphaGain{1.0 / 256.0};
    uint64_t m_byteCounterThreshold{10 * 1024 * 1024};
    uint32_t m_fastRecoveryLimit{5};
    std::array<uint8_t, 64> m_dscpPriority{};
    TracedCallback<uint32_t, double, uint64_t, uint64_t> m_dcqcnRate;
    TracedCallback<uint32_t, uint32_t, uint64_t, Time> m_pacedCommit;
    TracedCallback<uint32_t, bool> m_cnp;
    Ptr<RoceNetDevice> m_device;
    Ipv4Address m_address;
    Mac48Address m_nextHop;
    Time m_executionDelay{NanoSeconds(0)};
    uint32_t m_pmtu{4096};
    Time m_retryTimeout{MicroSeconds(1)};
    Time m_ackReplayTimeout{MilliSeconds(1)};
    uint32_t m_maxRetries{3};
    uint32_t m_sendWindow{16};
    uint32_t m_maxReadOutstanding{1};
    uint32_t m_nextQpn{3};
    bool m_qpnExhausted{false};
    uint32_t m_dropDataPackets{0};
    uint32_t m_dropAckPackets{0};
    ReceiveResourceDecision m_receiveResourceDecision;
    Executor m_executor;
    CompletionCallback m_completion;
    std::unordered_map<uint32_t, Ptr<RoceQueuePair>> m_queuePairs;
    std::unordered_set<uint32_t> m_usedQpns;
    std::deque<uint32_t> m_readyQps;
    std::unordered_set<uint32_t> m_readyQpSet;
    EventId m_dataPumpEvent;
    bool m_pumpingData{false};
    std::shared_ptr<bool> m_alive{std::make_shared<bool>(true)};
    TracedCallback<uint32_t, uint32_t> m_executionCompleted;
    TracedCallback<uint32_t, uint32_t> m_transportAcknowledged;
    TracedCallback<uint32_t, uint32_t, uint32_t> m_abstractReceiveAllocated;
    TracedCallback<uint32_t, uint32_t, uint32_t> m_abstractReceiveCompleted;
    TracedCallback<Ptr<const Packet>> m_drop;
};

/** Decode fixed IPv4/UDP envelope, bounded by wire lengths, excluding Ethernet padding. */
bool DecodeRoceDatagram(Ptr<Packet> packet, Ipv4Header& ipv4, UdpHeader& udp);

} // namespace ns3
#endif // ROCE_TRANSPORT_H
