// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_TRANSPORT_H
#define ROCE_TRANSPORT_H

#include "ns3/ipv4-header.h"
#include "ns3/roce-header.h"
#include "ns3/roce-net-device.h"
#include "ns3/roce-queue-pair.h"
#include "ns3/udp-header.h"

#include <cstdint>
#include <memory>
#include <unordered_map>
#include <unordered_set>

namespace ns3
{

enum class RoceOperation : uint8_t
{
    WRITE
};
enum class RoceCompletionStatus : uint8_t
{
    SUCCESS,
    EXECUTION_ERROR,
    RETRY_EXHAUSTED,
    ABORTED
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

/** Node-local RC service for segmented Write, replay and completion. */
class RoceTransportService : public Object
{
  public:
    using CompletionCallback = Callback<void, const RoceCompletion&>;
    using ExecutionDone = Callback<void, const RoceExecutionResult&>;
    using Executor = Callback<void, const RoceExecutionRequest&, ExecutionDone>;
    static TypeId GetTypeId();
    ~RoceTransportService() override;

    /** Bind the service to its node-local port; configuration is single-use. */
    void Configure(Ptr<RoceNetDevice> device, Ipv4Address localAddress, Mac48Address nextHop);
    /** Create an automatically allocated local QPN for the configured peer. */
    Ptr<RoceQueuePair> CreateQueuePair(uint32_t peerQpn,
                                       Ipv4Address peerAddress,
                                       uint32_t sendPsn = 0,
                                       uint32_t receivePsn = 0);
    Ptr<RoceQueuePair> CreateQueuePair(uint32_t localQpn,
                                       uint32_t peerQpn,
                                       Ipv4Address peerAddress,
                                       uint32_t sendPsn = 0,
                                       uint32_t receivePsn = 0);

    /** Stop new admission and release the QP after accepted work drains. */
    bool CloseQueuePair(uint32_t qpn);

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

    void SetCompletionCallback(CompletionCallback callback)
    {
        m_completion = callback;
    }

    /** Admit one RC Write; returns false for closed, failed, or full QPs. */
    bool Write(uint32_t qpn,
               uint64_t workRequestId,
               uint64_t address,
               uint32_t rkey,
               Ptr<Packet> payload);

  protected:
    void DoDispose() override;

  private:
    bool Receive(Ptr<NetDevice> device,
                 Ptr<const Packet> packet,
                 uint16_t protocol,
                 const Address& source);
    bool SendTransport(Ptr<RoceQueuePair> qp, RoceBthHeader bth, Ptr<Packet> body);
    void BeginExecution(uint32_t qpn, uint32_t psn, RoceExecutionRequest request);
    void CompleteExecution(uint32_t qpn, uint32_t psn, const RoceExecutionResult& result);
    void CompleteRequest(Ptr<RoceQueuePair> qp, RoceCompletionStatus status, uint32_t psn);
    void FailQueuePair(Ptr<RoceQueuePair> qp, RoceCompletionStatus status);
    void SendAck(Ptr<RoceQueuePair> qp, uint32_t psn, bool success);
    void StartNextExecution(Ptr<RoceQueuePair> qp);
    void RetryRequest(uint32_t qpn, uint64_t workRequestId, uint32_t firstPsn);
    void ExpireCompletedAck(uint32_t qpn, uint32_t psn);
    void MaybeReleaseQueuePair(uint32_t qpn, Ptr<RoceQueuePair> qp);
    bool SendWriteSegment(Ptr<RoceQueuePair> qp,
                          const RoceQueuePair::WriteRequest& request,
                          uint32_t segment);
    bool SendWriteRequest(Ptr<RoceQueuePair> qp, RoceQueuePair::WriteRequest& request);
    RoceQueuePair::WriteRequest* FindRequest(Ptr<RoceQueuePair> qp,
                                             uint64_t workRequestId,
                                             uint32_t firstPsn);

    Ptr<RoceNetDevice> m_device;
    Ipv4Address m_address;
    Mac48Address m_nextHop;
    Time m_executionDelay{NanoSeconds(0)};
    uint32_t m_pmtu{4096};
    Time m_retryTimeout{MicroSeconds(1)};
    Time m_ackReplayTimeout{MilliSeconds(1)};
    uint32_t m_maxRetries{3};
    uint32_t m_sendWindow{16};
    uint32_t m_nextQpn{3};
    bool m_qpnExhausted{false};
    uint32_t m_dropDataPackets{0};
    uint32_t m_dropAckPackets{0};
    Executor m_executor;
    CompletionCallback m_completion;
    std::unordered_map<uint32_t, Ptr<RoceQueuePair>> m_queuePairs;
    std::unordered_set<uint32_t> m_usedQpns;
    std::shared_ptr<bool> m_alive{std::make_shared<bool>(true)};
    TracedCallback<uint32_t, uint32_t> m_executionCompleted;
    TracedCallback<uint32_t, uint32_t> m_transportAcknowledged;
    TracedCallback<Ptr<const Packet>> m_drop;
};

/** Decode fixed IPv4/UDP envelope, bounded by wire lengths, excluding Ethernet padding. */
bool DecodeRoceDatagram(Ptr<Packet> packet, Ipv4Header& ipv4, UdpHeader& udp);

} // namespace ns3
#endif // ROCE_TRANSPORT_H
