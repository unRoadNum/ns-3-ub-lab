// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/ethernet-header.h"
#include "ns3/ethernet-trailer.h"
#include "ns3/node.h"
#include "ns3/roce-network-helper.h"
#include "ns3/roce-transport.h"
#include "ns3/test.h"
#include "ns3/uinteger.h"

#include <vector>

using namespace ns3;

namespace
{
// Fault injection remains on the real carrier; protocol admission is untouched.
class SendFaultLink : public UbLink
{
  public:
    int64_t dropPsn{-1};
    bool dropAll{false};
    bool duplicate{false};
    bool dropped{false};

    bool TransmitPacket(Ptr<Packet> frame, Ptr<NetDevice> source, Time txTime) override
    {
        auto packet = frame->Copy();
        EthernetHeader ethernet(false);
        packet->RemoveHeader(ethernet);
        EthernetTrailer trailer;
        packet->RemoveTrailer(trailer);
        Ipv4Header ip;
        UdpHeader udp;
        if (DecodeRoceDatagram(packet, ip, udp))
        {
            RoceBthHeader bth;
            packet->RemoveHeader(bth);
            if (bth.GetOpcode() <= 0x04)
            {
                if (dropAll || (!dropped && bth.GetPsn() == dropPsn))
                {
                    dropped = true;
                    return true;
                }
                if (duplicate)
                {
                    UbLink::TransmitPacket(frame->Copy(), source, txTime);
                }
            }
        }
        return UbLink::TransmitPacket(frame, source, txTime);
    }
};

enum class SendMode
{
    BASIC,
    DEFAULT_RESOURCE,
    FIRST_LOSS,
    MIDDLE_LOSS,
    LAST_LOSS,
    ACK_LOSS,
    DUPLICATE,
    PENDING,
    WRAP,
    PIPELINE,
    EXHAUST,
    ERROR,
    CLOSE,
    DISPOSE,
    DISPOSE_DECISION,
    CLOSE_DECISION,
    DISPOSE_ALLOCATED,
    DISPOSE_COMPLETED,
    RAW,
    ISOLATION
};

class RoceSendTest : public TestCase
{
  public:
    explicit RoceSendTest(uint32_t bytes, SendMode mode = SendMode::BASIC)
        : TestCase("Send bytes=" + std::to_string(bytes) +
                   " mode=" + std::to_string(static_cast<int>(mode))),
          m_bytes(bytes),
          m_mode(mode)
    {
    }

  private:
    RoceReceiveResource Allocate(const RoceReceiveContext& context)
    {
        CheckContext(context);
        if (m_mode == SendMode::DISPOSE_DECISION)
        {
            m_responder->Dispose();
            m_requester->Dispose();
        }
        if (m_mode == SendMode::CLOSE_DECISION)
        {
            m_decisionClosed = m_responder->CloseQueuePair(3);
        }
        return {m_buffer, m_bytes};
    }

    void CheckContext(const RoceReceiveContext& context)
    {
        ++m_allocations;
        NS_TEST_ASSERT_MSG_EQ(context.qpn,
                              (m_allocations == 2 && m_mode == SendMode::ISOLATION ? 4u : 3u),
                              "receiver uses its local QP");
        NS_TEST_ASSERT_MSG_EQ(context.firstPsn,
                              m_firstPsn,
                              "receiver derives identity from wire PSN");
        NS_TEST_ASSERT_MSG_EQ(context.arrivedBytes, std::min(4u, m_bytes), "first payload bytes");
        NS_TEST_ASSERT_MSG_EQ(context.totalBytes.has_value(),
                              (m_bytes <= 4),
                              "First has no length");
        if (context.totalBytes)
        {
            NS_TEST_ASSERT_MSG_EQ(*context.totalBytes, m_bytes, "Only supplies the final length");
        }
    }

    void Execute(const RoceExecutionRequest& request, RoceTransportService::ExecutionDone done)
    {
        m_executionOrder.push_back(request.operation);
        if (request.operation == RoceOperation::WRITE)
        {
            done(RoceExecutionResult{});
            return;
        }
        ++m_executions;
        NS_TEST_ASSERT_MSG_EQ(request.bytes, m_bytes, "Last/Only determines complete length");
        NS_TEST_ASSERT_MSG_EQ(request.data->GetSize(), m_bytes, "assembled payload length");
        NS_TEST_ASSERT_MSG_EQ(bool(request.receiveBuffer), true, "Send has a target resource");
        if (m_mode != SendMode::DEFAULT_RESOURCE)
        {
            NS_TEST_ASSERT_MSG_EQ(request.receiveBuffer, m_buffer, "resource reaches the executor");
        }
        std::vector<uint8_t> data(m_bytes);
        request.data->CopyData(data.data(), data.size());
        NS_TEST_ASSERT_MSG_EQ((data == m_payload), true, "wire payload is unchanged");
        const RoceExecutionResult result{m_mode != SendMode::ERROR};
        if (m_mode == SendMode::PENDING || m_mode == SendMode::DISPOSE)
        {
            Simulator::Schedule(MicroSeconds(25), [done, result]() {
                done(result);
                done(result);
            });
        }
        else
        {
            done(result);
            done(result);
        }
    }

    void Completed(const RoceCompletion& completion)
    {
        m_completions.push_back(completion);
    }

    void Allocated(uint32_t, uint32_t, uint32_t)
    {
        ++m_allocatedTraces;
        if (m_mode == SendMode::CLOSE)
        {
            NS_TEST_ASSERT_MSG_EQ(m_responder->CloseQueuePair(3),
                                  true,
                                  "close an accepted message");
        }
        if (m_mode == SendMode::DISPOSE_ALLOCATED)
        {
            m_responder->Dispose();
            m_requester->Dispose();
        }
    }

    void ReceiveCompleted(uint32_t, uint32_t, uint32_t bytes)
    {
        ++m_receiveCompletions;
        NS_TEST_ASSERT_MSG_EQ(bytes, m_bytes, "abstract receive completes at final length");
        if (m_mode == SendMode::DISPOSE_COMPLETED)
        {
            m_responder->Dispose();
            m_requester->Dispose();
        }
    }

    void Dropped(Ptr<const Packet>)
    {
        ++m_drops;
    }

    void DataFrame(Ptr<const Packet> frame)
    {
        auto packet = frame->Copy();
        EthernetHeader ethernet(false);
        packet->RemoveHeader(ethernet);
        EthernetTrailer trailer;
        packet->RemoveTrailer(trailer);
        Ipv4Header ip;
        UdpHeader udp;
        NS_TEST_ASSERT_MSG_EQ(DecodeRoceDatagram(packet, ip, udp), true, "valid wire envelope");
        RoceBthHeader bth;
        packet->RemoveHeader(bth);
        packet->RemoveAtEnd(4 + bth.GetPadCount());
        if (bth.GetOpcode() >= 0x06)
        {
            if (m_mode == SendMode::PIPELINE && bth.GetPsn() == 4)
            {
                m_pipelineBeforeCompletion = m_completions.empty();
            }
            return;
        }
        const uint32_t segment = (bth.GetPsn() - m_firstPsn) & 0xffffff;
        if (m_mode == SendMode::ISOLATION && bth.GetDestinationQp() == 4)
        {
            return;
        }
        NS_TEST_ASSERT_MSG_LT(segment, 3u, "wire PSN lies in the submitted message");
        if (segment >= 3)
        {
            return;
        }
        const uint32_t offset = segment * 4;
        const uint32_t length = std::min(4u, m_bytes - offset);
        NS_TEST_ASSERT_MSG_EQ(packet->GetSize(), length, "Send carries payload without RETH");
        const uint8_t expectedOpcode =
            m_bytes <= 4 ? 0x04 : (segment == 0 ? 0x00 : (segment == 1 ? 0x01 : 0x02));
        NS_TEST_ASSERT_MSG_EQ(bth.GetOpcode(), expectedOpcode, "IBTA ordinary SEND opcode");
        std::vector<uint8_t> bytes(length);
        packet->CopyData(bytes.data(), bytes.size());
        const std::vector<uint8_t> expected(m_payload.begin() + offset,
                                            m_payload.begin() + offset + length);
        NS_TEST_ASSERT_MSG_EQ((bytes == expected), true, "payload starts immediately after BTH");
        m_opcodes.push_back(bth.GetOpcode());
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto sourceNode = CreateObject<Node>();
        auto targetNode = CreateObject<Node>();
        auto switchNode = CreateObject<Node>();
        auto source =
            helper.AddPort(sourceNode, Mac48Address("00:00:00:00:40:01"), DataRate("8Gbps"));
        auto left =
            helper.AddPort(switchNode, Mac48Address("00:00:00:00:40:02"), DataRate("8Gbps"));
        auto right =
            helper.AddPort(switchNode, Mac48Address("00:00:00:00:40:03"), DataRate("8Gbps"));
        auto target =
            helper.AddPort(targetNode, Mac48Address("00:00:00:00:40:04"), DataRate("8Gbps"));
        auto faultLink = CreateObject<SendFaultLink>();
        faultLink->SetAttribute("Delay", TimeValue(NanoSeconds(1)));
        source->Attach(faultLink);
        left->Attach(faultLink);
        faultLink->dropPsn = m_mode == SendMode::FIRST_LOSS    ? 0
                             : m_mode == SendMode::MIDDLE_LOSS ? 1
                             : m_mode == SendMode::LAST_LOSS   ? 2
                                                               : -1;
        faultLink->dropAll = m_mode == SendMode::EXHAUST;
        faultLink->duplicate = m_mode == SendMode::DUPLICATE;
        helper.Connect(right, target, NanoSeconds(1));
        auto sw = helper.InstallSwitch(switchNode);
        sw->AddRoute(Ipv4Address("10.4.0.1"),
                     left,
                     Mac48Address::ConvertFrom(source->GetAddress()));
        sw->AddRoute(Ipv4Address("10.4.0.2"),
                     right,
                     Mac48Address::ConvertFrom(target->GetAddress()));
        auto requester = helper.InstallEndpoint(sourceNode,
                                                source,
                                                Ipv4Address("10.4.0.1"),
                                                Mac48Address::ConvertFrom(left->GetAddress()));
        auto responder = helper.InstallEndpoint(targetNode,
                                                target,
                                                Ipv4Address("10.4.0.2"),
                                                Mac48Address::ConvertFrom(right->GetAddress()));
        requester->SetAttribute("PathMtu", UintegerValue(4));
        responder->SetAttribute("PathMtu", UintegerValue(4));
        requester->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(10)));
        m_responder = responder;
        m_requester = requester;
        m_firstPsn = m_mode == SendMode::WRAP ? 0xfffffe : m_mode == SendMode::PIPELINE ? 1 : 0;
        const uint32_t initialPsn = m_mode == SendMode::PIPELINE ? 0 : m_firstPsn;
        auto requesterQp = requester->CreateQueuePair(3, Ipv4Address("10.4.0.2"), initialPsn);
        auto responderQp = responder->CreateQueuePair(3, Ipv4Address("10.4.0.1"), 0, initialPsn);
        if (m_mode == SendMode::ACK_LOSS || m_mode == SendMode::PIPELINE)
        {
            responder->SetDropNextAckPackets(1);
        }
        if (m_mode == SendMode::PIPELINE)
        {
            source->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(100));
            responder->SetAttribute("ExecutionDelay", TimeValue(MicroSeconds(1)));
        }
        if (m_mode == SendMode::ISOLATION)
        {
            requester->CreateQueuePair(4, 4, Ipv4Address("10.4.0.2"));
            responder->CreateQueuePair(4, 4, Ipv4Address("10.4.0.1"));
        }
        m_buffer = Create<Packet>();
        if (m_mode != SendMode::DEFAULT_RESOURCE)
        {
            responder->SetReceiveResourceDecision(MakeCallback(&RoceSendTest::Allocate, this));
        }
        responder->TraceConnectWithoutContext("RxDrop", MakeCallback(&RoceSendTest::Dropped, this));
        responder->TraceConnectWithoutContext("AbstractReceiveAllocated",
                                              MakeCallback(&RoceSendTest::Allocated, this));
        responder->TraceConnectWithoutContext("AbstractReceiveCompleted",
                                              MakeCallback(&RoceSendTest::ReceiveCompleted, this));
        responder->SetExecutor(MakeCallback(&RoceSendTest::Execute, this));
        requester->SetCompletionCallback(MakeCallback(&RoceSendTest::Completed, this));
        source->TraceConnectWithoutContext("PhyTxBegin",
                                           MakeCallback(&RoceSendTest::DataFrame, this));
        for (uint32_t i = 0; i < m_bytes; ++i)
        {
            m_payload.push_back(i + 1);
        }
        Simulator::ScheduleWithContext(
            sourceNode->GetId(),
            Seconds(0),
            [this, requester, source, left]() {
                if (m_mode == SendMode::PIPELINE)
                {
                    NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 4000, 0x1000, 1, Create<Packet>(4)),
                                          true,
                                          "leading Write");
                }
                if (m_mode == SendMode::RAW)
                {
                    // No requester descriptor or task metadata exists for these wire packets.
                    for (uint32_t segment = 0; segment < 3; ++segment)
                    {
                        auto packet =
                            Create<Packet>(m_payload.data() + segment * 4, segment == 2 ? 2 : 4);
                        RoceBthHeader bth;
                        bth.SetOpcode(segment); // IBTA SEND First/Middle/Last: 0,1,2.
                        bth.SetDestinationQp(3);
                        bth.SetPsn(segment);
                        bth.SetPadCount(segment == 2 ? 2 : 0);
                        packet->AddAtEnd(Create<Packet>(segment == 2 ? 6 : 4));
                        packet->AddHeader(bth);
                        UdpHeader udp;
                        udp.SetSourcePort(49155);
                        udp.SetDestinationPort(4791);
                        packet->AddHeader(udp);
                        Ipv4Header ip;
                        ip.SetSource(Ipv4Address("10.4.0.1"));
                        ip.SetDestination(Ipv4Address("10.4.0.2"));
                        ip.SetProtocol(17);
                        ip.SetTtl(64);
                        ip.SetPayloadSize(packet->GetSize());
                        ip.EnableChecksum();
                        packet->AddHeader(ip);
                        if (segment == 1)
                        {
                            auto mismatch = packet->Copy();
                            mismatch->RemoveHeader(ip);
                            mismatch->RemoveHeader(udp);
                            mismatch->RemoveHeader(bth);
                            bth.SetOpcode(0x07); // Write Middle cannot continue a Send.
                            mismatch->AddHeader(bth);
                            mismatch->AddHeader(udp);
                            mismatch->AddHeader(ip);
                            source->Send(mismatch, left->GetAddress(), 0x0800);
                        }
                        NS_TEST_ASSERT_MSG_EQ(source->Send(packet, left->GetAddress(), 0x0800),
                                              true,
                                              "raw SEND frame accepted");
                    }
                    return;
                }
                NS_TEST_ASSERT_MSG_EQ(
                    requester->Send(3, 4001, Create<Packet>(m_payload.data(), m_bytes)),
                    true,
                    "Send is accepted");
                if (m_mode == SendMode::PIPELINE)
                {
                    NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 4002, 0x2000, 2, Create<Packet>(4)),
                                          true,
                                          "following Write");
                }
                if (m_mode == SendMode::CLOSE)
                {
                    NS_TEST_ASSERT_MSG_EQ(requester->CloseQueuePair(3),
                                          true,
                                          "close requester with accepted work");
                    NS_TEST_ASSERT_MSG_EQ(requester->Send(3, 4999, Create<Packet>(1)),
                                          false,
                                          "closed QP rejects new Send");
                }
                if (m_mode == SendMode::ISOLATION)
                {
                    NS_TEST_ASSERT_MSG_EQ(
                        requester->Send(4, 4003, Create<Packet>(m_payload.data(), m_bytes)),
                        true,
                        "independent QP Send");
                }
            });
        if (m_mode == SendMode::DISPOSE)
        {
            Simulator::Schedule(MicroSeconds(5), [requester, responder]() {
                requester->Dispose();
                responder->Dispose();
            });
        }
        Simulator::Run();
        const bool ownerClosed = m_mode == SendMode::DISPOSE_DECISION ||
                                 m_mode == SendMode::DISPOSE_ALLOCATED ||
                                 m_mode == SendMode::DISPOSE_COMPLETED;
        const uint32_t messages = m_mode == SendMode::ISOLATION ? 2 : 1;
        const uint32_t expectedExecutions = m_mode == SendMode::EXHAUST ||
                                                    m_mode == SendMode::DISPOSE_DECISION ||
                                                    m_mode == SendMode::DISPOSE_ALLOCATED
                                                ? 0
                                                : messages;
        NS_TEST_ASSERT_MSG_EQ(m_executions, expectedExecutions, "complete message executes once");
        const uint32_t expectedAllocations = m_mode == SendMode::EXHAUST ? 0 : messages;
        NS_TEST_ASSERT_MSG_EQ(m_allocations,
                              (m_mode == SendMode::DEFAULT_RESOURCE ? 0 : expectedAllocations),
                              "one resource decision per message including retries");
        NS_TEST_ASSERT_MSG_EQ(m_allocatedTraces,
                              (m_mode == SendMode::DISPOSE_DECISION ? 0 : expectedAllocations),
                              "allocation is observable once");
        const bool receiveSuccess = m_mode != SendMode::EXHAUST && m_mode != SendMode::ERROR &&
                                    m_mode != SendMode::DISPOSE &&
                                    m_mode != SendMode::DISPOSE_DECISION &&
                                    m_mode != SendMode::DISPOSE_ALLOCATED;
        NS_TEST_ASSERT_MSG_EQ(m_receiveCompletions,
                              (receiveSuccess ? messages : 0),
                              "abstract receive completes only after successful execution");
        const uint32_t expectedCompletions = m_mode == SendMode::RAW        ? 0
                                             : m_mode == SendMode::PIPELINE ? 3
                                                                            : messages;
        NS_TEST_ASSERT_MSG_EQ(m_completions.size(),
                              expectedCompletions,
                              "each accepted request completes once");
        const auto expectedStatus =
            m_mode == SendMode::EXHAUST                    ? RoceCompletionStatus::RETRY_EXHAUSTED
            : m_mode == SendMode::ERROR                    ? RoceCompletionStatus::EXECUTION_ERROR
            : (m_mode == SendMode::DISPOSE || ownerClosed) ? RoceCompletionStatus::ABORTED
                                                           : RoceCompletionStatus::SUCCESS;
        for (const auto& completion : m_completions)
        {
            NS_TEST_ASSERT_MSG_EQ(static_cast<int>(completion.status),
                                  static_cast<int>(expectedStatus),
                                  "terminal status");
            if (m_mode != SendMode::PIPELINE)
            {
                NS_TEST_ASSERT_MSG_EQ(static_cast<int>(completion.operation),
                                      static_cast<int>(RoceOperation::SEND),
                                      "terminal operation");
                NS_TEST_ASSERT_MSG_EQ(completion.bytes, m_bytes, "completion byte count");
            }
        }
        if (m_mode == SendMode::PIPELINE)
        {
            const std::vector<RoceOperation> expected{RoceOperation::WRITE,
                                                      RoceOperation::SEND,
                                                      RoceOperation::WRITE};
            NS_TEST_ASSERT_MSG_EQ((m_executionOrder == expected),
                                  true,
                                  "mixed operations execute in QP order");
            NS_TEST_ASSERT_MSG_EQ(m_pipelineBeforeCompletion,
                                  true,
                                  "following Write reaches the wire before first completion");
            for (size_t i = 0; i < m_completions.size(); ++i)
            {
                NS_TEST_ASSERT_MSG_EQ(m_completions[i].workRequestId,
                                      4000 + i,
                                      "cumulative ACK preserves completion order");
                NS_TEST_ASSERT_MSG_EQ(static_cast<int>(m_completions[i].operation),
                                      static_cast<int>(expected[i]),
                                      "mixed completion operation");
            }
        }
        if (m_mode == SendMode::PENDING)
        {
            NS_TEST_ASSERT_MSG_GT(m_opcodes.size(),
                                  3u,
                                  "pending execution actually causes a retransmission");
        }
        if (m_mode == SendMode::FIRST_LOSS || m_mode == SendMode::MIDDLE_LOSS ||
            m_mode == SendMode::LAST_LOSS)
        {
            NS_TEST_ASSERT_MSG_EQ(faultLink->dropped, true, "configured data fault occurred");
            NS_TEST_ASSERT_MSG_GT(m_opcodes.size(), 3u, "data loss actually caused a replay");
        }
        if (m_mode == SendMode::CLOSE_DECISION)
        {
            NS_TEST_ASSERT_MSG_EQ(m_decisionClosed, true, "resource callback closes the QP");
        }
        if (m_mode == SendMode::RAW)
        {
            NS_TEST_ASSERT_MSG_EQ(m_drops,
                                  1u,
                                  "mismatched operation is rejected without corrupting Send");
        }
        if (!ownerClosed)
        {
            NS_TEST_ASSERT_MSG_EQ(requesterQp->IsIdle(),
                                  true,
                                  "requester drains data and replay state");
            NS_TEST_ASSERT_MSG_EQ(responderQp->IsIdle(),
                                  true,
                                  "responder releases receive context");
        }
        Simulator::Destroy();
    }

    uint32_t m_bytes;
    SendMode m_mode;
    Ptr<RoceTransportService> m_responder, m_requester;
    uint32_t m_firstPsn{0}, m_allocatedTraces{0}, m_receiveCompletions{0}, m_drops{0};
    bool m_pipelineBeforeCompletion{false}, m_decisionClosed{false};
    std::vector<RoceCompletion> m_completions;
    std::vector<RoceOperation> m_executionOrder;
    uint32_t m_allocations{0}, m_executions{0};
    Ptr<Packet> m_buffer;
    std::vector<uint8_t> m_payload, m_opcodes;
};

class RoceSendSuite : public TestSuite
{
  public:
    RoceSendSuite()
        : TestSuite("roce-send-receive", Type::UNIT)
    {
        for (const auto bytes : {0u, 3u, 10u})
        {
            AddTestCase(new RoceSendTest(bytes), TestCase::Duration::QUICK);
        }
        for (auto mode : {SendMode::DEFAULT_RESOURCE,
                          SendMode::FIRST_LOSS,
                          SendMode::MIDDLE_LOSS,
                          SendMode::LAST_LOSS,
                          SendMode::ACK_LOSS,
                          SendMode::DUPLICATE,
                          SendMode::PENDING,
                          SendMode::WRAP,
                          SendMode::PIPELINE,
                          SendMode::EXHAUST,
                          SendMode::ERROR,
                          SendMode::CLOSE,
                          SendMode::DISPOSE,
                          SendMode::DISPOSE_DECISION,
                          SendMode::DISPOSE_ALLOCATED,
                          SendMode::DISPOSE_COMPLETED,
                          SendMode::RAW,
                          SendMode::ISOLATION})
        {
            const bool closeInCallback = mode == SendMode::DISPOSE_DECISION ||
                                         mode == SendMode::DISPOSE_ALLOCATED ||
                                         mode == SendMode::DISPOSE_COMPLETED;
            AddTestCase(new RoceSendTest(closeInCallback ? 3 : 10, mode),
                        TestCase::Duration::QUICK);
        }
        AddTestCase(new RoceSendTest(3, SendMode::CLOSE), TestCase::Duration::QUICK);
        AddTestCase(new RoceSendTest(3, SendMode::CLOSE_DECISION), TestCase::Duration::QUICK);
    }
} g_roceSendSuite;
} // namespace
