// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/ethernet-header.h"
#include "ns3/ethernet-trailer.h"
#include "ns3/ipv4-header.h"
#include "ns3/node.h"
#include "ns3/roce-header.h"
#include "ns3/roce-network-helper.h"
#include "ns3/roce-transport.h"
#include "ns3/test.h"
#include "ns3/udp-header.h"
#include "ns3/uinteger.h"

#include <vector>

using namespace ns3;

namespace
{
class RoceMultiPacketWriteTest : public TestCase
{
  public:
    RoceMultiPacketWriteTest()
        : TestCase("Path MTU segments Write into First Middle Last and executes once")
    {
    }

  private:
    void Execute(const RoceExecutionRequest& request, RoceTransportService::ExecutionDone done)
    {
        ++m_executions;
        NS_TEST_ASSERT_MSG_EQ(request.bytes, 10, "executor receives the complete Write length");
        NS_TEST_ASSERT_MSG_EQ(request.data->GetSize(), 10, "executor receives all segments");
        done(RoceExecutionResult{});
    }

    void Completed(const RoceCompletion& completion)
    {
        ++m_completions;
        NS_TEST_ASSERT_MSG_EQ(static_cast<uint8_t>(completion.status),
                              static_cast<uint8_t>(RoceCompletionStatus::SUCCESS),
                              "Write succeeds");
        NS_TEST_ASSERT_MSG_EQ(completion.bytes, 10, "completion reports the whole Write");
    }

    void DataFrame(Ptr<const Packet> frame)
    {
        Ptr<Packet> copy = frame->Copy();
        EthernetHeader ethernet(false);
        copy->RemoveHeader(ethernet);
        EthernetTrailer trailer;
        copy->RemoveTrailer(trailer);
        Ipv4Header ipv4;
        copy->RemoveHeader(ipv4);
        UdpHeader udp;
        copy->RemoveHeader(udp);
        RoceBthHeader bth;
        copy->RemoveHeader(bth);
        m_opcodes.push_back(bth.GetOpcode());
        m_psns.push_back(bth.GetPsn());
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto sourceNode = CreateObject<Node>();
        auto targetNode = CreateObject<Node>();
        auto source =
            helper.AddPort(sourceNode, Mac48Address("00:00:00:00:04:01"), DataRate("8Gbps"));
        auto target =
            helper.AddPort(targetNode, Mac48Address("00:00:00:00:04:02"), DataRate("8Gbps"));
        helper.Connect(source, target, NanoSeconds(7));
        auto requester = helper.InstallEndpoint(sourceNode,
                                                source,
                                                Ipv4Address("10.0.0.1"),
                                                Mac48Address::ConvertFrom(target->GetAddress()));
        auto responder = helper.InstallEndpoint(targetNode,
                                                target,
                                                Ipv4Address("10.0.0.2"),
                                                Mac48Address::ConvertFrom(source->GetAddress()));
        requester->SetAttribute("PathMtu", UintegerValue(4));
        responder->SetAttribute("PathMtu", UintegerValue(4));
        requester->CreateQueuePair(3, Ipv4Address("10.0.0.2"));
        responder->CreateQueuePair(3, Ipv4Address("10.0.0.1"));
        responder->SetExecutor(MakeCallback(&RoceMultiPacketWriteTest::Execute, this));
        requester->SetCompletionCallback(MakeCallback(&RoceMultiPacketWriteTest::Completed, this));
        source->TraceConnectWithoutContext(
            "PhyTxBegin",
            MakeCallback(&RoceMultiPacketWriteTest::DataFrame, this));
        Simulator::ScheduleWithContext(sourceNode->GetId(), Seconds(0), [this, requester]() {
            NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 1001, 0x2000, 0x5678, Create<Packet>(10)),
                                  true,
                                  "multi-packet Write is accepted");
        });
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_opcodes.size(), 3u, "one First, Middle and Last data segment");
        // IBTA RC RDMA Write First/Middle/Last opcodes, kept independent from
        // the production constants so a mistaken mapping cannot self-validate.
        NS_TEST_ASSERT_MSG_EQ(m_opcodes[0], 0x06, "First opcode");
        NS_TEST_ASSERT_MSG_EQ(m_opcodes[1], 0x07, "Middle opcode");
        NS_TEST_ASSERT_MSG_EQ(m_opcodes[2], 0x08, "Last opcode");
        const uint32_t expectedMiddle = (m_psns[0] + 1) & 0xffffff;
        const uint32_t expectedLast = (m_psns[1] + 1) & 0xffffff;
        NS_TEST_ASSERT_MSG_EQ(m_psns[1], expectedMiddle, "middle PSN follows first");
        NS_TEST_ASSERT_MSG_EQ(m_psns[2], expectedLast, "last PSN follows middle");
        NS_TEST_ASSERT_MSG_EQ(m_executions, 1u, "one complete Write execution");
        NS_TEST_ASSERT_MSG_EQ(m_completions, 1u, "one requester completion");
        Simulator::Destroy();
    }

    std::vector<uint8_t> m_opcodes;
    std::vector<uint32_t> m_psns;
    uint32_t m_executions{0};
    uint32_t m_completions{0};
};

enum class RecoveryMode
{
    DATA_DROP,
    ACK_DROP,
    EXHAUST,
    WRAP,
    MULTI
};

class RoceRecoveryScenarioTest : public TestCase
{
  public:
    RoceRecoveryScenarioTest(RecoveryMode mode, const std::string& name)
        : TestCase(name),
          m_mode(mode)
    {
    }

  private:
    void Execute(const RoceExecutionRequest&, RoceTransportService::ExecutionDone done)
    {
        ++m_executions;
        done(RoceExecutionResult{});
    }

    void Complete(const RoceCompletion& completion)
    {
        m_statuses.push_back(completion.status);
    }

    void DataFrame(Ptr<const Packet> frame)
    {
        Ptr<Packet> copy = frame->Copy();
        EthernetHeader ethernet(false);
        copy->RemoveHeader(ethernet);
        EthernetTrailer trailer;
        copy->RemoveTrailer(trailer);
        Ipv4Header ipv4;
        copy->RemoveHeader(ipv4);
        UdpHeader udp;
        copy->RemoveHeader(udp);
        RoceBthHeader bth;
        copy->RemoveHeader(bth);
        if (bth.GetOpcode() != RoceBthHeader::RC_ACK)
        {
            m_psns.push_back(bth.GetPsn());
        }
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto sourceNode = CreateObject<Node>();
        auto targetNode = CreateObject<Node>();
        auto source =
            helper.AddPort(sourceNode, Mac48Address("00:00:00:00:05:01"), DataRate("8Gbps"));
        auto target =
            helper.AddPort(targetNode, Mac48Address("00:00:00:00:05:02"), DataRate("8Gbps"));
        helper.Connect(source, target, NanoSeconds(1));
        auto requester = helper.InstallEndpoint(sourceNode,
                                                source,
                                                Ipv4Address("10.0.1.1"),
                                                Mac48Address::ConvertFrom(target->GetAddress()));
        auto responder = helper.InstallEndpoint(targetNode,
                                                target,
                                                Ipv4Address("10.0.1.2"),
                                                Mac48Address::ConvertFrom(source->GetAddress()));
        requester->SetAttribute(
            "RetryTimeout",
            TimeValue(m_mode == RecoveryMode::WRAP ? MicroSeconds(10) : NanoSeconds(100)));
        requester->SetAttribute("MaxRetries",
                                UintegerValue(m_mode == RecoveryMode::EXHAUST ? 1 : 3));
        if (m_mode == RecoveryMode::WRAP)
        {
            requester->SetAttribute("PathMtu", UintegerValue(4));
            responder->SetAttribute("PathMtu", UintegerValue(4));
            requester->CreateQueuePair(3, Ipv4Address("10.0.1.2"), 0xfffffe, 0);
            responder->CreateQueuePair(3, Ipv4Address("10.0.1.1"), 0, 0xfffffe);
        }
        else
        {
            requester->CreateQueuePair(3, Ipv4Address("10.0.1.2"));
            responder->CreateQueuePair(3, Ipv4Address("10.0.1.1"));
        }
        if (m_mode == RecoveryMode::MULTI)
        {
            requester->SetAttribute("SendWindow", UintegerValue(2));
        }
        if (m_mode == RecoveryMode::DATA_DROP)
        {
            requester->SetDropNextDataPackets(1);
        }
        else if (m_mode == RecoveryMode::ACK_DROP)
        {
            responder->SetDropNextAckPackets(1);
        }
        else if (m_mode == RecoveryMode::EXHAUST)
        {
            requester->SetDropNextDataPackets(10);
        }
        responder->SetExecutor(MakeCallback(&RoceRecoveryScenarioTest::Execute, this));
        requester->SetCompletionCallback(MakeCallback(&RoceRecoveryScenarioTest::Complete, this));
        source->TraceConnectWithoutContext(
            "PhyTxBegin",
            MakeCallback(&RoceRecoveryScenarioTest::DataFrame, this));
        Simulator::ScheduleWithContext(sourceNode->GetId(), Seconds(0), [this, requester]() {
            const uint32_t bytes = m_mode == RecoveryMode::WRAP ? 10 : 4;
            NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 3001, 0x3000, 0x99, Create<Packet>(bytes)),
                                  true,
                                  "recovery Write is accepted");
            if (m_mode == RecoveryMode::MULTI)
            {
                NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 3002, 0x4000, 0x9a, Create<Packet>(4)),
                                      true,
                                      "second window Write is accepted");
            }
        });
        Simulator::Run();
        if (m_mode == RecoveryMode::EXHAUST)
        {
            NS_TEST_ASSERT_MSG_EQ(m_executions, 0u, "dropped request never executes");
            NS_TEST_ASSERT_MSG_EQ(m_statuses.size(), 1u, "retry exhaustion completes once");
            NS_TEST_ASSERT_MSG_EQ(static_cast<uint8_t>(m_statuses[0]),
                                  static_cast<uint8_t>(RoceCompletionStatus::RETRY_EXHAUSTED),
                                  "retry exhaustion status");
        }
        else if (m_mode == RecoveryMode::MULTI)
        {
            NS_TEST_ASSERT_MSG_EQ(m_executions, 2u, "two queued Writes execute once each");
            NS_TEST_ASSERT_MSG_EQ(m_statuses.size(), 2u, "two Writes complete once each");
        }
        else
        {
            NS_TEST_ASSERT_MSG_EQ(m_executions, 1u, "recovery executes once");
            NS_TEST_ASSERT_MSG_EQ(m_statuses.size(), 1u, "recovery completes once");
            NS_TEST_ASSERT_MSG_EQ(static_cast<uint8_t>(m_statuses[0]),
                                  static_cast<uint8_t>(RoceCompletionStatus::SUCCESS),
                                  "recovery succeeds");
        }
        if (m_mode == RecoveryMode::WRAP)
        {
            NS_TEST_ASSERT_MSG_EQ(m_psns.size(), 3u, "wrapped segmented Write has three PSNs");
            NS_TEST_ASSERT_MSG_EQ(m_psns[0], 0xfffffe, "first wrapped PSN");
            NS_TEST_ASSERT_MSG_EQ(m_psns[1], 0xffffff, "second wrapped PSN");
            NS_TEST_ASSERT_MSG_EQ(m_psns[2], 0u, "third wrapped PSN");
        }
        Simulator::Destroy();
    }

    RecoveryMode m_mode;
    uint32_t m_executions{0};
    std::vector<RoceCompletionStatus> m_statuses;
    std::vector<uint32_t> m_psns;
};

class RoceAtomicWriteAdmissionTest : public TestCase
{
  public:
    RoceAtomicWriteAdmissionTest()
        : TestCase("multi-packet Write resumes after egress backpressure")
    {
    }

  private:
    void Execute(const RoceExecutionRequest&, RoceTransportService::ExecutionDone done)
    {
        ++m_executions;
        done(RoceExecutionResult{});
    }

    void Complete(const RoceCompletion& completion)
    {
        ++m_completions;
        m_status = completion.status;
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto sourceNode = CreateObject<Node>();
        auto targetNode = CreateObject<Node>();
        auto source =
            helper.AddPort(sourceNode, Mac48Address("00:00:00:00:06:01"), DataRate("8Gbps"));
        auto target =
            helper.AddPort(targetNode, Mac48Address("00:00:00:00:06:02"), DataRate("8Gbps"));
        helper.Connect(source, target, NanoSeconds(1));
        auto requester = helper.InstallEndpoint(sourceNode,
                                                source,
                                                Ipv4Address("10.0.2.1"),
                                                Mac48Address::ConvertFrom(target->GetAddress()));
        auto responder = helper.InstallEndpoint(targetNode,
                                                target,
                                                Ipv4Address("10.0.2.2"),
                                                Mac48Address::ConvertFrom(source->GetAddress()));
        requester->SetAttribute("PathMtu", UintegerValue(4));
        responder->SetAttribute("PathMtu", UintegerValue(4));
        requester->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(2)));
        requester->SetAttribute("MaxRetries", UintegerValue(1));
        requester->CreateQueuePair(3, Ipv4Address("10.0.2.2"));
        responder->CreateQueuePair(3, Ipv4Address("10.0.2.1"));
        responder->SetExecutor(MakeCallback(&RoceAtomicWriteAdmissionTest::Execute, this));
        requester->SetCompletionCallback(
            MakeCallback(&RoceAtomicWriteAdmissionTest::Complete, this));
        source->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(100));

        Simulator::ScheduleWithContext(sourceNode->GetId(), Seconds(0), [this, requester]() {
            NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 6001, 0x5000, 0x55, Create<Packet>(10)),
                                  true,
                                  "request remains accepted while the egress is busy");
        });
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_executions, 1u, "only the admitted Write executes");
        NS_TEST_ASSERT_MSG_EQ(m_completions, 1u, "only the admitted Write completes");
        NS_TEST_ASSERT_MSG_EQ(static_cast<uint8_t>(m_status),
                              static_cast<uint8_t>(RoceCompletionStatus::SUCCESS),
                              "admitted Write succeeds");
        Simulator::Destroy();
    }

    uint32_t m_executions{0};
    uint32_t m_completions{0};
    RoceCompletionStatus m_status{RoceCompletionStatus::ABORTED};
};

class RoceReplayBackpressureTest : public TestCase
{
  public:
    RoceReplayBackpressureTest()
        : TestCase("replay backpressure does not consume retry budget before all segments send")
    {
    }

  private:
    void Execute(const RoceExecutionRequest&, RoceTransportService::ExecutionDone done)
    {
        ++m_executions;
        done(RoceExecutionResult{});
    }

    void Complete(const RoceCompletion& completion)
    {
        ++m_completions;
        m_status = completion.status;
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto sourceNode = CreateObject<Node>();
        auto targetNode = CreateObject<Node>();
        auto source =
            helper.AddPort(sourceNode, Mac48Address("00:00:00:00:07:01"), DataRate("1Gbps"));
        auto target =
            helper.AddPort(targetNode, Mac48Address("00:00:00:00:07:02"), DataRate("1Gbps"));
        helper.Connect(source, target, NanoSeconds(1));
        auto requester = helper.InstallEndpoint(sourceNode,
                                                source,
                                                Ipv4Address("10.0.3.1"),
                                                Mac48Address::ConvertFrom(target->GetAddress()));
        auto responder = helper.InstallEndpoint(targetNode,
                                                target,
                                                Ipv4Address("10.0.3.2"),
                                                Mac48Address::ConvertFrom(source->GetAddress()));
        requester->SetAttribute("PathMtu", UintegerValue(4));
        responder->SetAttribute("PathMtu", UintegerValue(4));
        requester->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(10)));
        requester->SetAttribute("MaxRetries", UintegerValue(1));
        requester->CreateQueuePair(3, Ipv4Address("10.0.3.2"));
        responder->CreateQueuePair(3, Ipv4Address("10.0.3.1"));
        requester->SetDropNextDataPackets(1);
        responder->SetExecutor(MakeCallback(&RoceReplayBackpressureTest::Execute, this));
        requester->SetCompletionCallback(MakeCallback(&RoceReplayBackpressureTest::Complete, this));
        source->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(300));

        Simulator::ScheduleWithContext(sourceNode->GetId(), Seconds(0), [this, requester]() {
            NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 7001, 0x6000, 0x66, Create<Packet>(10)),
                                  true,
                                  "segmented Write is accepted");
        });
        Simulator::ScheduleWithContext(
            sourceNode->GetId(),
            NanoSeconds(9),
            [this, source, target]() {
                // Leave enough room for one replay segment, but not the whole replay.
                NS_TEST_ASSERT_MSG_EQ(
                    source->Send(Create<Packet>(46), target->GetAddress(), 0x0800),
                    true,
                    "first filler frame is accepted");
                NS_TEST_ASSERT_MSG_EQ(
                    source->Send(Create<Packet>(46), target->GetAddress(), 0x0800),
                    true,
                    "second filler frame is queued");
            });

        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_executions, 1u, "backpressured replay executes once");
        NS_TEST_ASSERT_MSG_EQ(m_completions, 1u, "backpressured replay completes once");
        NS_TEST_ASSERT_MSG_EQ(static_cast<uint8_t>(m_status),
                              static_cast<uint8_t>(RoceCompletionStatus::SUCCESS),
                              "backpressured replay eventually succeeds");
        Simulator::Destroy();
    }

    uint32_t m_executions{0};
    uint32_t m_completions{0};
    RoceCompletionStatus m_status{RoceCompletionStatus::ABORTED};
};

class RoceReplayBudgetBackpressureTest : public TestCase
{
  public:
    RoceReplayBudgetBackpressureTest()
        : TestCase("partial replay does not create an extra retry attempt")
    {
    }

  private:
    void Execute(const RoceExecutionRequest&, RoceTransportService::ExecutionDone done)
    {
        ++m_executions;
        done(RoceExecutionResult{});
    }

    void Complete(const RoceCompletion& completion)
    {
        ++m_completions;
        m_status = completion.status;
    }

    void DataFrame(Ptr<const Packet> frame)
    {
        Ptr<Packet> copy = frame->Copy();
        EthernetHeader ethernet(false);
        copy->RemoveHeader(ethernet);
        EthernetTrailer trailer;
        copy->RemoveTrailer(trailer);
        Ipv4Header ipv4;
        copy->RemoveHeader(ipv4);
        UdpHeader udp;
        copy->RemoveHeader(udp);
        if (udp.GetDestinationPort() != 4791)
        {
            return;
        }
        RoceBthHeader bth;
        copy->RemoveHeader(bth);
        if (bth.GetOpcode() != RoceBthHeader::RC_ACK)
        {
            ++m_dataFrames;
        }
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto sourceNode = CreateObject<Node>();
        auto targetNode = CreateObject<Node>();
        auto source =
            helper.AddPort(sourceNode, Mac48Address("00:00:00:00:08:01"), DataRate("1Gbps"));
        auto target =
            helper.AddPort(targetNode, Mac48Address("00:00:00:00:08:02"), DataRate("1Gbps"));
        helper.Connect(source, target, NanoSeconds(1));
        auto requester = helper.InstallEndpoint(sourceNode,
                                                source,
                                                Ipv4Address("10.0.4.1"),
                                                Mac48Address::ConvertFrom(target->GetAddress()));
        auto responder = helper.InstallEndpoint(targetNode,
                                                target,
                                                Ipv4Address("10.0.4.2"),
                                                Mac48Address::ConvertFrom(source->GetAddress()));
        requester->SetAttribute("PathMtu", UintegerValue(4));
        responder->SetAttribute("PathMtu", UintegerValue(4));
        requester->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(2)));
        requester->SetAttribute("MaxRetries", UintegerValue(1));
        requester->CreateQueuePair(3, Ipv4Address("10.0.4.2"));
        responder->CreateQueuePair(3, Ipv4Address("10.0.4.1"));
        responder->SetDropNextAckPackets(10);
        responder->SetExecutor(MakeCallback(&RoceReplayBudgetBackpressureTest::Execute, this));
        requester->SetCompletionCallback(
            MakeCallback(&RoceReplayBudgetBackpressureTest::Complete, this));
        source->TraceConnectWithoutContext(
            "PhyTxBegin",
            MakeCallback(&RoceReplayBudgetBackpressureTest::DataFrame, this));
        source->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(300));

        Simulator::ScheduleWithContext(sourceNode->GetId(), Seconds(0), [this, requester]() {
            NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 8001, 0x7000, 0x77, Create<Packet>(10)),
                                  true,
                                  "segmented Write is accepted");
        });
        Simulator::ScheduleWithContext(
            sourceNode->GetId(),
            NanoSeconds(9),
            [this, source, target]() {
                NS_TEST_ASSERT_MSG_EQ(
                    source->Send(Create<Packet>(46), target->GetAddress(), 0x0800),
                    true,
                    "first filler frame is accepted");
                NS_TEST_ASSERT_MSG_EQ(
                    source->Send(Create<Packet>(46), target->GetAddress(), 0x0800),
                    true,
                    "second filler frame is queued");
            });

        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_executions, 1u, "the Write executes once before ACK loss");
        NS_TEST_ASSERT_MSG_EQ(m_completions, 1u, "retry exhaustion completes once");
        NS_TEST_ASSERT_MSG_EQ(static_cast<uint8_t>(m_status),
                              static_cast<uint8_t>(RoceCompletionStatus::RETRY_EXHAUSTED),
                              "retry exhaustion status");
        NS_TEST_ASSERT_MSG_EQ(m_dataFrames,
                              6u,
                              "initial transmission plus one complete replay only");
        Simulator::Destroy();
    }

    uint32_t m_executions{0};
    uint32_t m_completions{0};
    uint32_t m_dataFrames{0};
    RoceCompletionStatus m_status{RoceCompletionStatus::ABORTED};
};

enum class RoceRecoveryCombination
{
    ORDERED_PIPELINE,
    ERROR_CLEANUP,
    CUMULATIVE_ACK
};

class RoceRecoveryCombinationTest : public TestCase
{
  public:
    RoceRecoveryCombinationTest(RoceRecoveryCombination mode, const std::string& name)
        : TestCase(name),
          m_mode(mode)
    {
    }

  private:
    void Execute(const RoceExecutionRequest&, RoceTransportService::ExecutionDone done)
    {
        ++m_executions;
        done(RoceExecutionResult{m_mode != RoceRecoveryCombination::ERROR_CLEANUP});
    }

    void Complete(const RoceCompletion& completion)
    {
        m_completions.push_back(completion);
        if (completion.workRequestId == 9001)
        {
            m_firstOrderedCompletion = true;
        }
    }

    void DataFrame(Ptr<const Packet> frame)
    {
        Ptr<Packet> copy = frame->Copy();
        EthernetHeader ethernet(false);
        copy->RemoveHeader(ethernet);
        EthernetTrailer trailer;
        copy->RemoveTrailer(trailer);
        Ipv4Header ipv4;
        copy->RemoveHeader(ipv4);
        UdpHeader udp;
        copy->RemoveHeader(udp);
        RoceBthHeader bth;
        copy->RemoveHeader(bth);
        if (bth.GetOpcode() != RoceBthHeader::RC_ACK)
        {
            m_dataPsns.push_back(bth.GetPsn());
            if (bth.GetPsn() == 25)
            {
                m_secondWriteBeforeFirstCompletion = !m_firstOrderedCompletion;
            }
        }
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto sourceNode = CreateObject<Node>();
        auto targetNode = CreateObject<Node>();
        auto source =
            helper.AddPort(sourceNode, Mac48Address("00:00:00:00:09:01"), DataRate("8Gbps"));
        auto target =
            helper.AddPort(targetNode, Mac48Address("00:00:00:00:09:02"), DataRate("8Gbps"));
        helper.Connect(source, target, NanoSeconds(1));
        auto requester = helper.InstallEndpoint(sourceNode,
                                                source,
                                                Ipv4Address("10.0.5.1"),
                                                Mac48Address::ConvertFrom(target->GetAddress()));
        auto responder = helper.InstallEndpoint(targetNode,
                                                target,
                                                Ipv4Address("10.0.5.2"),
                                                Mac48Address::ConvertFrom(source->GetAddress()));
        auto requesterQp = requester->CreateQueuePair(3, Ipv4Address("10.0.5.2"));
        auto responderQp = responder->CreateQueuePair(3, Ipv4Address("10.0.5.1"));
        requester->SetCompletionCallback(
            MakeCallback(&RoceRecoveryCombinationTest::Complete, this));
        responder->SetExecutor(MakeCallback(&RoceRecoveryCombinationTest::Execute, this));

        if (m_mode == RoceRecoveryCombination::ORDERED_PIPELINE)
        {
            requester->SetAttribute("PathMtu", UintegerValue(4));
            responder->SetAttribute("PathMtu", UintegerValue(4));
            requester->SetAttribute("RetryTimeout", TimeValue(MilliSeconds(10)));
            requester->SetAttribute("MaxRetries", UintegerValue(1));
            responder->SetAttribute("ExecutionDelay", TimeValue(MilliSeconds(1)));
            source->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(100));
            source->TraceConnectWithoutContext(
                "PhyTxBegin",
                MakeCallback(&RoceRecoveryCombinationTest::DataFrame, this));
            Simulator::ScheduleWithContext(sourceNode->GetId(), Seconds(0), [this, requester]() {
                NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 9001, 0x8000, 0x80, Create<Packet>(100)),
                                      true,
                                      "first backpressured Write is accepted");
            });
            Simulator::ScheduleWithContext(
                sourceNode->GetId(),
                MicroSeconds(1),
                [this, requester]() {
                    NS_TEST_ASSERT_MSG_EQ(
                        requester->Write(3, 9002, 0x9000, 0x81, Create<Packet>(4)),
                        true,
                        "second Write is accepted behind the first");
                });
            Simulator::Run();
            const bool enoughPsns = m_dataPsns.size() >= 26;
            NS_TEST_ASSERT_MSG_EQ(enoughPsns, true, "both requests reach the wire");
            for (uint32_t psn = 0; psn < 26; ++psn)
            {
                NS_TEST_ASSERT_MSG_EQ(m_dataPsns[psn], psn, "same-QP data PSNs remain ordered");
            }
            NS_TEST_ASSERT_MSG_EQ(m_secondWriteBeforeFirstCompletion,
                                  true,
                                  "windowed Write is sent before the first completion");
            NS_TEST_ASSERT_MSG_EQ(m_completions.size(), 2u, "both ordered Writes complete once");
            for (const auto& completion : m_completions)
            {
                NS_TEST_ASSERT_MSG_EQ(static_cast<uint8_t>(completion.status),
                                      static_cast<uint8_t>(RoceCompletionStatus::SUCCESS),
                                      "ordered Write succeeds");
            }
        }
        else if (m_mode == RoceRecoveryCombination::ERROR_CLEANUP)
        {
            requester->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(10)));
            requester->SetAttribute("MaxRetries", UintegerValue(1));
            responder->SetDropNextAckPackets(1);
            Simulator::ScheduleWithContext(sourceNode->GetId(), Seconds(0), [this, requester]() {
                NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 9101, 0xa000, 0x90, Create<Packet>(4)),
                                      true,
                                      "first error-path Write is accepted");
                NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 9102, 0xb000, 0x91, Create<Packet>(4)),
                                      true,
                                      "second error-path Write is accepted");
            });
            Simulator::ScheduleWithContext(
                sourceNode->GetId(),
                MicroSeconds(30),
                [this, requester]() {
                    m_postErrorAdmission =
                        requester->Write(3, 9103, 0xc000, 0x92, Create<Packet>(4));
                });
            Simulator::Run();
            NS_TEST_ASSERT_MSG_EQ(m_executions, 1u, "executor runs only the failed operation");
            NS_TEST_ASSERT_MSG_EQ(m_completions.size(), 2u, "all local requests fail once");
            for (const auto& completion : m_completions)
            {
                NS_TEST_ASSERT_MSG_EQ(static_cast<uint8_t>(completion.status),
                                      static_cast<uint8_t>(RoceCompletionStatus::RETRY_EXHAUSTED),
                                      "lost error NAK ends in retry exhaustion (C9-115)");
            }
            NS_TEST_ASSERT_MSG_EQ(m_postErrorAdmission, false, "error QP rejects new Writes");
            NS_TEST_ASSERT_MSG_EQ(requesterQp->IsError(), true, "requester enters error state");
            NS_TEST_ASSERT_MSG_EQ(responderQp->IsError(), true, "responder enters error state");
            NS_TEST_ASSERT_MSG_EQ(requesterQp->IsIdle(), true, "requester error cleanup is idle");
            NS_TEST_ASSERT_MSG_EQ(responderQp->IsIdle(), true, "responder error cleanup is idle");
            NS_TEST_ASSERT_MSG_EQ(requester->CloseQueuePair(3), true, "requester QP closes");
            NS_TEST_ASSERT_MSG_EQ(responder->CloseQueuePair(3), true, "responder QP closes");
        }
        else
        {
            requester->SetAttribute("PathMtu", UintegerValue(1));
            responder->SetAttribute("PathMtu", UintegerValue(1));
            requester->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(2)));
            requester->SetAttribute("MaxRetries", UintegerValue(0));
            source->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(100));
            Simulator::ScheduleWithContext(sourceNode->GetId(), Seconds(0), [this, requester]() {
                NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 9201, 0xd000, 0xa0, Create<Packet>(1)),
                                      true,
                                      "first cumulative-ACK Write is accepted");
                NS_TEST_ASSERT_MSG_EQ(
                    requester->Write(3, 9202, 0xe000, 0xa1, Create<Packet>(0x7fffff)),
                    true,
                    "large following Write is accepted");
            });
            Simulator::Stop(MicroSeconds(3));
            Simulator::Run();
            const bool firstCompleted = !m_completions.empty();
            NS_TEST_ASSERT_MSG_EQ(firstCompleted, true, "first ACK completes");
            NS_TEST_ASSERT_MSG_EQ(m_completions[0].workRequestId,
                                  9201u,
                                  "first request completes first");
            NS_TEST_ASSERT_MSG_EQ(static_cast<uint8_t>(m_completions[0].status),
                                  static_cast<uint8_t>(RoceCompletionStatus::SUCCESS),
                                  "first request succeeds");
            for (const auto& completion : m_completions)
            {
                NS_TEST_ASSERT_MSG_NE(completion.workRequestId,
                                      9202u,
                                      "partial following request is not ACK-completed early");
            }
        }
        Simulator::Destroy();
    }

    RoceRecoveryCombination m_mode;
    std::vector<RoceCompletion> m_completions;
    std::vector<uint32_t> m_dataPsns;
    uint32_t m_executions{0};
    bool m_postErrorAdmission{true};
    bool m_firstOrderedCompletion{false};
    bool m_secondWriteBeforeFirstCompletion{false};
};

class RoceWriteRecoveryTestSuite : public TestSuite
{
  public:
    RoceWriteRecoveryTestSuite()
        : TestSuite("roce-write-recovery", Type::UNIT)
    {
        AddTestCase(new RoceMultiPacketWriteTest, TestCase::Duration::QUICK);
        AddTestCase(
            new RoceRecoveryScenarioTest(RecoveryMode::DATA_DROP,
                                         "data loss is recovered without duplicate execution"),
            TestCase::Duration::QUICK);
        AddTestCase(
            new RoceRecoveryScenarioTest(RecoveryMode::ACK_DROP,
                                         "ACK loss is recovered by replaying the final segment"),
            TestCase::Duration::QUICK);
        AddTestCase(new RoceRecoveryScenarioTest(RecoveryMode::EXHAUST,
                                                 "retry exhaustion reports one failed completion"),
                    TestCase::Duration::QUICK);
        AddTestCase(new RoceRecoveryScenarioTest(RecoveryMode::WRAP,
                                                 "segmented Write accepts PSN wraparound"),
                    TestCase::Duration::QUICK);
        AddTestCase(new RoceRecoveryScenarioTest(RecoveryMode::MULTI,
                                                 "same QP sends two Writes within its window"),
                    TestCase::Duration::QUICK);
        AddTestCase(new RoceAtomicWriteAdmissionTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceReplayBackpressureTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceReplayBudgetBackpressureTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceRecoveryCombinationTest(
                        RoceRecoveryCombination::ORDERED_PIPELINE,
                        "same-QP Write pipeline preserves PSN order under egress backpressure"),
                    TestCase::Duration::QUICK);
        AddTestCase(new RoceRecoveryCombinationTest(
                        RoceRecoveryCombination::ERROR_CLEANUP,
                        "execution error cleans both sides of a bidirectional QP"),
                    TestCase::Duration::QUICK);
        AddTestCase(new RoceRecoveryCombinationTest(
                        RoceRecoveryCombination::CUMULATIVE_ACK,
                        "cumulative ACK does not complete a partially submitted following Write"),
                    TestCase::Duration::QUICK);
    }
} g_roceWriteRecoveryTestSuite;
} // namespace
