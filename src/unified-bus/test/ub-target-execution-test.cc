// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/test.h"

#include "ub-node-test-fixture.h"

#include "ns3/boolean.h"
#include "ns3/config.h"
#include "ns3/global-value.h"
#include "ns3/simulator.h"
#include "ns3/ub-congestion-control.h"
#include "ns3/ub-controller.h"
#include "ns3/ub-ctp.h"
#include "ns3/ub-packet-format.h"
#include "ns3/ub-function.h"
#include "ns3/ub-link.h"
#include "ns3/ub-tp-connection-manager.h"
#include "ns3/ub-transaction-rules.h"
#include "ns3/ub-transaction.h"
#include "ns3/ub-transport-channel-manager.h"
#include "ns3/ub-transport.h"

#include <iostream>
#include <map>
#include <set>
#include <vector>

namespace ns3
{
namespace
{
constexpr uint32_t kTargetExecutionSenderTpn = 101;
constexpr uint32_t kTargetExecutionReceiverTpn = 202;
constexpr uint32_t kTargetExecutionPriority = 7;
constexpr uint32_t kTargetExecutionJettyNum = 3;

/** One direct-link RTP pair that can carry a real inbound request to a target executor. */
struct TargetExecutionPair
{
    Ptr<Node> sender;
    Ptr<Node> receiver;
    Ptr<UbPort> senderPort;
    Ptr<UbPort> receiverPort;
    Ptr<UbTransportChannel> senderTp;
    Ptr<UbTransportChannel> receiverTp;
    Ptr<UbFunction> senderFunction;
    Ptr<UbTransaction> senderTransaction;
    Ptr<UbTransaction> receiverTransaction;
    Ptr<UbJetty> senderJetty;
};

TargetExecutionPair
BuildTargetExecutionPair(bool group = false)
{
    Config::Reset();
    GlobalValue::Bind("UB_CC_ENABLED", BooleanValue(false));
    TargetExecutionPair pair;
    pair.sender = CreateObject<Node>(0);
    pair.receiver = CreateObject<Node>(0);
    InitNode(pair.sender, UB_DEVICE, 1);
    InitNode(pair.receiver, UB_DEVICE, 1);
    pair.senderPort = DynamicCast<UbPort>(pair.sender->GetDevice(0));
    pair.receiverPort = DynamicCast<UbPort>(pair.receiver->GetDevice(0));

    Ptr<UbLink> link = CreateObject<UbLink>();
    pair.senderPort->Attach(link);
    pair.receiverPort->Attach(link);
    AddShortestRoute(pair.sender,
                     pair.receiver->GetId(),
                     pair.receiverPort->GetIfIndex(),
                     pair.senderPort->GetIfIndex());
    AddShortestRoute(pair.receiver,
                     pair.sender->GetId(),
                     pair.senderPort->GetIfIndex(),
                     pair.receiverPort->GetIfIndex());

    Ptr<UbController> senderCtrl = pair.sender->GetObject<UbController>();
    Ptr<UbController> receiverCtrl = pair.receiver->GetObject<UbController>();
    // Reuse the direct-pair fixture for a two-member TPG on the same physical link.
    for (uint32_t member = 0; member < (group ? 2u : 1u); ++member)
    {
        Connection connection;
        connection.ownerNodeId = pair.sender->GetId();
        connection.node1 = pair.sender->GetId();
        connection.port1 = pair.senderPort->GetIfIndex();
        connection.tpn1 = kTargetExecutionSenderTpn + member;
        connection.node2 = pair.receiver->GetId();
        connection.port2 = pair.receiverPort->GetIfIndex();
        connection.tpn2 = kTargetExecutionReceiverTpn + member;
        connection.priority = kTargetExecutionPriority;
        connection.metrics = 0;
        senderCtrl->GetTpConnManager()->AddUnilateralConnection(connection, pair.sender->GetId());
        receiverCtrl->GetTpConnManager()->AddUnilateralConnection(connection, pair.receiver->GetId());
        senderCtrl->GetTransportChannelManager()->CreateTp(pair.sender->GetId(),
                                                           pair.receiver->GetId(),
                                                           pair.senderPort->GetIfIndex(),
                                                           pair.receiverPort->GetIfIndex(),
                                                           kTargetExecutionPriority,
                                                           kTargetExecutionSenderTpn + member,
                                                           kTargetExecutionReceiverTpn + member,
                                                           UbCongestionControl::Create(UB_DEVICE));
        receiverCtrl->GetTransportChannelManager()->CreateTp(pair.receiver->GetId(),
                                                             pair.sender->GetId(),
                                                             pair.receiverPort->GetIfIndex(),
                                                             pair.senderPort->GetIfIndex(),
                                                             kTargetExecutionPriority,
                                                             kTargetExecutionReceiverTpn + member,
                                                             kTargetExecutionSenderTpn + member,
                                                             UbCongestionControl::Create(UB_DEVICE));
    }

    pair.senderTp = senderCtrl->GetTransportChannelManager()->GetTp(kTargetExecutionSenderTpn);
    pair.receiverTp =
        receiverCtrl->GetTransportChannelManager()->GetTp(kTargetExecutionReceiverTpn);
    pair.senderTransaction = senderCtrl->GetUbTransaction();
    pair.receiverTransaction = receiverCtrl->GetUbTransaction();

    pair.senderFunction = senderCtrl->GetUbFunction();
    pair.senderFunction->CreateJetty(pair.sender->GetId(),
                                     pair.receiver->GetId(),
                                     kTargetExecutionJettyNum);
    NS_ABORT_MSG_IF(!pair.senderTransaction->JettyBindTp(pair.sender->GetId(),
                                                         pair.receiver->GetId(),
                                                         kTargetExecutionJettyNum,
                                                         group,
                                                         group ? std::vector<uint32_t>{101, 102}
                                                               : std::vector<uint32_t>{101}),
                    "sender Jetty must bind to its TP reference");
    pair.senderJetty = pair.senderFunction->GetJetty(kTargetExecutionJettyNum);
    return pair;
}

/** Facts of the request a registered executor observed on the real inbound path. */
struct ObservedTargetRequest
{
    uint32_t calls{0};
    UbTransactionOpcode opcode{UbTransactionOpcode::MAX_OPCODE};
    UbTransactionType type{UbTransactionType::MEMORY};
    uint32_t logicalBytes{0};
    uint32_t payloadBytes{0};
    bool hasResolved{false};
    bool hasMessageTarget{false};
    bool hasImmediate{false};
    uint64_t immediateData{0};
    bool hasNotify{false};
    bool hasManagement{false};
    bool hasMemoryAccess{false};
    uint32_t managementPduLength{0};
};
} // namespace

/**
 * D7: a real carrier inbound request must reach the registered executor through the common target
 * entry, and its response must travel back to the initiator as a normal transaction completion.
 */
class UbTargetExecutionInboundPathTest : public TestCase
{
  public:
    UbTargetExecutionInboundPathTest()
        : TestCase("all four transaction types reach the executor and complete the initiator")
    {
    }

  private:
    static UbTransactionType RuleTypeOf(UbTransactionOpcode opcode)
    {
        const auto* rule = FindTransactionRule(opcode);
        return rule == nullptr ? UbTransactionType::MEMORY : rule->type;
    }

    void CheckOpcode(UbTransactionOpcode opcode, uint32_t size, bool group = false)
    {
        TargetExecutionPair pair = BuildTargetExecutionPair(group);
        m_observed = ObservedTargetRequest{};
        m_expectedOpcode = opcode;
        NS_TEST_ASSERT_MSG_EQ(
            pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
                [this](Ptr<const UbWqeSegment> request,
                       const UbTransactionRule& rule,
                       UbTargetCompletion done) {
                    ++m_observed.calls;
                    m_observed.opcode = request->GetType();
                    m_observed.type = rule.type;
                    m_observed.logicalBytes = request->GetLogicalBytes();
                    m_observed.payloadBytes = request->GetPayloadBytes();
                    m_observed.hasResolved = request->HasTransactionResolved();
                    const UbTransactionFields& fields = request->GetTransactionFields();
                    m_observed.hasMessageTarget = fields.messageTarget.has_value();
                    m_observed.hasImmediate = fields.immediate.has_value();
                    m_observed.immediateData = fields.immediate ? fields.immediate->data : 0;
                    if (request->GetType() == UbTransactionOpcode::SEND_WITH_IMMEDIATE && fields.immediate)
                    {
                        NS_TEST_EXPECT_MSG_EQ(fields.immediate->tokenValue, 0u, "RTP ignores reserved token");
                        NS_TEST_EXPECT_MSG_EQ(fields.immediate->messageLength, 0u, "RTP ignores reserved length");
                    }
                    m_observed.hasNotify = fields.notify.has_value();
                    m_observed.hasManagement = fields.management.has_value();
                    m_observed.hasMemoryAccess = fields.memoryAccess.has_value();
                    m_observed.managementPduLength =
                        fields.management ? fields.management->pduLength : 0;
                    done(UbWorkExecutionResult{});
                })),
            true,
            "target executor registration");

        m_completions = 0;
        m_responseCount = m_packets = m_packetBytes = 0;
        m_tpns.clear();
        m_tassns.clear();
        pair.senderPort->SetFaultCallBack(
            MakeCallback(&UbTargetExecutionInboundPathTest::OnWire, this));
        pair.senderJetty->SetClientCallback(
            MakeCallback(&UbTargetExecutionInboundPathTest::OnCompletion, this));
        pair.senderTp->TraceConnectWithoutContext(
            "LastPacketReceivesNotify",
            MakeCallback(&UbTargetExecutionInboundPathTest::OnResponsePacket, this));

        Ptr<UbWqe> wqe = pair.senderFunction->CreateWqe(pair.sender->GetId(),
                                                        pair.receiver->GetId(),
                                                        size,
                                                        700 + static_cast<uint32_t>(opcode),
                                                        opcode);
        if (opcode == UbTransactionOpcode::SEND_WITH_IMMEDIATE)
        {
            auto fields = wqe->GetTransactionFields();
            fields.immediate = UbImmediateFields{0x1122334455667788ull, 0xabcdef01, 99};
            wqe->SetTransactionFields(fields);
        }
        NS_TEST_ASSERT_MSG_EQ(
            static_cast<uint32_t>(
                pair.senderFunction->SubmitWqe(wqe, kTargetExecutionJettyNum).status),
            static_cast<uint32_t>(UbWqeSubmissionStatus::ACCEPTED),
            "the request is submitted through the production path");

        Simulator::Stop(MilliSeconds(1));
        Simulator::Run();

        NS_TEST_ASSERT_MSG_EQ(m_observed.calls, 1u, "the executor is invoked exactly once");
        NS_TEST_ASSERT_MSG_EQ(static_cast<uint32_t>(m_observed.opcode),
                              static_cast<uint32_t>(opcode),
                              "the executor sees the request opcode");
        NS_TEST_ASSERT_MSG_EQ(m_observed.hasResolved,
                              true,
                              "the inbound request carries its cached normalized result");
        NS_TEST_ASSERT_MSG_EQ(m_completions, 1u, "the initiator completes exactly once");
        NS_TEST_ASSERT_MSG_EQ(m_responseCount,
                              1u,
                              "the response sink delivers one response packet");
        if (opcode == UbTransactionOpcode::SEND ||
            opcode == UbTransactionOpcode::SEND_WITH_IMMEDIATE)
        {
            if (opcode == UbTransactionOpcode::SEND_WITH_IMMEDIATE)
            {
                NS_TEST_ASSERT_MSG_EQ(m_observed.immediateData, 0x1122334455667788ull,
                                      "Immediate value survives the entire message");
            }
            NS_TEST_ASSERT_MSG_EQ(wqe->GetTaSsnSize(), 1u, "one message reserves one TASSN");
            NS_TEST_ASSERT_MSG_EQ(m_observed.logicalBytes, size, "target sees the whole message");
            NS_TEST_ASSERT_MSG_EQ(m_observed.payloadBytes, size, "no scheduling marker is data");
            const uint32_t expectedPackets = size == 0 ? 1 : (size - 1) / 4096 + 1;
            NS_TEST_ASSERT_MSG_EQ(m_packets, expectedPackets, "real request packet count");
            NS_TEST_ASSERT_MSG_EQ(m_packetBytes, size, "wire payload preserves message length");
            NS_TEST_ASSERT_MSG_EQ(m_tpns.size(), 1u, "all packets stay on one selected TP");
            NS_TEST_ASSERT_MSG_EQ(m_tassns.size(), 1u, "all packets carry one TASSN");
            std::cout << "RTP Send group=" << group << " opcode=" << unsigned(opcode)
                      << " bytes=" << size << " packets=" << m_packets << " tp=" << *m_tpns.begin()
                      << " tassn=" << *m_tassns.begin() << " target=" << m_observed.calls
                      << " responses=" << m_responseCount << " completions=" << m_completions << '\n';
        }

        switch (RuleTypeOf(opcode))
        {
        case UbTransactionType::MEMORY:
            NS_TEST_ASSERT_MSG_EQ(m_observed.hasMemoryAccess,
                                  true,
                                  "memory requests carry their normalized MAETAH fields");
            break;
        case UbTransactionType::MESSAGE:
        {
            NS_TEST_ASSERT_MSG_EQ(m_observed.hasMessageTarget,
                                  true,
                                  "message requests carry their required MTETAH fields");
            const bool expectsImmediate = opcode == UbTransactionOpcode::SEND_WITH_IMMEDIATE ||
                                          opcode == UbTransactionOpcode::WRITE_WITH_IMMEDIATE;
            NS_TEST_ASSERT_MSG_EQ(static_cast<uint32_t>(m_observed.hasImmediate),
                                  static_cast<uint32_t>(expectsImmediate),
                                  "immediate requests carry their required IMMETAH fields");
            break;
        }
        case UbTransactionType::MAINTENANCE:
            NS_TEST_ASSERT_MSG_EQ(m_observed.hasMemoryAccess,
                                  true,
                                  "maintenance requests carry their normalized MAETAH fields");
            break;
        case UbTransactionType::MANAGEMENT:
            NS_TEST_ASSERT_MSG_EQ(m_observed.hasManagement,
                                  true,
                                  "management requests carry their required MGMTETAH fields");
            NS_TEST_ASSERT_MSG_EQ(m_observed.managementPduLength,
                                  size,
                                  "the defaulted management PDU length follows the payload");
            break;
        }
        Simulator::Destroy();
    }

    int OnWire(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        UbPacketFormat::RtpPrefix prefix;
        if (UbPacketFormat::TryParseRtpPrefix(packet, prefix) &&
            prefix.transportHeader.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA))
        {
            UbPacketFormat::RtpDataBase base;
            if (UbPacketFormat::ParseRtpDataBase(packet, base).IsSuccess() && !base.transaction.isResponse)
            {
                const auto& request = base.transaction.request;
                const auto opcode = static_cast<UbTransactionOpcode>(request.GetUbTransactionOpcode());
                if (IsSendTransaction(opcode))
                {
                    const auto plan = UbTaHeaderPlan::ForRequest(*FindTransactionRule(opcode),
                        {request.GetTvEn(), request.GetMtEn(), request.GetUdFlg()});
                    UbPacketFormat::RtpDataExtensions data;
                    NS_TEST_EXPECT_MSG_EQ(UbPacketFormat::ParseRtpDataExtensions(packet, plan, data).IsSuccess(),
                                          true, "decode actual request payload");
                    NS_TEST_EXPECT_MSG_EQ(data.fields.offset.has_value(), true,
                                          "Send carries its required OFSTETAH");
                    if (data.fields.offset)
                    {
                        NS_TEST_EXPECT_MSG_EQ(*data.fields.offset, m_packetBytes,
                                              "byte offset matches accumulated payload");
                    }
                    const bool immediate = m_expectedOpcode == UbTransactionOpcode::SEND_WITH_IMMEDIATE &&
                                           prefix.transportHeader.GetLastPacket();
                    NS_TEST_EXPECT_MSG_EQ(static_cast<unsigned>(opcode),
                        static_cast<unsigned>(immediate ? UbTransactionOpcode::SEND_WITH_IMMEDIATE
                                                        : UbTransactionOpcode::SEND),
                        "only the final packet carries Immediate opcode");
                    NS_TEST_EXPECT_MSG_EQ(data.fields.immediate.has_value(), immediate,
                                          "only the final packet carries IMMETAH");
                    if (data.fields.immediate)
                    {
                        NS_TEST_EXPECT_MSG_EQ(data.fields.immediate->tokenValue, 0u,
                                              "Send Immediate token is reserved");
                        NS_TEST_EXPECT_MSG_EQ(data.fields.immediate->messageLength, 0u,
                                              "Send Immediate length is reserved");
                    }
                    ++m_packets;
                    m_packetBytes += data.payloadBytes;
                    m_tpns.insert(prefix.transportHeader.GetSrcTpn());
                    m_tassns.insert(request.GetIniTaSsn());
                    std::cout << "Send packet psn=" << prefix.transportHeader.GetPsn()
                              << " opcode=" << unsigned(opcode) << " offset="
                              << data.fields.offset.value_or(UINT64_MAX) << " payload=" << data.payloadBytes
                              << " wire=" << packet->GetSize() << " immediate=" << immediate << '\n';
                    if (data.fields.immediate)
                    {
                        std::vector<uint8_t> raw(packet->GetSize());
                        packet->CopyData(raw.data(), raw.size());
                        for (uint32_t i = data.headerBytes - 8; i < data.headerBytes; ++i) raw[i] = 0xff;
                        packet->RemoveAtStart(packet->GetSize());
                        packet->AddAtEnd(Create<Packet>(raw.data(), raw.size()));
                    }
                }
            }
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }

    void OnCompletion(uint32_t, uint32_t)
    {
        ++m_completions;
    }

    void OnResponsePacket(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t)
    {
        ++m_responseCount;
    }

    void DoRun() override
    {
        // Memory, message, maintenance, and management requests all use the same target entry.
        CheckOpcode(UbTransactionOpcode::WRITE, 64);
        CheckOpcode(UbTransactionOpcode::READ, 64);
        CheckOpcode(UbTransactionOpcode::ATOMIC_SWAP, 8);
        CheckOpcode(UbTransactionOpcode::SEND, 64);
        CheckOpcode(UbTransactionOpcode::SEND_WITH_IMMEDIATE, 64);
        for (const auto opcode : {UbTransactionOpcode::SEND,
                                  UbTransactionOpcode::SEND_WITH_IMMEDIATE})
        {
            for (const uint32_t size : {65537u, 0u, 1u, 4095u, 4096u, 4097u, 65536u, 131072u})
            {
                CheckOpcode(opcode, size);
                CheckOpcode(opcode, size, true);
            }
        }
        CheckOpcode(UbTransactionOpcode::WRITE_WITH_IMMEDIATE, 64);
        CheckOpcode(UbTransactionOpcode::PREFETCH_TGT, 64);
        CheckOpcode(UbTransactionOpcode::MANAGEMENT, 64);
    }

    uint32_t m_packets{0}, m_packetBytes{0};
    std::set<uint32_t> m_tpns, m_tassns;
    ObservedTargetRequest m_observed;
    UbTransactionOpcode m_expectedOpcode{UbTransactionOpcode::MAX_OPCODE};
    uint32_t m_completions{0};
    uint32_t m_responseCount{0};
};

/** D7: the single target execution delay controls the executor invocation instant. */
class UbTargetExecutionDelayTimingTest : public TestCase
{
  public:
    UbTargetExecutionDelayTimingTest()
        : TestCase("target execution delay moves the executor call by exactly its value")
    {
    }

  private:
    void CheckDelay(Time delay)
    {
        TargetExecutionPair pair = BuildTargetExecutionPair();
        NS_TEST_ASSERT_MSG_EQ(pair.receiverTransaction->SetTargetExecutionDelay(NanoSeconds(-1)),
                              false,
                              "a strictly negative target execution delay is rejected");
        NS_TEST_ASSERT_MSG_EQ(pair.receiverTransaction->SetTargetExecutionDelay(delay),
                              true,
                              "target execution delay before the first request");
        m_arrival = Seconds(0);
        m_executorCall = Seconds(0);
        m_completed = false;
        m_completedDuringArrival = false;
        pair.receiverTp->TraceConnectWithoutContext(
            "WqeSegmentCompletesNotify",
            MakeCallback(&UbTargetExecutionDelayTimingTest::OnInboundComplete, this));
        NS_TEST_ASSERT_MSG_EQ(
            pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
                [this](Ptr<const UbWqeSegment>, const UbTransactionRule&, UbTargetCompletion done) {
                    m_executorCall = Simulator::Now();
                    done(UbWorkExecutionResult{});
                })),
            true,
            "target executor registration");
        pair.senderJetty->SetClientCallback(
            MakeCallback(&UbTargetExecutionDelayTimingTest::OnCompletion, this));

        Ptr<UbWqe> wqe = pair.senderFunction->CreateWqe(pair.sender->GetId(),
                                                        pair.receiver->GetId(),
                                                        64,
                                                        800,
                                                        UbTransactionOpcode::WRITE);
        NS_TEST_ASSERT_MSG_EQ(
            static_cast<uint32_t>(
                pair.senderFunction->SubmitWqe(wqe, kTargetExecutionJettyNum).status),
            static_cast<uint32_t>(UbWqeSubmissionStatus::ACCEPTED),
            "the request is submitted through the production path");

        Simulator::Stop(MilliSeconds(1));
        Simulator::Run();

        NS_TEST_ASSERT_MSG_EQ(m_completed, true, "the request completes on the initiator");
        NS_TEST_ASSERT_MSG_EQ(m_executorCall - m_arrival,
                              delay,
                              "the executor runs exactly one target execution delay after arrival");
        NS_TEST_ASSERT_MSG_EQ(m_completedDuringArrival,
                              false,
                              "target completion is asynchronous, never inline with the arrival");
        NS_TEST_ASSERT_MSG_EQ(
            pair.receiverTransaction->SetAttributeFailSafe("TargetExecutionDelay",
                                                            TimeValue(NanoSeconds(7))),
            false,
            "target execution delay attribute is rejected after the first request");
        Simulator::Destroy();
    }

    void OnInboundComplete(uint32_t, uint32_t, uint32_t)
    {
        m_arrival = Simulator::Now();
        m_completedDuringArrival = m_completed;
    }

    void OnCompletion(uint32_t, uint32_t)
    {
        m_completed = true;
    }

    void DoRun() override
    {
        CheckDelay(NanoSeconds(0));
        CheckDelay(NanoSeconds(500));
    }

    Time m_arrival{Seconds(0)};
    Time m_executorCall{Seconds(0)};
    bool m_completed{false};
    bool m_completedDuringArrival{false};
};

/**
 * D7: the default executor completes asynchronously, a deferred completion does not publish its
 * response early, and a duplicated completion yields exactly one response and one completion.
 */
class UbTargetExecutorAsyncAndDedupTest : public TestCase
{
  public:
    UbTargetExecutorAsyncAndDedupTest()
        : TestCase("target completion is asynchronous, deferred, and deduplicated")
    {
    }

  private:
    void CheckDefaultExecutorIsAsynchronous()
    {
        TargetExecutionPair pair = BuildTargetExecutionPair();
        m_completed = false;
        m_responseCount = 0;
        m_completedAtDelivery = false;
        pair.receiverTp->TraceConnectWithoutContext(
            "WqeSegmentCompletesNotify",
            MakeCallback(&UbTargetExecutorAsyncAndDedupTest::OnInboundComplete, this));
        pair.senderJetty->SetClientCallback(
            MakeCallback(&UbTargetExecutorAsyncAndDedupTest::OnCompletion, this));
        pair.senderTp->TraceConnectWithoutContext(
            "LastPacketReceivesNotify",
            MakeCallback(&UbTargetExecutorAsyncAndDedupTest::OnResponsePacket, this));

        Ptr<UbWqe> wqe = pair.senderFunction->CreateWqe(pair.sender->GetId(),
                                                        pair.receiver->GetId(),
                                                        64,
                                                        900,
                                                        UbTransactionOpcode::WRITE);
        NS_TEST_ASSERT_MSG_EQ(
            static_cast<uint32_t>(
                pair.senderFunction->SubmitWqe(wqe, kTargetExecutionJettyNum).status),
            static_cast<uint32_t>(UbWqeSubmissionStatus::ACCEPTED),
            "the request is submitted through the production path");

        Simulator::Stop(MilliSeconds(1));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_completed, true, "the default executor completes the WQE");
        NS_TEST_ASSERT_MSG_EQ(m_responseCount, 1u, "the default executor publishes one response");
        NS_TEST_ASSERT_MSG_EQ(m_completedAtDelivery,
                              false,
                              "the default executor completes asynchronously, not inline");
        Simulator::Destroy();
    }

    void CheckDuplicatedCompletion()
    {
        TargetExecutionPair pair = BuildTargetExecutionPair();
        NS_TEST_ASSERT_MSG_EQ(
            pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
                [](Ptr<const UbWqeSegment>, const UbTransactionRule&, UbTargetCompletion done) {
                    done(UbWorkExecutionResult{});
                    done(UbWorkExecutionResult{});
                })),
            true,
            "target executor registration");
        m_completions = 0;
        m_responseCount = 0;
        pair.senderJetty->SetClientCallback(
            MakeCallback(&UbTargetExecutorAsyncAndDedupTest::OnCompletion, this));
        pair.senderTp->TraceConnectWithoutContext(
            "LastPacketReceivesNotify",
            MakeCallback(&UbTargetExecutorAsyncAndDedupTest::OnResponsePacket, this));

        Ptr<UbWqe> wqe = pair.senderFunction->CreateWqe(pair.sender->GetId(),
                                                        pair.receiver->GetId(),
                                                        64,
                                                        901,
                                                        UbTransactionOpcode::WRITE);
        NS_TEST_ASSERT_MSG_EQ(
            static_cast<uint32_t>(
                pair.senderFunction->SubmitWqe(wqe, kTargetExecutionJettyNum).status),
            static_cast<uint32_t>(UbWqeSubmissionStatus::ACCEPTED),
            "the request is submitted through the production path");

        Simulator::Stop(MilliSeconds(1));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_completions, 1u, "a duplicated completion completes the WQE once");
        NS_TEST_ASSERT_MSG_EQ(m_responseCount,
                              1u,
                              "a duplicated completion publishes exactly one response");

        // The executor configuration stays frozen once target execution has started.
        NS_TEST_ASSERT_MSG_EQ(
            pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
                [](Ptr<const UbWqeSegment>, const UbTransactionRule&, UbTargetCompletion done) {
                    done(UbWorkExecutionResult{});
                })),
            false,
            "executor registration is rejected after the first request executed");
        NS_TEST_ASSERT_MSG_EQ(pair.receiverTransaction->SetTargetExecutionDelay(NanoSeconds(7)),
                              false,
                              "target execution delay is rejected after the first request");
        Simulator::Destroy();
    }

    void OnInboundComplete(uint32_t, uint32_t, uint32_t)
    {
        m_completedAtDelivery = m_completed;
    }

    void OnCompletion(uint32_t, uint32_t)
    {
        m_completed = true;
        ++m_completions;
    }

    void OnResponsePacket(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t)
    {
        ++m_responseCount;
    }

    void DoRun() override
    {
        CheckDefaultExecutorIsAsynchronous();
        CheckDuplicatedCompletion();
    }

    bool m_completed{false};
    bool m_completedAtDelivery{false};
    uint32_t m_completions{0};
    uint32_t m_responseCount{0};
};

/** A rejected message must leave room for the next real single-packet request. */
class UbCtpSendMessageBoundaryTest : public TestCase
{
  public:
    UbCtpSendMessageBoundaryTest() : TestCase("CTP Send messages admit one packet without partial state") {}

  private:
    void Check(UbTransactionOpcode opcode, uint32_t bytes)
    {
        auto pair = BuildTargetExecutionPair();
        auto service = pair.sender->GetObject<UbController>()->GetCtpTransportService();
        constexpr uint32_t jettyId = kTargetExecutionJettyNum + 1;
        pair.senderFunction->CreateJetty(pair.sender->GetId(), pair.receiver->GetId(), jettyId);
        auto jetty = pair.senderFunction->GetJetty(jettyId);
        const UbCtpEntityKey key{1, pair.receiver->GetId(), 1, kTargetExecutionPriority};
        NS_TEST_ASSERT_MSG_EQ(service->PrepareJetty(jetty, key), true, "prepare CTP requester");
        // The generic slicing configuration must not lower Send's payload-MTU boundary.
        NS_TEST_ASSERT_MSG_EQ(jetty->SetTaSegmentBytes(64), true, "configure smaller generic slices");
        m_calls = m_completed = m_payload = m_packets = m_wireBytes = m_responses = 0;
        pair.senderPort->SetFaultCallBack(MakeCallback(&UbCtpSendMessageBoundaryTest::OnWire, this));
        pair.receiverPort->SetFaultCallBack(MakeCallback(&UbCtpSendMessageBoundaryTest::OnWire, this));
        pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
            [this](Ptr<const UbWqeSegment> request, const UbTransactionRule&, UbTargetCompletion done) {
                ++m_calls;
                m_payload += request->GetPayloadBytes();
                NS_TEST_EXPECT_MSG_EQ(request->GetTransactionFields().offset.value_or(UINT64_MAX),
                                      0u, "CTP ignores nonzero reserved wire offset");
                if (request->GetType() == UbTransactionOpcode::SEND_WITH_IMMEDIATE)
                {
                    NS_TEST_EXPECT_MSG_EQ(request->GetTransactionFields().immediate->tokenValue,
                                          0u, "received Send Immediate token is ignored");
                    NS_TEST_EXPECT_MSG_EQ(request->GetTransactionFields().immediate->messageLength,
                                          0u, "received Send Immediate length is ignored");
                    NS_TEST_EXPECT_MSG_EQ(request->GetTransactionFields().immediate->data,
                                          0x1122334455667788ull, "Immediate survives even empty Send");
                }
                done(UbWorkExecutionResult{});
            }));
        jetty->SetClientCallback(MakeCallback(&UbCtpSendMessageBoundaryTest::OnComplete, this));
        const auto makeWqe = [&](uint32_t size) {
            auto wqe = pair.senderFunction->CreateWqe(pair.sender->GetId(), pair.receiver->GetId(),
                                                       size, 901, opcode);
            wqe->SetSrcEntityId(1);
            wqe->SetDstEntityId(1);
            wqe->SetSport(0);
            wqe->SetDport(0);
            wqe->SetPriority(kTargetExecutionPriority);
            auto fields = wqe->GetTransactionFields();
            fields.offset = 123; // Reserved for CTP, including a deliberately unaligned input.
            if (opcode == UbTransactionOpcode::SEND_WITH_IMMEDIATE)
            {
                fields.immediate = UbImmediateFields{0x1122334455667788ull, 0xabcdef01, 99};
            }
            wqe->SetTransactionFields(fields);
            return wqe;
        };
        auto wqe = makeWqe(bytes);
        const auto submitted = pair.senderFunction->SubmitCtpWqe(wqe, jettyId, key);
        if (bytes > 4096)
        {
            NS_TEST_ASSERT_MSG_EQ(static_cast<int>(submitted.status),
                                  static_cast<int>(UbWqeSubmissionStatus::INVALID_TRANSACTION_REQUEST),
                                  "oversized Send is rejected at submission");
            NS_TEST_ASSERT_MSG_EQ(wqe->IsLifecycleManaged(), false, "no operation lifecycle");
            NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->GetResidentOperationCount(), 0u,
                                  "no operation reserved");
            NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->GetResidentSegmentCount(), 0u,
                                  "no segment or TP lease reserved");
            NS_TEST_ASSERT_MSG_EQ(jetty->GetActiveWqeCount(), 0u, "no queued WQE");
            NS_TEST_ASSERT_MSG_EQ(jetty->GetTaSsnSndNxt(), 0u, "no inflight reservation");
            NS_TEST_ASSERT_MSG_EQ(jetty->GetTaSsnSndUna(), 0u, "no completion-window change");
            NS_TEST_ASSERT_MSG_EQ(service->GetQueuedPacketCountForTest(key), 0u, "no queued packet");
            wqe = makeWqe(1);
            NS_TEST_ASSERT_MSG_EQ(static_cast<int>(pair.senderFunction->SubmitCtpWqe(wqe, jettyId, key).status),
                                  0, "next legal message is accepted with the same operation ID");
        }
        else
        {
            NS_TEST_ASSERT_MSG_EQ(static_cast<int>(submitted.status), 0, "single-packet Send accepted");
        }
        NS_TEST_ASSERT_MSG_EQ(wqe->GetTaSsnStart(), 0u, "rejection leaves no sequence hole");
        NS_TEST_ASSERT_MSG_EQ(wqe->GetTaSsnSize(), 1u, "one message reserves one TASSN");
        Simulator::Stop(MilliSeconds(1));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_calls, 1u, "one whole target execution");
        NS_TEST_ASSERT_MSG_EQ(m_payload, (bytes > 4096 ? 1u : bytes), "payload excludes padding/marker");
        NS_TEST_ASSERT_MSG_EQ(m_completed, 1u, "one real-response completion");
        NS_TEST_ASSERT_MSG_EQ(m_packets, 1u, "one real request including empty messages");
        NS_TEST_ASSERT_MSG_EQ(m_responses, 1u, "one real transaction response");
        NS_TEST_ASSERT_MSG_EQ(m_wireBytes, m_payload, "serialized payload excludes CTP padding");
        NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->GetActiveOperationCount(), 0u, "operation drains");
        NS_TEST_ASSERT_MSG_EQ(jetty->GetTaSsnSndUna(), 1u, "one contiguous completion");
        std::cout << "CTP Send opcode=" << unsigned(opcode) << " input=" << bytes
                  << " accepted=" << (bytes <= 4096) << " target=" << m_calls
                  << " payload=" << m_payload << " packets=" << m_packets << " responses=" << m_responses
                  << " completions=" << m_completed << '\n';
        Simulator::Destroy();
    }
    int OnWire(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        UbPacketFormat::CtpPrefix prefix;
        if (UbPacketFormat::ParseCtpCarrier(packet, prefix) &&
            prefix.ctpHeader.GetTPOpcode() == static_cast<uint8_t>(CtpOpcode::CTP_DATA))
        {
            UbFullTaHeader base;
            std::string error;
            NS_TEST_EXPECT_MSG_EQ(UbPacketFormat::ParseCtpDataBase(packet, base, error), true, error);
            if (base.isResponse)
            {
                ++m_responses;
            }
            else
            {
                const auto& request = base.request;
                const auto opcode = static_cast<UbTransactionOpcode>(request.GetUbTransactionOpcode());
                const auto plan = UbTaHeaderPlan::ForRequest(*FindTransactionRule(opcode),
                    {request.GetTvEn(), request.GetMtEn(), request.GetUdFlg()});
                UbPacketFormat::CtpDataParsed data;
                NS_TEST_EXPECT_MSG_EQ(UbPacketFormat::ParseCtpDataExtensions(packet, plan, data),
                                      true, "parse complete CTP payload and padding");
                NS_TEST_EXPECT_MSG_EQ(data.fields.offset.value_or(UINT64_MAX), 0u,
                                      "CTP output offset is zero");
                UbPacketFormat::CtpData description;
                description.opcode = opcode;
                description.payloadBytes = data.payloadBytes;
                description.fields = data.fields;
                NS_TEST_EXPECT_MSG_EQ(packet->GetSize(), UbPacketFormat::GetCtpDataSize(description),
                                      "CTP estimate includes only actual headers, payload and padding");
                if (data.fields.immediate)
                {
                    NS_TEST_EXPECT_MSG_EQ(data.fields.immediate->tokenValue, 0u, "reserved wire token zero");
                    NS_TEST_EXPECT_MSG_EQ(data.fields.immediate->messageLength, 0u, "reserved wire length zero");
                }
                // Corrupt only reserved raw fields after observing conformant local output.
                // Preserve packet tags while replacing the bytes delivered to the real receiver.
                std::vector<uint8_t> raw(packet->GetSize());
                packet->CopyData(raw.data(), raw.size());
                const uint32_t offsetAt = data.headerBytes - (data.fields.immediate ? 16 : 0) - 4;
                raw[offsetAt + 1] = raw[offsetAt + 2] = raw[offsetAt + 3] = 0xff;
                if (data.fields.immediate)
                    for (uint32_t i = data.headerBytes - 8; i < data.headerBytes; ++i) raw[i] = 0xff;
                packet->RemoveAtStart(packet->GetSize());
                packet->AddAtEnd(Create<Packet>(raw.data(), raw.size()));
                ++m_packets;
                m_wireBytes += data.payloadBytes;
            }
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }
    void OnComplete(uint32_t, uint32_t) { ++m_completed; }
    void DoRun() override
    {
        for (auto opcode : {UbTransactionOpcode::SEND, UbTransactionOpcode::SEND_WITH_IMMEDIATE})
            for (uint32_t bytes : {0u, 1u, 4095u, 4096u, 4097u, 65536u, 65537u, 131072u, UINT32_MAX})
                Check(opcode, bytes);
    }
    uint32_t m_calls{0}, m_completed{0}, m_payload{0};
    uint32_t m_packets{0}, m_wireBytes{0}, m_responses{0};
};

class UbSendGeometryBoundaryTest : public TestCase
{
  public:
    UbSendGeometryBoundaryTest() : TestCase("Send geometry supports empty and uint32 maximum messages") {}
    void DoRun() override
    {
        auto function = CreateObject<UbFunction>();
        for (auto opcode : {UbTransactionOpcode::SEND, UbTransactionOpcode::SEND_WITH_IMMEDIATE})
        {
            for (uint32_t bytes : {0u, UINT32_MAX - 4095u, UINT32_MAX})
            {
                auto wqe = function->CreateWqe(0, 1, bytes, 902, opcode);
                auto jetty = CreateObject<UbJetty>();
                jetty->Init();
                jetty->SetSrc(0);
                jetty->SetDest(1);
                jetty->SetJettyNum(3);
                jetty->PushWqe(wqe);
                NS_TEST_ASSERT_MSG_EQ(wqe->IsValid(), true, "valid message length");
                NS_TEST_ASSERT_MSG_EQ(wqe->IsSentCompleted(), false, "message still needs admission");
                NS_TEST_ASSERT_MSG_EQ(wqe->GetTaSsnSize(), 1u, "no count overflow or message slicing");
                UbTransactionRequestInput input;
                input.opcode = opcode;
                input.logicalBytes = input.payloadBytes = bytes;
                input.maxPayloadBytes = UINT32_MAX;
                input.origin = UbTransactionRequestOrigin::LOCAL_SUBMISSION;
                const auto validation = ValidateTransactionRequest(input);
                NS_TEST_ASSERT_MSG_EQ(validation.IsValid(), true, "normalize ordinary request fields");
                wqe->SetTransactionFields(validation.fields);
                auto segment = jetty->GenWqeSegment(wqe, bytes);
                segment->SetTaskId(wqe->GetWqeId());
                NS_TEST_ASSERT_MSG_NE(segment, nullptr, "zero and maximum message geometry exists");
                NS_TEST_ASSERT_MSG_EQ(segment->IsValid(), true, "valid segment length");
                const uint32_t packets = bytes == 0 ? 1 : bytes == UINT32_MAX ? 1048576 : 1048575;
                NS_TEST_ASSERT_MSG_EQ(segment->GetPsnSize(), packets, "independent uint32 packet-count boundary");
                NS_TEST_ASSERT_MSG_EQ(segment->GetPayloadBytes(), bytes, "marker is not payload");
                jetty->CommitWqeSegmentAdmission(segment);
                NS_TEST_ASSERT_MSG_EQ(wqe->IsSentCompleted(), true, "admission exhausts one message");
                wqe->Reset();
                NS_TEST_ASSERT_MSG_EQ(wqe->IsSentCompleted(), false, "reset restores unsent empty request");
                const uint32_t tailBytes = bytes == 0 ? 0 : bytes == UINT32_MAX ? 4095 : 4096;
                const uint32_t tailOffset = bytes == 0 ? 0 : bytes == UINT32_MAX ? 4294963200u
                                                                                   : 4294959104u;
                NS_TEST_ASSERT_MSG_EQ(segment->UpdateSentBytes(tailOffset), tailOffset,
                                      "large progress advance does not wrap");
                NS_TEST_ASSERT_MSG_EQ(segment->GetBytesLeft(), (bytes == 0 ? 1 : tailBytes),
                                      "last packet progress retains the exact remainder");
                auto pair = BuildTargetExecutionPair();
                auto packet = pair.senderTp->GenDataPacket(segment, tailBytes, tailBytes,
                                                           bytes == 0 ? 1 : tailBytes);
                UbPacketFormat::RtpPrefix prefix;
                NS_TEST_ASSERT_MSG_EQ(UbPacketFormat::TryParseRtpPrefix(packet, prefix), true,
                                      "real final packet is decodable");
                NS_TEST_ASSERT_MSG_EQ(prefix.transportHeader.GetLastPacket(), true,
                                      "production descriptor marks the final packet");
                UbPacketFormat::RtpDataBase base;
                NS_TEST_ASSERT_MSG_EQ(UbPacketFormat::ParseRtpDataBase(packet, base).IsSuccess(), true,
                                      "read actual request flags");
                const auto& header = base.transaction.request;
                const auto plan = UbTaHeaderPlan::ForRequest(*FindTransactionRule(opcode),
                    {header.GetTvEn(), header.GetMtEn(), header.GetUdFlg()});
                UbPacketFormat::RtpDataExtensions data;
                NS_TEST_ASSERT_MSG_EQ(UbPacketFormat::ParseRtpDataExtensions(packet, plan, data).IsSuccess(),
                                      true, "decode final payload through the production parser");
                NS_TEST_ASSERT_MSG_EQ(data.payloadBytes, tailBytes, "exact final payload length");
                NS_TEST_ASSERT_MSG_EQ(data.fields.offset.has_value(), true, "extreme tail has offset");
                if (data.fields.offset)
                    NS_TEST_ASSERT_MSG_EQ(*data.fields.offset, tailOffset, "real descriptor offset does not wrap");
                NS_TEST_ASSERT_MSG_EQ(uint64_t(tailOffset) + data.payloadBytes, bytes,
                                      "accumulated message bytes do not wrap");
                segment->UpdateSentBytes(bytes == 0 ? 1 : tailBytes);
                NS_TEST_ASSERT_MSG_EQ(segment->GetBytesLeft(), 0u, "tail exhausts progress");
                Simulator::Destroy();
                segment->Reset();
                NS_TEST_ASSERT_MSG_EQ(segment->IsSentCompleted(), false, "reset restores real packet progress");
            }
        }
        auto write = function->CreateWqe(0, 1, UINT32_MAX, 903, UbTransactionOpcode::WRITE);
        NS_TEST_ASSERT_MSG_EQ(write->GetTaSsnSize(), 65536u, "ordinary slice count does not wrap");
        Simulator::Destroy();
    }
};

class UbSendMissingTailTest : public TestCase
{
  public:
    UbSendMissingTailTest() : TestCase("Send awaits its missing final packet until explicit stop") {}
  private:
    int OnWire(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        UbPacketFormat::RtpPrefix prefix;
        if (UbPacketFormat::TryParseRtpPrefix(packet, prefix) &&
            prefix.transportHeader.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA) &&
            prefix.transportHeader.GetLastPacket())
        {
            ++m_dropped;
            // The same fault terminal path used by UbFault::FaultCallback.
            Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
        }
        else
        {
            port->TransmitPacket(packet, Time(0));
        }
        return 0;
    }
    void OnComplete(uint32_t, uint32_t) { ++m_completed; }
    void DoRun() override
    {
        for (auto opcode : {UbTransactionOpcode::SEND, UbTransactionOpcode::SEND_WITH_IMMEDIATE})
        {
            auto pair = BuildTargetExecutionPair();
            m_calls = m_completed = m_dropped = 0;
            pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
                [this](Ptr<const UbWqeSegment>, const UbTransactionRule&, UbTargetCompletion done) {
                    ++m_calls;
                    done(UbWorkExecutionResult{});
                }));
            pair.senderJetty->SetClientCallback(MakeCallback(&UbSendMissingTailTest::OnComplete, this));
            pair.senderPort->SetFaultCallBack(MakeCallback(&UbSendMissingTailTest::OnWire, this));
            auto wqe = pair.senderFunction->CreateWqe(0, 1, 4097, 904, opcode);
            NS_TEST_ASSERT_MSG_EQ(static_cast<int>(pair.senderFunction->SubmitWqe(wqe, kTargetExecutionJettyNum).status),
                                  0, "admit complete message");
            Simulator::Stop(MicroSeconds(10));
            Simulator::Run();
            NS_TEST_ASSERT_MSG_GT(m_dropped, 0u, "final packet was actually withheld");
            NS_TEST_ASSERT_MSG_EQ(m_calls, 0u, "incomplete message cannot execute");
            NS_TEST_ASSERT_MSG_EQ(m_completed, 0u, "incomplete message cannot complete");
            NS_TEST_ASSERT_MSG_EQ(pair.receiverTp->GetInboundTaUnitCountForTest(), 1u,
                                  "still waiting, not a leak or an automatic failure");
            Simulator::Destroy();
            // This fixture retains an external TP pointer after controller teardown.
            // Dispose that retained object through its existing cleanup boundary.
            pair.receiverTp->Dispose();
            NS_TEST_ASSERT_MSG_EQ(pair.receiverTp->GetInboundTaUnitCountForTest(), 0u,
                                  "explicit TP disposal releases incomplete assembly");
        }
    }
    uint32_t m_calls{0}, m_completed{0}, m_dropped{0};
};

class UbSendMalformedMessageTest : public TestCase
{
  public:
    UbSendMalformedMessageTest() : TestCase("malformed Send messages discard through their tail") {}
  private:
    int ObserveResponse(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        UbPacketFormat::RtpPrefix prefix;
        if (UbPacketFormat::TryParseRtpPrefix(packet, prefix) &&
            prefix.transportHeader.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA))
            ++m_responses;
        Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
        return 0;
    }
    void Inject(const TargetExecutionPair& pair, UbPacketFormat::RtpData data)
    {
        auto packet = Create<Packet>(data.payloadBytes);
        UbPacketFormat::EncodeRtpData(packet, data);
        pair.receiverTp->RecvDataPacket(packet);
    }
    void RunCallbacks()
    {
        Simulator::Stop(MicroSeconds(1));
        Simulator::Run();
    }
    void DoRun() override
    {
        for (uint32_t defect = 0; defect < 11; ++defect)
        {
            auto pair = BuildTargetExecutionPair();
            m_calls = m_responses = 0;
            pair.receiverPort->SetFaultCallBack(
                MakeCallback(&UbSendMalformedMessageTest::ObserveResponse, this));
            pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
                [this](Ptr<const UbWqeSegment>, const UbTransactionRule&, UbTargetCompletion done) {
                    ++m_calls;
                    done(UbWorkExecutionResult{});
                }));
            UbTransactionFields fields;
            UbPacketFormat::RtpData data{fields};
            data.opcode = UbTransactionOpcode::SEND;
            data.sourceTpn = 101;
            data.destinationTpn = 202;
            data.link.packetVl = data.link.creditTargetVl = kTargetExecutionPriority;
            data.rcId = kTargetExecutionJettyNum;
            data.source = pair.senderTp->GetSip();
            data.destination = pair.senderTp->GetDip();
            fields.messageTarget = UbMessageTargetFields{};
            fields.offset = defect == 0 ? 1024 : 0;
            data.payloadBytes = 4096;
            Inject(pair, data);
            data.psn = 1;
            fields.offset = defect == 1 ? 8192 : 4096;
            if (defect == 2) data.taSsn = 1;
            if (defect == 3) data.rcId = 4;
            if (defect == 4) data.sourceTpn = 102;
            if (defect == 5)
            {
                data.opcode = UbTransactionOpcode::SEND_WITH_IMMEDIATE;
                fields.immediate = UbImmediateFields{42, 0, 0};
            }
            if (defect == 6) data.payloadBytes = 1024;
            if (defect == 8) data.opcode = UbTransactionOpcode::WRITE;
            if (defect >= 9)
            {
                data.opcode = UbTransactionOpcode::WRITE;
                data.sourceTpn = 102;
                data.lastPacket = defect == 10;
            }
            Inject(pair, data);
            RunCallbacks();
            NS_TEST_ASSERT_MSG_EQ(m_calls, 0u, "nonfinal malformed input never executes");
            NS_TEST_ASSERT_MSG_EQ(pair.receiverTp->GetInboundTaUnitCountForTest(), (defect == 10 ? 0u : 1u),
                                  "one assembly or discard marker waits for its tail");
            data.psn = 2;
            fields.offset = 8192;
            data.payloadBytes = defect == 7 ? 0 : 1;
            data.taSsn = 0;
            data.rcId = kTargetExecutionJettyNum;
            data.sourceTpn = 101;
            data.opcode = UbTransactionOpcode::SEND;
            fields.immediate.reset();
            data.lastPacket = true;
            Inject(pair, data);
            RunCallbacks();
            NS_TEST_ASSERT_MSG_EQ(m_calls, 0u, "bad message tail cannot become a new request");
            NS_TEST_ASSERT_MSG_EQ(m_responses, 0u, "malformed messages generate no TA response");
            NS_TEST_ASSERT_MSG_EQ(pair.receiverTp->GetInboundTaUnitCountForTest(), 0u,
                                  "tail removes the discard marker");
            const uint32_t badCalls = m_calls;
            data.psn = 3;
            data.msn = 1;
            data.taSsn = 1;
            fields.offset = 0;
            data.payloadBytes = 1;
            Inject(pair, data);
            RunCallbacks();
            NS_TEST_ASSERT_MSG_EQ(m_calls, 1u, "the next independent valid message executes");
            NS_TEST_ASSERT_MSG_EQ(m_responses, 1u, "only the valid message receives a TA response");
            std::cout << "Malformed Send defect=" << defect << " bad-executions=" << badCalls << " next-executions="
                      << m_calls << " assemblies=" << pair.receiverTp->GetInboundTaUnitCountForTest() << '\n';
            Simulator::Destroy();
        }
    }
    uint32_t m_calls{0}, m_responses{0};
};

class UbSendRetransmittedWireTest : public TestCase
{
  public:
    UbSendRetransmittedWireTest() : TestCase("GBN and Selective preserve Send packet headers and one target execution") {}
  private:
    int OnWire(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        UbPacketFormat::RtpDataBase base;
        if (UbPacketFormat::ParseRtpDataBase(packet, base).IsSuccess() && !base.transaction.isResponse)
        {
            const auto& prefix = base.prefix;
            const uint32_t prefixBytes = prefix.datalinkPacketHeader.GetSerializedSize() +
                prefix.networkHeader.GetSerializedSize() + prefix.ipv4Header.GetSerializedSize() +
                prefix.udpHeader.GetSerializedSize() + prefix.transportHeader.GetSerializedSize();
            auto ta = packet->CreateFragment(prefixBytes, packet->GetSize() - prefixBytes);
            std::vector<uint8_t> bytes(ta->GetSize());
            ta->CopyData(bytes.data(), bytes.size());
            const uint32_t psn = prefix.transportHeader.GetPsn();
            auto [it, inserted] = m_packets.emplace(psn, bytes);
            if (!inserted)
            {
                ++m_retransmissions;
                NS_TEST_EXPECT_MSG_EQ((it->second == bytes), true,
                                      "TA and payload bytes match the first transmission");
            }
            if (psn == 1 && !m_dropped)
            {
                m_dropped = true;
                Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
                return 0;
            }
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }
    void OnComplete(uint32_t, uint32_t) { ++m_completions; }
    void DoRun() override
    {
        for (auto mode : {UbRetransmissionMode::GBN, UbRetransmissionMode::SELECTIVE})
            for (auto opcode : {UbTransactionOpcode::SEND, UbTransactionOpcode::SEND_WITH_IMMEDIATE})
            {
                auto pair = BuildTargetExecutionPair();
                m_packets.clear();
                m_dropped = false;
                m_retransmissions = m_calls = m_completions = 0;
                for (auto tp : {pair.senderTp, pair.receiverTp})
                {
                    tp->SetRetransEnable(true);
                    tp->SetRetransmissionMode(mode);
                    tp->SetBaseRto(MicroSeconds(5));
                }
                pair.senderPort->SetFaultCallBack(MakeCallback(&UbSendRetransmittedWireTest::OnWire, this));
                pair.senderJetty->SetClientCallback(MakeCallback(&UbSendRetransmittedWireTest::OnComplete, this));
                pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
                    [this, opcode](Ptr<const UbWqeSegment> request, const UbTransactionRule&, UbTargetCompletion done) {
                        ++m_calls;
                        NS_TEST_EXPECT_MSG_EQ(request->GetPayloadBytes(), 8193u, "ordered complete message");
                        NS_TEST_EXPECT_MSG_EQ(static_cast<unsigned>(request->GetType()),
                                              static_cast<unsigned>(opcode), "final opcode merged");
                        if (opcode == UbTransactionOpcode::SEND_WITH_IMMEDIATE)
                            NS_TEST_EXPECT_MSG_EQ(request->GetTransactionFields().immediate->data,
                                                  0x1122334455667788ull, "final Immediate merged");
                        done(UbWorkExecutionResult{});
                    }));
                auto wqe = pair.senderFunction->CreateWqe(pair.sender->GetId(), pair.receiver->GetId(),
                                                           8193, 909, opcode);
                if (opcode == UbTransactionOpcode::SEND_WITH_IMMEDIATE)
                {
                    UbTransactionFields fields;
                    fields.immediate = UbImmediateFields{0x1122334455667788ull, 0, 0};
                    wqe->SetTransactionFields(fields);
                }
                NS_TEST_ASSERT_MSG_EQ(static_cast<unsigned>(pair.senderFunction->SubmitWqe(wqe,
                    kTargetExecutionJettyNum).status), 0u, "submit real message");
                Simulator::Stop(MilliSeconds(1));
                Simulator::Run();
                NS_TEST_ASSERT_MSG_EQ(m_dropped, true, "middle packet was withheld once");
                NS_TEST_ASSERT_MSG_GT(m_retransmissions, 0u, "transport actually recovered the loss");
                NS_TEST_ASSERT_MSG_EQ(m_packets.size(), 3u, "three distinct PSNs");
                NS_TEST_ASSERT_MSG_EQ(m_calls, 1u, "only one complete target execution");
                NS_TEST_ASSERT_MSG_EQ(m_completions, 1u, "only one transaction completion");
                std::cout << "Send recovery mode=" << unsigned(mode) << " opcode=" << unsigned(opcode)
                          << " retransmissions=" << m_retransmissions << " executions=" << m_calls
                          << " completions=" << m_completions << '\n';
                Simulator::Destroy();
            }
    }
    std::map<uint32_t, std::vector<uint8_t>> m_packets;
    bool m_dropped{false};
    uint32_t m_retransmissions{0}, m_calls{0}, m_completions{0};
};

class UbTargetExecutionSeamSuite : public TestSuite
{
  public:
    UbTargetExecutionSeamSuite() : TestSuite("unified-bus-target-execution", Type::UNIT)
    {
        AddTestCase(new UbSendRetransmittedWireTest, TestCase::Duration::QUICK);
        AddTestCase(new UbSendMalformedMessageTest, TestCase::Duration::QUICK);
        AddTestCase(new UbSendGeometryBoundaryTest, TestCase::Duration::QUICK);
        AddTestCase(new UbSendMissingTailTest, TestCase::Duration::QUICK);
        AddTestCase(new UbCtpSendMessageBoundaryTest, TestCase::Duration::QUICK);
        AddTestCase(new UbTargetExecutionInboundPathTest, TestCase::Duration::QUICK);
        AddTestCase(new UbTargetExecutionDelayTimingTest, TestCase::Duration::QUICK);
        AddTestCase(new UbTargetExecutorAsyncAndDedupTest, TestCase::Duration::QUICK);
    }
} g_ubTargetExecutionSeamSuite;
} // namespace ns3
