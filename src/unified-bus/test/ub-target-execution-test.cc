// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/test.h"

#include "ub-node-test-fixture.h"

#include "ns3/boolean.h"
#include "ns3/config.h"
#include "ns3/global-value.h"
#include "ns3/simulator.h"
#include "ns3/string.h"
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
BuildTargetExecutionPair(bool group = false, const std::string& scheduler = "RR")
{
    Config::Reset();
    Config::SetDefault("ns3::UbSwitch::VlScheduler", StringValue(scheduler == "RR" ? "SP" : scheduler));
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
                              (opcode == UbTransactionOpcode::PREFETCH_TGT ? 0u : 1u),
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

/** Exercise the real queue handoff, packet codec, target and ACK ownership boundaries. */
class UbPrefetchLocalCompletionTest : public TestCase
{
  public:
    UbPrefetchLocalCompletionTest()
        : TestCase("Prefetch local handoff is independent of target and reliable transport drain") {}

  private:
    Ptr<UbWqe> MakeWqe(uint32_t bytes, uint32_t id = 920,
                       UbTransactionOpcode opcode = UbTransactionOpcode::PREFETCH_TGT)
    {
        auto wqe = m_pair.senderFunction->CreateWqe(m_pair.sender->GetId(),
            m_pair.receiver->GetId(), bytes, id, opcode);
        if (bytes == 4097 && opcode == UbTransactionOpcode::PREFETCH_TGT)
        {
            UbTransactionFields fields;
            fields.memoryAccess = UbMemoryAccessFields{0x12345000, 0x1234, bytes};
            wqe->SetTransactionFields(fields);
        }
        else
        {
            wqe->SetRemoteAddress(0x12345000);
            wqe->SetRemoteTokenId(0x1234);
        }
        wqe->SetPriority(7);
        if (m_ctp)
        {
            wqe->SetSrcEntityId(1);
            wqe->SetDstEntityId(1);
            wqe->SetSport(0);
            wqe->SetDport(0);
        }
        return wqe;
    }

    UbWqeSubmissionResult Submit(Ptr<UbWqe> wqe)
    {
        return m_ctp ? m_pair.senderFunction->SubmitCtpWqe(wqe, m_jetty->GetJettyNum(), m_key)
                     : m_pair.senderFunction->SubmitWqe(wqe, m_jetty->GetJettyNum());
    }

    void OnHandoff(Ptr<const Packet> packet, uint32_t)
    {
        UbFlowTag flow;
        if (!packet->PeekPacketTag(flow)) return;
        ++m_handoffs;
        if (m_handoffTime.IsZero()) m_handoffTime = Simulator::Now();
        if (m_handoffs == 1)
            NS_TEST_EXPECT_MSG_EQ(m_completed, 0u, "enqueue does not synchronously invoke the client");
        if (m_cancelAtHandoff)
        {
            Simulator::ScheduleNow([this]() {
                m_pair.senderFunction->DestroyJetty(m_jetty->GetJettyNum(),
                                                     UbDestroyReason::SIMULATION_STOP);
            });
        }
    }

    void OnComplete(uint32_t, uint32_t)
    {
        ++m_completed;
        m_completeTime = Simulator::Now();
        NS_TEST_EXPECT_MSG_GT(m_handoffs, 0u, "client callback follows real egress acceptance");
        if (!m_ctp && m_drop != 0 && !m_ackBeforeEvent)
        {
            NS_TEST_EXPECT_MSG_GT(m_pair.senderTransaction->GetResidentSegmentCount(), 0u,
                                  "success retains exact RTP backing before transport ACK");
            NS_TEST_EXPECT_MSG_EQ((m_pair.senderTp->HasGbnDescriptorForTest(0) ||
                                   m_pair.senderTp->HasRetainedPsnForTest(0)), true,
                                  "success preserves packet retransmission descriptors");
        }
        if (!m_ctp && m_drop == 2)
        {
            NS_TEST_EXPECT_MSG_EQ(static_cast<unsigned>(m_pair.senderFunction->DestroyJetty(
                m_jetty->GetJettyNum(), UbDestroyReason::EXPLICIT)),
                static_cast<unsigned>(UbDestroyStatus::PENDING), "graceful destroy waits for RTP drain");
        }
        if (m_reentrantDestroy)
            m_pair.senderFunction->DestroyJetty(m_jetty->GetJettyNum(),
                                                 UbDestroyReason::SIMULATION_STOP);
    }

    void OnTerminal(UbWqeCompletion completion)
    {
        ++m_terminals;
        m_outcome = completion.outcome;
    }

    int OnWire(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        bool request = false;
        bool ack = false;
        UbTransactionFields fields;
        uint32_t payload = UINT32_MAX;
        if (m_ctp)
        {
            UbFullTaHeader base;
            std::string error;
            if (UbPacketFormat::ParseCtpDataBase(packet, base, error))
            {
                if (base.isResponse) ++m_responses;
                else
                {
                    const auto op = static_cast<UbTransactionOpcode>(base.request.GetUbTransactionOpcode());
                    request = op == UbTransactionOpcode::PREFETCH_TGT;
                    if (request)
                    {
                        const auto plan = UbTaHeaderPlan::ForRequest(*FindTransactionRule(op),
                            {base.request.GetTvEn(), base.request.GetMtEn(), base.request.GetUdFlg()});
                        UbPacketFormat::CtpDataParsed parsed;
                        NS_TEST_EXPECT_MSG_EQ(UbPacketFormat::ParseCtpDataExtensions(packet, plan, parsed),
                                              true, "parse real CTP Prefetch and padding");
                        fields = parsed.fields;
                        fields.memoryAccess = UbMemoryAccessFields{parsed.memory.GetVirtualAddress(),
                            parsed.memory.GetTokenId(), parsed.memory.GetLength()};
                        payload = parsed.payloadBytes;
                        UbPacketFormat::CtpData description;
                        description.opcode = op;
                        description.fields = fields;
                        description.payloadBytes = 0;
                        NS_TEST_EXPECT_MSG_EQ(packet->GetSize(), UbPacketFormat::GetCtpDataSize(description),
                                              "CTP actual size includes zero payload and link padding");
                    }
                }
            }
        }
        else
        {
            UbPacketFormat::RtpDataBase base;
            UbPacketFormat::RtpPrefix carrier;
            if (UbPacketFormat::TryParseRtpPrefix(packet, carrier) &&
                carrier.transportHeader.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA) &&
                UbPacketFormat::ParseRtpDataBase(packet, base).IsSuccess())
            {
                if (base.transaction.isResponse) ++m_responses;
                else
                {
                    const auto& ta = base.transaction.request;
                    const auto op = static_cast<UbTransactionOpcode>(ta.GetUbTransactionOpcode());
                    request = op == UbTransactionOpcode::PREFETCH_TGT;
                    if (request)
                    {
                        const auto plan = UbTaHeaderPlan::ForRequest(*FindTransactionRule(op),
                            {ta.GetTvEn(), ta.GetMtEn(), ta.GetUdFlg()});
                        UbPacketFormat::RtpDataExtensions parsed;
                        NS_TEST_EXPECT_MSG_EQ(UbPacketFormat::ParseRtpDataExtensions(packet, plan, parsed).IsSuccess(),
                                              true, "parse real RTP Prefetch");
                        fields = parsed.fields;
                        fields.memoryAccess = UbMemoryAccessFields{parsed.memory.GetVirtualAddress(),
                            parsed.memory.GetTokenId(), parsed.memory.GetLength()};
                        payload = parsed.payloadBytes;
                        NS_TEST_EXPECT_MSG_EQ(base.prefix.transportHeader.GetLastPacket(), true,
                                              "Prefetch is structurally one packet");
                    }
                }
            }
            UbPacketFormat::RtpPrefix prefix;
            ack = port == m_pair.receiverPort &&
                  UbPacketFormat::TryParseRtpPrefix(packet, prefix) &&
                  prefix.transportHeader.GetTPOpcode() != static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA);
        }
        if (request)
        {
            ++m_packets;
            NS_TEST_EXPECT_MSG_EQ(payload, 0u, "logical range creates no packet data");
            NS_TEST_EXPECT_MSG_EQ(fields.memoryAccess.has_value(), true, "wire contains MAETAH");
            if (fields.memoryAccess)
            {
                NS_TEST_EXPECT_MSG_EQ(fields.memoryAccess->address, 0x12345000u, "wire address");
                NS_TEST_EXPECT_MSG_EQ(fields.memoryAccess->tokenId, 0x1234u, "wire token");
                NS_TEST_EXPECT_MSG_EQ(fields.memoryAccess->length, m_range, "wire logical range");
            }
        }
        if (ack) ++m_acks;
        if (!m_dropped && ((m_drop == 1 && request) || (m_drop == 2 && ack)))
        {
            m_dropped = true;
            Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
            return 0;
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }

    void Check(bool ctp, const std::string& scheduler, uint32_t range,
               UbRetransmissionMode mode = UbRetransmissionMode::GBN, uint32_t drop = 0,
               bool ackBeforeEvent = false, bool cancelAtHandoff = false,
               bool reentrantDestroy = false)
    {
        m_ctp = ctp;
        m_range = range;
        m_drop = drop;
        m_ackBeforeEvent = ackBeforeEvent;
        m_cancelAtHandoff = cancelAtHandoff;
        m_reentrantDestroy = reentrantDestroy;
        m_dropped = false;
        m_completed = m_terminals = m_packets = m_responses = m_calls = m_acks = m_handoffs = 0;
        m_handoffTime = m_completeTime = m_targetTime = Seconds(0);
        m_pair = BuildTargetExecutionPair(false, scheduler);
        m_jetty = m_pair.senderJetty;
        if (ctp)
        {
            m_pair.senderFunction->CreateJetty(m_pair.sender->GetId(), m_pair.receiver->GetId(), 4);
            m_jetty = m_pair.senderFunction->GetJetty(4);
            m_key = {1, m_pair.receiver->GetId(), 1, 7};
            auto service = m_pair.sender->GetObject<UbController>()->GetCtpTransportService();
            NS_TEST_ASSERT_MSG_EQ(service->PrepareJetty(m_jetty, m_key), true, "prepare CTP");
        }
        m_jetty->SetTaSegmentBytes(64);
        m_jetty->SetClientCallback(MakeCallback(&UbPrefetchLocalCompletionTest::OnComplete, this));
        m_jetty->SetWqeCompletionCallback(MakeCallback(&UbPrefetchLocalCompletionTest::OnTerminal, this));
        m_pair.senderPort->GetUbQueue()->TraceConnectWithoutContext("UbEnqueue",
            MakeCallback(&UbPrefetchLocalCompletionTest::OnHandoff, this));
        m_pair.senderPort->SetFaultCallBack(MakeCallback(&UbPrefetchLocalCompletionTest::OnWire, this));
        m_pair.receiverPort->SetFaultCallBack(MakeCallback(&UbPrefetchLocalCompletionTest::OnWire, this));
        for (auto tp : {m_pair.senderTp, m_pair.receiverTp})
        {
            tp->SetRetransEnable(true);
            tp->SetRetransmissionMode(mode);
            tp->SetBaseRto(MicroSeconds(5));
        }
        m_pair.senderTransaction->SetLocalCompletionDelayForTest(ackBeforeEvent ? MicroSeconds(60) : Time(0));
        m_pair.receiverTransaction->SetTargetExecutionDelay(MicroSeconds(30));
        m_pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
            [this](Ptr<const UbWqeSegment> request, const UbTransactionRule& rule, UbTargetCompletion done) {
                ++m_calls;
                m_targetTime = Simulator::Now();
                NS_TEST_EXPECT_MSG_EQ(request->GetLogicalBytes(), m_range, "target retains entire range");
                NS_TEST_EXPECT_MSG_EQ(request->GetPayloadBytes(), 0u, "target receives no data");
                NS_TEST_EXPECT_MSG_EQ(rule.requiresResponse, false, "no target response");
                auto mutableRequest = ConstCast<UbWqeSegment>(request);
                NS_TEST_EXPECT_MSG_EQ(m_pair.receiverTransaction->BuildTransactionResponse(
                    202, mutableRequest, rule, UbWorkExecutionResult{}), nullptr,
                    "response construction itself rejects no-response operations");
                done(UbWorkExecutionResult{});
                done(UbWorkExecutionResult{});
            }));
        auto illegal = MakeWqe(range);
        illegal->SetExplicitPayload(Create<Packet>(1));
        NS_TEST_ASSERT_MSG_NE(static_cast<unsigned>(Submit(illegal).status), 0u,
                              "explicit nonempty Prefetch payload is rejected before ownership");
        NS_TEST_ASSERT_MSG_EQ(m_pair.senderTransaction->GetResidentOperationCount(), 0u,
                              "rejection leaves no operation");
        auto wqe = MakeWqe(range);
        NS_TEST_ASSERT_MSG_EQ(static_cast<unsigned>(Submit(wqe).status), 0u, "admit Prefetch");
        NS_TEST_ASSERT_MSG_EQ(wqe->GetTaSsnSize(), 1u, "one reserved TASSN regardless of range");
        NS_TEST_ASSERT_MSG_EQ(m_completed, 0u, "admission is not local success");
        // Zero egress capacity provides real allocator backpressure without dequeuing the source.
        m_pair.senderPort->GetUbQueue()->SetAttribute("MaxEgressBytes", UintegerValue(0));
        Simulator::Schedule(MicroSeconds(5), [this]() {
            NS_TEST_ASSERT_MSG_EQ(m_completed, 0u, "backpressure cannot complete");
            NS_TEST_ASSERT_MSG_EQ(m_packets, 0u, "backpressure preserves the source packet");
            NS_TEST_ASSERT_MSG_EQ(m_handoffs, 0u, "no successful egress acceptance yet");
            NS_TEST_ASSERT_MSG_EQ(m_jetty->GetTaSsnSndNxt(), 1u, "one admitted transaction segment");
            m_pair.senderPort->GetUbQueue()->SetAttribute("MaxEgressBytes", UintegerValue(65536));
            m_pair.senderPort->TriggerTransmit();
        });
        if (ackBeforeEvent)
        {
            Simulator::Schedule(MicroSeconds(20), [this]() {
                NS_TEST_ASSERT_MSG_EQ(m_completed, 0u, "TP ACK cannot replace the pending local event");
                NS_TEST_ASSERT_MSG_EQ(m_pair.senderTp->GetPsnSndUna(), 1u, "ACK precedes local event");
                NS_TEST_ASSERT_MSG_EQ(m_pair.senderTransaction->GetResidentSegmentCount(), 1u,
                                      "transaction backing protects delayed exact completion");
            });
        }
        Simulator::Stop(MicroSeconds(200));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_terminals, 1u, "one upper terminal");
        NS_TEST_ASSERT_MSG_EQ(m_completed, (cancelAtHandoff ? 0u : 1u), "cancel-before-event wins");
        if (!cancelAtHandoff && !reentrantDestroy)
        {
            NS_TEST_ASSERT_MSG_EQ(m_calls, 1u, "target executes once even after request or ACK loss");
            NS_TEST_ASSERT_MSG_EQ(m_packets, (drop == 0 ? 1u : 2u), "one request PSN, recovered if lost");
            NS_TEST_ASSERT_MSG_EQ(m_responses, 0u, "no actual transaction response packet");
            if (!ackBeforeEvent)
                NS_TEST_ASSERT_MSG_LT(m_completeTime, m_targetTime, "local success precedes delayed target");
        }
        NS_TEST_ASSERT_MSG_EQ(m_pair.senderTransaction->GetResidentOperationCount(), 0u,
                              "normal ACK or explicit stop releases operation backing");
        if (!ctp && drop == 2)
            NS_TEST_ASSERT_MSG_EQ(m_pair.senderFunction->GetJetty(m_jetty->GetJettyNum()), nullptr,
                                  "normal ACK finishes the pending graceful destroy");
        NS_TEST_ASSERT_MSG_EQ(m_pair.receiverTransaction->HasPendingTransportWork(202), false,
                              "target completion releases pending inbound work without a response");
        NS_TEST_ASSERT_MSG_EQ(m_pair.senderTransaction->GetResidentSegmentCount(), 0u,
                              "normal ACK or explicit stop releases segment and work leases");
        if (!ctp)
        {
            NS_TEST_ASSERT_MSG_EQ(m_pair.senderTp->GetOutstandingUnackedSegmentCount(), 0u,
                                  "ACK or explicit stop retires retained TP segment");
            NS_TEST_ASSERT_MSG_EQ(m_pair.senderTp->GetGbnDescriptorCountForTest(), 0u,
                                  "ACK or explicit stop retires packet descriptors");
        }
        std::cout << "Prefetch ctp=" << ctp << " scheduler=" << scheduler << " range=" << range
                  << " mode=" << unsigned(mode) << " loss=" << drop << " handoff=" << m_handoffTime
                  << " complete=" << m_completeTime << " target=" << m_targetTime << " packets="
                  << m_packets << " TAresponses=" << m_responses << " TPACKs=" << m_acks
                  << " cleanup=" << (cancelAtHandoff || reentrantDestroy ? "explicit-stop" : (ctp ? "local-event" : "normal-ACK")) << '\n';
        Simulator::Destroy();
        m_pair = {};
        m_jetty = nullptr;
    }

    void DoRun() override
    {
        for (bool ctp : {false, true})
            for (const auto& scheduler : {"RR", "DWRR"})
                for (uint32_t range : {64u, 4096u, 4097u, 65536u, 131072u})
                    Check(ctp, scheduler, range);
        for (auto mode : {UbRetransmissionMode::GBN, UbRetransmissionMode::SELECTIVE})
            for (uint32_t drop : {1u, 2u}) Check(false, "RR", 131072, mode, drop);
        Check(false, "DWRR", 131072, UbRetransmissionMode::GBN, 0, true);
        for (bool ctp : {false, true})
        {
            Check(ctp, "RR", 131072, UbRetransmissionMode::GBN, 0, false, true);
            Check(ctp, "DWRR", 131072, UbRetransmissionMode::GBN, 0, false, false, true);
        }
    }
    TargetExecutionPair m_pair;
    Ptr<UbJetty> m_jetty;
    UbCtpEntityKey m_key;
    uint32_t m_range{0}, m_drop{0}, m_completed{0}, m_terminals{0}, m_packets{0};
    uint32_t m_responses{0}, m_calls{0}, m_acks{0}, m_handoffs{0};
    bool m_ctp{false}, m_ackBeforeEvent{false}, m_cancelAtHandoff{false};
    bool m_reentrantDestroy{false}, m_dropped{false};
    UbWorkOutcome m_outcome{UbWorkOutcome::COMPLETED};
    Time m_handoffTime, m_completeTime, m_targetTime;
};

class UbPrefetchMalformedTest : public TestCase
{
  public:
    UbPrefetchMalformedTest() : TestCase("Prefetch rejects payload and split requests through the real decoder") {}
  private:
    int Sink(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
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
    void DoRun() override
    {
        for (uint32_t defect = 0; defect < 3; ++defect)
        {
            auto pair = BuildTargetExecutionPair();
            m_calls = m_responses = 0;
            pair.receiverPort->SetFaultCallBack(MakeCallback(&UbPrefetchMalformedTest::Sink, this));
            pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
                [this](Ptr<const UbWqeSegment>, const UbTransactionRule&, UbTargetCompletion done) {
                    ++m_calls;
                    done(UbWorkExecutionResult{});
                }));
            UbTransactionFields fields;
            UbPacketFormat::RtpData data{fields};
            data.opcode = UbTransactionOpcode::PREFETCH_TGT;
            data.sourceTpn = defect == 2 ? 102 : 101;
            data.destinationTpn = 202;
            data.link.packetVl = data.link.creditTargetVl = 7;
            data.source = pair.senderTp->GetSip();
            data.destination = pair.senderTp->GetDip();
            data.memoryBytes = 131072;
            fields.memoryAccess = UbMemoryAccessFields{0x1000, 7, 131072};
            data.rcId = 3;
            data.payloadBytes = defect == 0 ? 1 : 0;
            data.lastPacket = defect == 0;
            Inject(pair, data);
            if (defect != 0)
            {
                data.psn = 1;
                data.sourceTpn = 101;
                data.lastPacket = true;
                Inject(pair, data);
            }
            Simulator::Stop(MicroSeconds(1));
            Simulator::Run();
            NS_TEST_ASSERT_MSG_EQ(m_calls, 0u, "malformed first packet and its tail never execute");
            NS_TEST_ASSERT_MSG_EQ(m_responses, 0u, "malformed Prefetch remains silent");
            NS_TEST_ASSERT_MSG_EQ(pair.receiverTp->GetInboundTaUnitCountForTest(), 0u,
                                  "last packet releases discard state");
            ++data.psn;
            data.msn = data.taSsn = 1;
            data.payloadBytes = 0;
            Inject(pair, data);
            Simulator::Stop(MicroSeconds(1));
            Simulator::Run();
            NS_TEST_ASSERT_MSG_EQ(m_calls, 1u, "next independent Prefetch executes normally");
            NS_TEST_ASSERT_MSG_EQ(m_responses, 0u, "valid Prefetch is also response-free");
            ++data.psn;
            data.msn = data.taSsn = 2;
            data.opcode = UbTransactionOpcode::WRITE;
            data.memoryBytes = data.payloadBytes = 64;
            fields.memoryAccess->length = 64;
            Inject(pair, data);
            Simulator::Stop(MicroSeconds(1));
            Simulator::Run();
            NS_TEST_ASSERT_MSG_EQ(m_calls, 2u, "other transaction on the same TP still executes");
            NS_TEST_ASSERT_MSG_EQ(m_responses, 1u, "Write response is preserved");
            Simulator::Destroy();
        }
        auto pair = BuildTargetExecutionPair();
        auto service = pair.receiver->GetObject<UbController>()->GetCtpTransportService();
        m_calls = 0;
        pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
            [this](Ptr<const UbWqeSegment>, const UbTransactionRule&, UbTargetCompletion done) {
                ++m_calls;
                done(UbWorkExecutionResult{});
            }));
        UbPacketFormat::CtpData data;
        data.opcode = UbTransactionOpcode::PREFETCH_TGT;
        data.logicalBytes = 131072;
        data.sourceEntityId = data.destinationEntityId = 1;
        data.sourceCna = utils::NodeIdToCna16(pair.sender->GetId(), 0);
        data.destinationCna = utils::NodeIdToCna16(pair.receiver->GetId(), 0);
        data.fields.memoryAccess = UbMemoryAccessFields{0x1000, 7, 131072};
        data.link = {false, false, 7, 7, RoutingType::PER_FLOW_SHORTEST_PATHS,
                     UbDatalinkHeaderConfig::PACKET_CNA16};
        data.payloadBytes = 1;
        auto invalid = Create<Packet>(1);
        UbPacketFormat::EncodeCtpData(invalid, data);
        NS_TEST_ASSERT_MSG_EQ(service->HandleReceivedPacket(invalid, 0), false,
                              "CTP decoder rejects real nonempty Prefetch payload");
        NS_TEST_ASSERT_MSG_EQ(m_calls, 0u, "invalid CTP data cannot reach target");
        data.payloadBytes = 0;
        auto valid = Create<Packet>();
        UbPacketFormat::EncodeCtpData(valid, data);
        NS_TEST_ASSERT_MSG_EQ(service->HandleReceivedPacket(valid, 0), true,
                              "next complete header-only CTP request is accepted");
        Simulator::Stop(MicroSeconds(1));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_calls, 1u, "valid CTP Prefetch executes once");
        NS_TEST_ASSERT_MSG_EQ(service->GetQueueCount(), 0u,
                              "target never even creates a CTP response queue");
        Simulator::Destroy();
    }
    uint32_t m_calls{0}, m_responses{0};
};

class UbPrefetchMixedOrderTest : public TestCase
{
  public:
    UbPrefetchMixedOrderTest() : TestCase("mixed Write Prefetch Read retains ordering and rejects forged responses") {}
  private:
    void Complete(uint32_t id, uint32_t) { m_completed.push_back(id); }
    void Check(bool ctp)
    {
        auto pair = BuildTargetExecutionPair();
        auto jetty = pair.senderJetty;
        auto service = pair.sender->GetObject<UbController>()->GetCtpTransportService();
        auto remoteService = pair.receiver->GetObject<UbController>()->GetCtpTransportService();
        UbCtpEntityKey key{1, pair.receiver->GetId(), 1, 7};
        if (ctp)
        {
            pair.senderFunction->CreateJetty(pair.sender->GetId(), pair.receiver->GetId(), 4);
            jetty = pair.senderFunction->GetJetty(4);
            NS_TEST_ASSERT_MSG_EQ(service->PrepareJetty(jetty, key), true, "CTP requester");
        }
        m_completed.clear();
        m_executions = 0;
        jetty->SetClientCallback(MakeCallback(&UbPrefetchMixedOrderTest::Complete, this));
        pair.senderTransaction->SetLocalCompletionDelayForTest(MicroSeconds(20));
        pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
            [this](Ptr<const UbWqeSegment> request, const UbTransactionRule&, UbTargetCompletion done) {
                ++m_executions;
                if (request->GetType() == UbTransactionOpcode::WRITE)
                    Simulator::Schedule(MicroSeconds(10), [done]() { done(UbWorkExecutionResult{}); });
                else
                {
                    UbWorkExecutionResult result;
                    if (request->GetType() == UbTransactionOpcode::PREFETCH_TGT)
                        result.outcome = UbWorkOutcome::FAILED;
                    done(result); // Prefetch target failure remains silent and cannot change local success.
                }
            }));
        uint32_t id = 930;
        for (auto opcode : {UbTransactionOpcode::WRITE, UbTransactionOpcode::PREFETCH_TGT,
                            UbTransactionOpcode::READ})
        {
            auto wqe = pair.senderFunction->CreateWqe(pair.sender->GetId(), pair.receiver->GetId(),
                                                       64, id++, opcode);
            wqe->SetOrderType(OrderType::ORDER_NO);
            wqe->SetSrcEntityId(1);
            wqe->SetDstEntityId(1);
            wqe->SetSport(0);
            wqe->SetDport(0);
            wqe->SetPriority(7);
            const auto submitted = ctp ? pair.senderFunction->SubmitCtpWqe(wqe, 4, key)
                                      : pair.senderFunction->SubmitWqe(wqe, 3);
            NS_TEST_ASSERT_MSG_EQ(static_cast<unsigned>(submitted.status), 0u, "submit mixed operations");
        }
        Ptr<UbWqeSegment> fake = CreateObject<UbWqeSegment>();
        Simulator::Schedule(MicroSeconds(1), [this, pair, jetty, service, remoteService, fake, ctp]() {
            UbTransactionOperationSnapshot snapshot;
            NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->TryGetOperationSnapshot(jetty->GetJettyNum(),
                                                                                   931, snapshot), true,
                                  "Prefetch backing remains until its local event");
            fake->SetSrc(pair.receiver->GetId());
            fake->SetDest(pair.sender->GetId());
            fake->SetType(UbTransactionOpcode::TAACK);
            fake->SetRequestOpcode(UbTransactionOpcode::PREFETCH_TGT);
            fake->SetSegmentKind(UbTransactionSegmentKind::RESPONSE);
            fake->SetSize(1);
            fake->SetPayloadBytes(0);
            fake->SetCarrierBytes(1);
            fake->SetTaskId(931);
            fake->SetOriginJettyNum(jetty->GetJettyNum());
            fake->SetRequestTassn(1);
            fake->SetTransactionCorrelation(snapshot.operationIdentity, snapshot.segmentIdentities.at(0));
            if (!ctp) fake->SetResolvedTpIdentity(snapshot.resolvedTpIdentities.at(0));
            NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->ProcessInboundTaResponse(fake), false,
                                  "exact correlation does not make a no-response operation outstanding");
            if (ctp)
            {
                const auto rcid = *pair.senderTransaction->GetCtpRequesterRcid(4);
                fake->SetCtpRequesterIdentity(rcid, 1);
                fake->SetSport(0);
                fake->SetDport(0);
                fake->SetPriority(7);
                UbCtpEntityKey foundKey;
                std::string reason;
                NS_TEST_ASSERT_MSG_NE(pair.senderTransaction->FindCtpAdmitted(rcid, 1, foundKey, reason),
                                      nullptr, "local admitted lookup still finds Prefetch");
                NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->FindCtpOutstanding(rcid, 1, foundKey, reason),
                                      nullptr, "wire response lookup excludes Prefetch");
                const UbCtpEntityKey reverse{1, pair.sender->GetId(), 1, 7};
                for (uint32_t duplicate = 0; duplicate < 2; ++duplicate)
                    service->HandleReceivedPacket(remoteService->BuildResponsePacketForTest(fake, reverse), 0);
            }
            NS_TEST_ASSERT_MSG_EQ(jetty->GetTaSsnSndUna(), 0u, "out-of-order Read still waits for Write");
        });
        Simulator::Schedule(MicroSeconds(15), [this, pair, jetty, service, remoteService, fake, ctp]() {
            NS_TEST_ASSERT_MSG_EQ(m_completed.size(), 1u, "only preceding Write has completed");
            NS_TEST_ASSERT_MSG_EQ(m_completed.at(0), 930u, "preceding Write completes first");
            NS_TEST_ASSERT_MSG_EQ(jetty->GetTaSsnSndUna(), 1u, "Prefetch awaits only its local event");
            NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->ProcessInboundTaResponse(fake), false,
                                  "duplicate late fake response cannot advance Prefetch");
            if (ctp)
                service->HandleReceivedPacket(remoteService->BuildResponsePacketForTest(fake,
                    {1, pair.sender->GetId(), 1, 7}), 0);
            NS_TEST_ASSERT_MSG_EQ(jetty->GetTaSsnSndUna(), 1u, "wire fake does not change frontier");
        });
        Simulator::Stop(MicroSeconds(50));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ((m_completed == std::vector<uint32_t>{930, 931, 932}), true,
                              "local event joins the existing contiguous completion frontier");
        NS_TEST_ASSERT_MSG_EQ(m_executions, 3u, "all targets execute once");
        NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->GetResidentOperationCount(), 0u, "all backing drained");
        NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->ProcessInboundTaResponse(fake), false,
                              "response after retirement is ignored");
        if (ctp)
            service->HandleReceivedPacket(remoteService->BuildResponsePacketForTest(fake,
                {1, pair.sender->GetId(), 1, 7}), 0);
        NS_TEST_ASSERT_MSG_EQ(m_completed.size(), 3u, "late wire response cannot complete twice");
        std::cout << "Mixed Prefetch ctp=" << ctp << " order=930,931,932 fake-responses=ignored cleanup=normal\n";
        Simulator::Destroy();
    }
    void DoRun() override { Check(false); Check(true); }
    std::vector<uint32_t> m_completed;
    uint32_t m_executions{0};
};

class UbPrefetchRequesterReuseTest : public TestCase
{
  public:
    UbPrefetchRequesterReuseTest() : TestCase("canceled Prefetch events cannot affect replacement Jetty or TPG") {}
  private:
    void Complete(uint32_t, uint32_t) { ++m_completed; }
    void Terminal(UbWqeCompletion terminal)
    {
        m_outcomes.push_back(terminal.outcome);
    }
    void Check(bool ctp, bool group, bool beforeHandoff)
    {
        auto pair = BuildTargetExecutionPair(group);
        auto function = pair.senderFunction;
        auto transaction = pair.senderTransaction;
        auto controller = pair.sender->GetObject<UbController>();
        auto service = controller->GetCtpTransportService();
        const uint32_t jettyId = ctp ? 4 : 3;
        UbCtpEntityKey key{1, pair.receiver->GetId(), 1, 7};
        if (ctp)
        {
            function->CreateJetty(pair.sender->GetId(), pair.receiver->GetId(), jettyId);
            NS_TEST_ASSERT_MSG_EQ(service->PrepareJetty(function->GetJetty(jettyId), key), true, "prepare");
        }
        const auto bindCallbacks = [&]() {
            function->GetJetty(jettyId)->SetClientCallback(MakeCallback(&UbPrefetchRequesterReuseTest::Complete, this));
            function->GetJetty(jettyId)->SetWqeCompletionCallback(MakeCallback(&UbPrefetchRequesterReuseTest::Terminal, this));
        };
        const auto submit = [&]() {
            auto wqe = function->CreateWqe(pair.sender->GetId(), pair.receiver->GetId(), 131072,
                                            940, UbTransactionOpcode::PREFETCH_TGT);
            wqe->SetSrcEntityId(1);
            wqe->SetDstEntityId(1);
            wqe->SetSport(0);
            wqe->SetDport(0);
            wqe->SetPriority(7);
            return ctp ? function->SubmitCtpWqe(wqe, jettyId, key) : function->SubmitWqe(wqe, jettyId);
        };
        m_completed = 0;
        m_outcomes.clear();
        bindCallbacks();
        transaction->SetLocalCompletionDelayForTest(MicroSeconds(40));
        if (beforeHandoff)
            pair.senderPort->GetUbQueue()->SetAttribute("MaxEgressBytes", UintegerValue(0));
        NS_TEST_ASSERT_MSG_EQ(static_cast<unsigned>(submit().status), 0u, "old operation accepted");
        UbLifecycleResourceIdentity oldRequester;
        function->TryGetJettyLifecycleIdentity(jettyId, oldRequester);
        const uint32_t oldRcid = transaction->GetCtpRequesterRcid(jettyId).value_or(UINT32_MAX);
        const std::optional<UbLifecycleResourceIdentity> oldGroup = group
            ? std::optional{transaction->FindRtpTransportReference(jettyId)->GetIdentity()} : std::nullopt;
        Simulator::Stop(MicroSeconds(1));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_completed, 0u, "old local event has not fired");
        if (!ctp)
            NS_TEST_ASSERT_MSG_EQ(pair.senderTp->GetPsnSndUna(), (beforeHandoff ? 0u : 1u),
                                  "case distinguishes waiting source from handed-off and ACKed request");
        NS_TEST_ASSERT_MSG_EQ(static_cast<unsigned>(function->DestroyJetty(jettyId,
            UbDestroyReason::SIMULATION_STOP)), static_cast<unsigned>(UbDestroyStatus::COMPLETED),
            "force cancels pending local event and releases exact backing");
        NS_TEST_ASSERT_MSG_EQ(transaction->GetResidentOperationCount(), 0u, "old operation is released");
        auto coordinator = UbLifecycleCoordinator::GetOrCreate(pair.sender);
        NS_TEST_ASSERT_MSG_EQ(coordinator->GetSnapshot(oldRequester).activeTrackedEventLeases, 0u,
                              "old requester has no pending event lease");
        if (group)
            NS_TEST_ASSERT_MSG_EQ(static_cast<unsigned>(controller->DestroyRtpTpGroup(*oldGroup,
                UbDestroyReason::SIMULATION_STOP)), static_cast<unsigned>(UbDestroyStatus::COMPLETED),
                "retire old group while preserving physical TP members");
        function->CreateJetty(pair.sender->GetId(), pair.receiver->GetId(), jettyId);
        if (ctp)
            NS_TEST_ASSERT_MSG_EQ(service->PrepareJetty(function->GetJetty(jettyId), key), true,
                                  "replacement CTP requester");
        else
            NS_TEST_ASSERT_MSG_EQ(transaction->JettyBindTp(pair.sender->GetId(), pair.receiver->GetId(),
                jettyId, group, group ? std::vector<uint32_t>{101, 102} : std::vector<uint32_t>{101}), true,
                "replacement requester binds to live members");
        UbLifecycleResourceIdentity replacement;
        function->TryGetJettyLifecycleIdentity(jettyId, replacement);
        NS_TEST_ASSERT_MSG_NE(replacement.generation, oldRequester.generation, "same Jetty number, new generation");
        if (ctp)
            NS_TEST_ASSERT_MSG_NE(*transaction->GetCtpRequesterRcid(jettyId), oldRcid,
                                  "replacement has a fresh wire requester identity");
        if (group)
            NS_TEST_ASSERT_MSG_EQ((transaction->FindRtpTransportReference(jettyId)->GetIdentity() == *oldGroup),
                                  false, "replacement group has a new exact identity");
        bindCallbacks();
        transaction->SetLocalCompletionDelayForTest(MicroSeconds(80));
        pair.senderPort->GetUbQueue()->SetAttribute("MaxEgressBytes", UintegerValue(65536));
        NS_TEST_ASSERT_MSG_EQ(static_cast<unsigned>(submit().status), 0u, "same WQE ID is accepted in new owner");
        pair.senderPort->TriggerTransmit();
        Simulator::Stop(MicroSeconds(50));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_completed, 0u, "old 40us event cannot complete the replacement");
        Simulator::Stop(MicroSeconds(60));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_completed, 1u, "replacement completes at its own handoff event");
        NS_TEST_ASSERT_MSG_EQ((m_outcomes == std::vector<UbWorkOutcome>{UbWorkOutcome::FLUSHED,
                                                                       UbWorkOutcome::COMPLETED}),
                              true, "one management terminal then one new success");
        NS_TEST_ASSERT_MSG_EQ(transaction->GetResidentOperationCount(), 0u, "replacement ACK/event drained");
        NS_TEST_ASSERT_MSG_EQ(coordinator->GetSnapshot(replacement).activeTrackedEventLeases, 0u,
                              "replacement tracked event lease resolved");
        std::cout << "Prefetch reuse ctp=" << ctp << " group=" << group << " before-handoff="
                  << beforeHandoff << " old=" << oldRequester << " new=" << replacement
                  << " outcomes=flushed,completed cleanup=force-then-normal\n";
        Simulator::Destroy();
    }
    void DoRun() override
    {
        for (bool before : {true, false})
        {
            Check(false, false, before);
            Check(false, true, before);
            Check(true, false, before);
        }
    }
    uint32_t m_completed{0};
    std::vector<UbWorkOutcome> m_outcomes;
};

class UbPrefetchOrderedCancellationTest : public TestCase
{
  public:
    UbPrefetchOrderedCancellationTest()
        : TestCase("Prefetch ready behind Write survives normal drain or ordered cancellation") {}
  private:
    int DelayAck(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        UbPacketFormat::RtpPrefix prefix;
        if (UbPacketFormat::TryParseRtpPrefix(packet, prefix) &&
            prefix.transportHeader.GetTPOpcode() != static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA) &&
            Simulator::Now() < MicroSeconds(50))
        {
            Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
            return 0;
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }
    void Complete(uint32_t id, uint32_t) { m_completed.push_back(id); }
    void Terminal(UbWqeCompletion completion) { m_outcomes.push_back(completion.outcome); }
    void Check(std::optional<UbDestroyReason> reason)
    {
        auto pair = BuildTargetExecutionPair();
        m_completed.clear();
        m_outcomes.clear();
        pair.receiverPort->SetFaultCallBack(MakeCallback(&UbPrefetchOrderedCancellationTest::DelayAck, this));
        pair.senderJetty->SetClientCallback(MakeCallback(&UbPrefetchOrderedCancellationTest::Complete, this));
        pair.senderJetty->SetWqeCompletionCallback(MakeCallback(&UbPrefetchOrderedCancellationTest::Terminal, this));
        for (auto tp : {pair.senderTp, pair.receiverTp})
        {
            tp->SetRetransEnable(true);
            tp->SetBaseRto(MicroSeconds(5));
        }
        pair.receiverTransaction->SetTargetExecutor(UbTargetExecutor(
            [](Ptr<const UbWqeSegment> request, const UbTransactionRule&, UbTargetCompletion done) {
                if (request->GetType() == UbTransactionOpcode::WRITE)
                    Simulator::Schedule(MicroSeconds(30), [done]() { done(UbWorkExecutionResult{}); });
                else done(UbWorkExecutionResult{});
            }));
        uint32_t id = 950;
        for (auto opcode : {UbTransactionOpcode::WRITE, UbTransactionOpcode::PREFETCH_TGT})
        {
            auto wqe = pair.senderFunction->CreateWqe(pair.sender->GetId(), pair.receiver->GetId(),
                                                       64, id++, opcode);
            wqe->SetOrderType(OrderType::ORDER_NO);
            NS_TEST_ASSERT_MSG_EQ(static_cast<unsigned>(pair.senderFunction->SubmitWqe(wqe, 3).status),
                                  0u, "submit ordered-notification pair");
        }
        Simulator::Schedule(MicroSeconds(10), [this, pair, reason]() {
            NS_TEST_ASSERT_MSG_EQ(m_completed.size(), 0u, "locally ready Prefetch waits behind Write");
            NS_TEST_ASSERT_MSG_EQ(pair.senderJetty->GetTaSsnSndUna(), 0u, "Write holds contiguous frontier");
            NS_TEST_ASSERT_MSG_EQ(pair.senderTp->GetPsnSndUna(), 0u, "TP ACK is still absent");
            NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->GetResidentSegmentCount(), 2u,
                                  "both requests retain backing while ACKs are withheld");
            if (reason) pair.senderFunction->DestroyJetty(3, *reason);
        });
        Simulator::Stop(MicroSeconds(150));
        Simulator::Run();
        const auto expected = reason ? (*reason == UbDestroyReason::ERROR ? UbWorkOutcome::FAILED
                                                                          : UbWorkOutcome::FLUSHED)
                                     : UbWorkOutcome::COMPLETED;
        NS_TEST_ASSERT_MSG_EQ((m_outcomes == std::vector<UbWorkOutcome>{expected, expected}), true,
                              "existing upper terminal rules apply once per WQE");
        NS_TEST_ASSERT_MSG_EQ(m_completed.size(), (reason ? 0u : 2u), "ready is not an out-of-order callback");
        if (!reason)
            NS_TEST_ASSERT_MSG_EQ((m_completed == std::vector<uint32_t>{950, 951}), true,
                                  "Prefetch notification follows Write without waiting for its own ACK");
        if (reason == UbDestroyReason::ERROR)
        {
            // Existing management cancellation retires retry descriptors. The deliberately
            // lost ACK therefore leaves retained work until an explicit stop cleans it.
            NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->GetResidentOperationCount(), 1u,
                                  "failed Prefetch retains its unacknowledged backing");
            pair.senderFunction->DestroyJetty(3, UbDestroyReason::SIMULATION_STOP);
            NS_TEST_ASSERT_MSG_EQ(m_outcomes.size(), 2u, "stop cannot repeat failed terminals");
            // Write's TA response has already released its Transaction record, but its
            // canceled TP packet also lost its ACK. Dispose the fixture's explicit TP owner.
            pair.senderTp->Dispose();
        }
        NS_TEST_ASSERT_MSG_EQ(pair.senderTransaction->GetResidentOperationCount(), 0u, "operations drained");
        NS_TEST_ASSERT_MSG_EQ(pair.senderTp->GetOutstandingUnackedSegmentCount(), 0u, "TP state drained");
        std::cout << "Prefetch ready-behind-Write reason=" << (reason ? int(*reason) : -1)
                  << " terminals=" << m_outcomes.size() << " cleanup=" << (reason ? "explicit-stop" : "ACK") << '\n';
        Simulator::Destroy();
    }
    void DoRun() override
    {
        Check(std::nullopt);
        Check(UbDestroyReason::ERROR);
        Check(UbDestroyReason::SIMULATION_STOP);
    }
    std::vector<uint32_t> m_completed;
    std::vector<UbWorkOutcome> m_outcomes;
};

class UbTargetExecutionSeamSuite : public TestSuite
{
  public:
    UbTargetExecutionSeamSuite() : TestSuite("unified-bus-target-execution", Type::UNIT)
    {
        AddTestCase(new UbPrefetchOrderedCancellationTest, TestCase::Duration::QUICK);
        AddTestCase(new UbPrefetchRequesterReuseTest, TestCase::Duration::QUICK);
        AddTestCase(new UbPrefetchMixedOrderTest, TestCase::Duration::QUICK);
        AddTestCase(new UbPrefetchMalformedTest, TestCase::Duration::QUICK);
        AddTestCase(new UbPrefetchLocalCompletionTest, TestCase::Duration::QUICK);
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
