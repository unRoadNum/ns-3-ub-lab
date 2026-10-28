// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/ethernet-header.h"
#include "ns3/ethernet-trailer.h"
#include "ns3/node.h"
#include "ns3/roce-header.h"
#include "ns3/roce-network-helper.h"
#include "ns3/test.h"
#include "ns3/uinteger.h"

#include <array>
#include <memory>
#include <vector>

using namespace ns3;

namespace
{
class AtomicCodecTest : public TestCase
{
  public:
    AtomicCodecTest()
        : TestCase("AtomicETH and AtomicAckETH have normative network-order bytes")
    {
    }

  private:
    void DoRun() override
    {
        RoceAtomicEthHeader request;
        request.SetVirtualAddress(0x0102030405060708ULL);
        request.SetRkey(0x11223344);
        request.SetSwapAdd(0x5152535455565758ULL);
        request.SetCompare(0xa1a2a3a4a5a6a7a8ULL);
        auto packet = Create<Packet>();
        packet->AddHeader(request);
        const std::array<uint8_t, 28> expected{
            1,    2,    3,    4,    5,    6,    7,    8,    0x11, 0x22, 0x33, 0x44, 0x51, 0x52,
            0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0xa1, 0xa2, 0xa3, 0xa4, 0xa5, 0xa6, 0xa7, 0xa8};
        std::array<uint8_t, 28> bytes{};
        NS_TEST_ASSERT_MSG_EQ(packet->GetSize(), 28u, "AtomicETH is 28 bytes");
        packet->CopyData(bytes.data(), bytes.size());
        NS_TEST_ASSERT_MSG_EQ((bytes == expected), true, "AtomicETH field layout and byte order");
        RoceAtomicEthHeader decoded;
        packet->RemoveHeader(decoded);
        NS_TEST_ASSERT_MSG_EQ(decoded.GetVirtualAddress(), 0x0102030405060708ULL, "VA");
        NS_TEST_ASSERT_MSG_EQ(decoded.GetRkey(), 0x11223344u, "R_Key");
        NS_TEST_ASSERT_MSG_EQ(decoded.GetSwapAdd(), 0x5152535455565758ULL, "Swap/Add");
        NS_TEST_ASSERT_MSG_EQ(decoded.GetCompare(), 0xa1a2a3a4a5a6a7a8ULL, "Compare");

        RoceAtomicAckEthHeader response;
        response.SetOriginalValue(0x0102030405060708ULL);
        packet->AddHeader(response);
        std::array<uint8_t, 8> original{};
        packet->CopyData(original.data(), original.size());
        const std::array<uint8_t, 8> expectedOriginal{1, 2, 3, 4, 5, 6, 7, 8};
        NS_TEST_ASSERT_MSG_EQ(packet->GetSize(), 8u, "AtomicAckETH is 8 bytes");
        NS_TEST_ASSERT_MSG_EQ((original == expectedOriginal), true, "original value network order");
        RoceAtomicAckEthHeader decodedResponse;
        packet->RemoveHeader(decodedResponse);
        NS_TEST_ASSERT_MSG_EQ(decodedResponse.GetOriginalValue(),
                              0x0102030405060708ULL,
                              "old value");
    }
};

Ptr<Packet>
DecodeFrame(Ptr<const Packet> frame)
{
    auto packet = frame->Copy();
    EthernetHeader eth(false);
    EthernetTrailer trailer;
    packet->RemoveHeader(eth);
    packet->RemoveTrailer(trailer);
    Ipv4Header ip;
    UdpHeader udp;
    return DecodeRoceDatagram(packet, ip, udp) ? packet : nullptr;
}

class AtomicFaultLink : public UbLink
{
  public:
    bool dropRequest{false}, dropResponse{false}, dropAllResponses{false};
    bool duplicateRequest{false}, duplicateResponse{false};
    bool requestDropped{false}, responseDropped{false};
    int64_t readPsn{-1};

    bool TransmitPacket(Ptr<Packet> frame, Ptr<NetDevice> source, Time txTime) override
    {
        auto packet = DecodeFrame(frame);
        if (packet)
        {
            RoceBthHeader bth;
            packet->RemoveHeader(bth);
            const bool request = bth.GetOpcode() == 0x13 || bth.GetOpcode() == 0x14;
            const bool response = bth.GetOpcode() == 0x12;
            if (request && dropRequest && !requestDropped)
            {
                requestDropped = true;
                return true;
            }
            if (!responseDropped && bth.GetOpcode() >= 0x0d && bth.GetOpcode() <= 0x10 &&
                bth.GetPsn() == readPsn)
            {
                responseDropped = true;
                return true;
            }
            if (response && (dropAllResponses || (dropResponse && !responseDropped)))
            {
                responseDropped = true;
                return true;
            }
            if ((request && duplicateRequest) || (response && duplicateResponse))
            {
                UbLink::TransmitPacket(frame->Copy(), source, txTime);
            }
        }
        return UbLink::TransmitPacket(frame, source, txTime);
    }
};

/** The same two-endpoint/switch/link production fixture used by the Read tests. */
struct AtomicNetwork
{
    RoceNetworkHelper helper;
    Ptr<Node> sourceNode{CreateObject<Node>()}, targetNode{CreateObject<Node>()};
    Ptr<Node> switchNode{CreateObject<Node>()};
    Ptr<RoceNetDevice> source, left, right, target;
    Ptr<RoceTransportService> requester, responder;
    Ptr<RoceQueuePair> local, remote;
    Ptr<AtomicFaultLink> fault{CreateObject<AtomicFaultLink>()};

    explicit AtomicNetwork(uint32_t initial = 0, uint32_t depth = 1)
    {
        source = helper.AddPort(sourceNode, Mac48Address("00:00:00:00:60:01"), DataRate("8Gbps"));
        left = helper.AddPort(switchNode, Mac48Address("00:00:00:00:60:02"), DataRate("8Gbps"));
        right = helper.AddPort(switchNode, Mac48Address("00:00:00:00:60:03"), DataRate("8Gbps"));
        target = helper.AddPort(targetNode, Mac48Address("00:00:00:00:60:04"), DataRate("8Gbps"));
        helper.Connect(source, left, NanoSeconds(1));
        fault->SetAttribute("Delay", TimeValue(NanoSeconds(1)));
        right->Attach(fault);
        target->Attach(fault);
        auto sw = helper.InstallSwitch(switchNode);
        sw->AddRoute(Ipv4Address("10.6.0.1"),
                     left,
                     Mac48Address::ConvertFrom(source->GetAddress()));
        sw->AddRoute(Ipv4Address("10.6.0.2"),
                     right,
                     Mac48Address::ConvertFrom(target->GetAddress()));
        requester = helper.InstallEndpoint(sourceNode,
                                           source,
                                           Ipv4Address("10.6.0.1"),
                                           Mac48Address::ConvertFrom(left->GetAddress()));
        responder = helper.InstallEndpoint(targetNode,
                                           target,
                                           Ipv4Address("10.6.0.2"),
                                           Mac48Address::ConvertFrom(right->GetAddress()));
        for (auto service : {requester, responder})
        {
            service->SetAttribute("PathMtu", UintegerValue(4));
            service->SetAttribute("MaxReadOutstanding", UintegerValue(depth));
            service->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(10)));
            service->SetAttribute("MaxRetries", UintegerValue(10));
        }
        local = requester->CreateQueuePair(3, Ipv4Address("10.6.0.2"), initial);
        remote = responder->CreateQueuePair(3, Ipv4Address("10.6.0.1"), 0, initial);
    }

    void Raw(uint32_t psn, uint8_t opcode, Ptr<Packet> packet)
    {
        RoceBthHeader bth;
        bth.SetOpcode(opcode);
        bth.SetDestinationQp(3);
        bth.SetPsn(psn);
        packet->AddAtEnd(Create<Packet>(4));
        packet->AddHeader(bth);
        UdpHeader udp;
        udp.SetSourcePort(49155);
        udp.SetDestinationPort(4791);
        packet->AddHeader(udp);
        Ipv4Header ip;
        ip.SetSource(Ipv4Address("10.6.0.1"));
        ip.SetDestination(Ipv4Address("10.6.0.2"));
        ip.SetProtocol(17);
        ip.SetTtl(64);
        ip.SetPayloadSize(packet->GetSize());
        ip.EnableChecksum();
        packet->AddHeader(ip);
        source->Send(packet, left->GetAddress(), 0x0800);
    }

    void DuplicateAtomic(uint32_t psn, uint8_t opcode = 0x13)
    {
        RoceAtomicEthHeader atomic;
        // Duplicate identity is PSN, not an address/key/operand comparison.
        atomic.SetVirtualAddress(0xdead);
        atomic.SetRkey(0xbad);
        atomic.SetSwapAdd(0);
        atomic.SetCompare(1);
        auto packet = Create<Packet>();
        packet->AddHeader(atomic);
        Raw(psn, opcode, packet);
    }
};

enum class AtomicMode
{
    BASIC,
    REQUEST_LOSS,
    RESPONSE_LOSS,
    PENDING,
    DUPLICATES,
    EXHAUST,
    ERROR,
    BAD_RESULT,
    DEFAULT_RESULT,
    NAK_LOSS,
    CLOSE,
    RESPONDER_CLOSE,
    DISPOSE_PENDING,
    EXECUTION_DISPOSE,
    REQUEST_DISPOSE,
    RESPONSE_DISPOSE,
    ACK_DISPOSE,
    COMPLETION_DISPOSE,
    REENTRANT_SUBMIT,
    BACKPRESSURE,
    WRAP,
    WINDOW,
    INDEPENDENT,
    BIDIRECTIONAL,
    RESPONDER_CLOSE_LOSS
};

const char*
AtomicModeName(AtomicMode mode)
{
    static constexpr std::array<const char*, 25> names{"normal result",
                                                       "request loss",
                                                       "response loss",
                                                       "pending executor duplicates",
                                                       "duplicate requests and responses",
                                                       "retry exhaustion",
                                                       "execution error",
                                                       "invalid result length",
                                                       "default placeholder result",
                                                       "lost error NAK",
                                                       "requester close",
                                                       "responder close during execution",
                                                       "Dispose during execution",
                                                       "execution trace Dispose",
                                                       "request trace Dispose",
                                                       "response trace Dispose",
                                                       "acknowledgment trace Dispose",
                                                       "completion callback Dispose",
                                                       "response trace submission",
                                                       "device backpressure",
                                                       "PSN wrap",
                                                       "shared quota",
                                                       "independent QPs",
                                                       "bidirectional QP",
                                                       "responder close with first response lost"};
    return names[static_cast<size_t>(mode)];
}

class AtomicTransferTest : public TestCase
{
  public:
    AtomicTransferTest(bool fetch, AtomicMode mode)
        : TestCase(std::string(fetch ? "FAA " : "CAS ") + AtomicModeName(mode)),
          m_fetch(fetch),
          m_mode(mode)
    {
    }

  private:
    bool IsResponderClose() const
    {
        return m_mode == AtomicMode::RESPONDER_CLOSE || m_mode == AtomicMode::RESPONDER_CLOSE_LOSS;
    }

    bool IsAborted() const
    {
        return m_mode == AtomicMode::DISPOSE_PENDING || m_mode == AtomicMode::EXECUTION_DISPOSE ||
               m_mode == AtomicMode::REQUEST_DISPOSE || m_mode == AtomicMode::RESPONSE_DISPOSE ||
               m_mode == AtomicMode::ACK_DISPOSE;
    }

    void Dispose()
    {
        m_net->requester->Dispose();
        m_net->responder->Dispose();
    }

    bool Submit(Ptr<RoceTransportService> service, uint32_t qpn = 3, uint64_t id = 100)
    {
        return m_fetch ? service->FetchAdd(qpn, id, 0x1000, 0x1234, 0x1122334455667788ULL)
                       : service->CompareSwap(qpn,
                                              id,
                                              0x1000,
                                              0x1234,
                                              0xaabbccddeeff0011ULL,
                                              0x1122334455667788ULL);
    }

    void Execute(const RoceExecutionRequest& request, RoceTransportService::ExecutionDone done)
    {
        if (request.operation == RoceOperation::SEND || request.operation == RoceOperation::WRITE)
        {
            ++m_otherExecutions;
            done(RoceExecutionResult{});
            return;
        }
        ++m_executions;
        NS_TEST_ASSERT_MSG_EQ(
            static_cast<int>(request.operation),
            static_cast<int>(m_fetch ? RoceOperation::FETCH_ADD : RoceOperation::COMPARE_SWAP),
            "executor operation comes from Atomic opcode");
        NS_TEST_ASSERT_MSG_EQ(request.address, 0x1000u, "remote VA");
        NS_TEST_ASSERT_MSG_EQ(request.rkey, 0x1234u, "remote key");
        NS_TEST_ASSERT_MSG_EQ(request.bytes, 8u, "64-bit width independent of PMTU");
        NS_TEST_ASSERT_MSG_EQ(request.swapAdd, 0x1122334455667788ULL, "full 64-bit operand");
        NS_TEST_ASSERT_MSG_EQ(request.compare, (m_fetch ? 0 : 0xaabbccddeeff0011ULL), "compare");
        RoceExecutionResult result{m_mode != AtomicMode::ERROR && m_mode != AtomicMode::NAK_LOSS,
                                   m_mode == AtomicMode::DEFAULT_RESULT
                                       ? nullptr
                                       : Create<Packet>(m_original.data(), m_original.size())};
        if (m_mode == AtomicMode::BAD_RESULT)
        {
            result.data = Create<Packet>(7);
        }
        if (m_mode == AtomicMode::PENDING || m_mode == AtomicMode::RESPONDER_CLOSE ||
            m_mode == AtomicMode::RESPONDER_CLOSE_LOSS || m_mode == AtomicMode::DISPOSE_PENDING)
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

    void Complete(const RoceCompletion& completion)
    {
        if (completion.operation == RoceOperation::SEND)
        {
            ++m_otherCompletions;
            return;
        }
        m_completions.push_back(completion);
        const auto expected = IsAborted() ? RoceCompletionStatus::ABORTED
                              : (m_mode == AtomicMode::EXHAUST || m_mode == AtomicMode::NAK_LOSS)
                                  ? RoceCompletionStatus::RETRY_EXHAUSTED
                              : m_mode == AtomicMode::ERROR || m_mode == AtomicMode::BAD_RESULT
                                  ? RoceCompletionStatus::EXECUTION_ERROR
                                  : RoceCompletionStatus::SUCCESS;
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(completion.status),
                              static_cast<int>(expected),
                              "terminal status");
        NS_TEST_ASSERT_MSG_EQ(completion.bytes, 8u, "completion byte count");
        if (completion.status == RoceCompletionStatus::SUCCESS)
        {
            NS_TEST_ASSERT_MSG_EQ(bool(completion.data), true, "original value reference");
            if (completion.data)
            {
                std::array<uint8_t, 8> bytes{};
                NS_TEST_ASSERT_MSG_EQ(completion.data->GetSize(), 8u, "original value is 8 bytes");
                completion.data->CopyData(bytes.data(), bytes.size());
                const std::array<uint8_t, 8> zeros{};
                NS_TEST_ASSERT_MSG_EQ(
                    (bytes == (m_mode == AtomicMode::DEFAULT_RESULT ? zeros : m_original)),
                    true,
                    "exact executor result returned");
            }
        }
        if (m_mode == AtomicMode::COMPLETION_DISPOSE)
        {
            Dispose();
        }
    }

    void RequestFrame(Ptr<const Packet> frame)
    {
        auto packet = DecodeFrame(frame);
        if (!packet)
        {
            return;
        }
        RoceBthHeader bth;
        packet->RemoveHeader(bth);
        if (bth.GetOpcode() == 0x04 && m_mode == AtomicMode::WRAP)
        {
            NS_TEST_ASSERT_MSG_EQ(bth.GetPsn(), 0u, "Atomic reserves just one PSN across wrap");
        }
        if (bth.GetOpcode() != 0x13 && bth.GetOpcode() != 0x14)
        {
            return;
        }
        NS_TEST_ASSERT_MSG_EQ(bth.GetOpcode(), (m_fetch ? 0x14 : 0x13), "normative Atomic opcode");
        const uint32_t expectedPsn =
            m_mode == AtomicMode::INDEPENDENT && bth.GetDestinationQp() == 4 ? m_secondaryRequests++
                                                                             : m_initial;
        NS_TEST_ASSERT_MSG_EQ(bth.GetPsn(), expectedPsn, "request PSN belongs to its own QP");
        packet->RemoveAtEnd(4 + bth.GetPadCount());
        NS_TEST_ASSERT_MSG_EQ(packet->GetSize(), 28u, "AtomicETH and no request payload");
        ++m_requests;
        if (m_mode == AtomicMode::REQUEST_DISPOSE)
        {
            Dispose();
        }
    }

    void ResponseFrame(Ptr<const Packet> frame)
    {
        auto packet = DecodeFrame(frame);
        if (!packet)
        {
            return;
        }
        RoceBthHeader bth;
        packet->RemoveHeader(bth);
        if (bth.GetOpcode() == 0x11)
        {
            RoceAethHeader aeth;
            packet->RemoveHeader(aeth);
            if (aeth.GetSyndrome() == 0x63)
            {
                ++m_naks;
            }
        }
        if (bth.GetOpcode() != 0x12)
        {
            return;
        }
        const uint32_t expectedPsn =
            m_mode == AtomicMode::INDEPENDENT && bth.GetDestinationQp() == 4
                ? m_secondaryResponses++
                : m_initial;
        NS_TEST_ASSERT_MSG_EQ(bth.GetPsn(), expectedPsn, "response uses original request PSN");
        packet->RemoveAtEnd(4 + bth.GetPadCount());
        NS_TEST_ASSERT_MSG_EQ(packet->GetSize(), 12u, "AETH plus AtomicAckETH");
        RoceAethHeader aeth;
        packet->RemoveHeader(aeth);
        NS_TEST_ASSERT_MSG_EQ(aeth.GetSyndrome(), 0x1fu, "ACK with invalid credit");
        const uint32_t expectedMsn =
            m_mode == AtomicMode::INDEPENDENT && bth.GetDestinationQp() == 4 ? expectedPsn + 1 : 1;
        NS_TEST_ASSERT_MSG_EQ(aeth.GetMsn(),
                              expectedMsn,
                              "new successful Atomic advances MSN once");
        RoceAtomicAckEthHeader value;
        packet->RemoveHeader(value);
        NS_TEST_ASSERT_MSG_EQ(value.GetOriginalValue(),
                              (m_mode == AtomicMode::DEFAULT_RESULT ? 0 : 0x8192a3b4c5d6e7f8ULL),
                              "wire original value");
        ++m_responses;
        if (m_mode == AtomicMode::RESPONSE_DISPOSE)
        {
            Dispose();
        }
        if (m_mode == AtomicMode::REENTRANT_SUBMIT && !m_reentrant)
        {
            m_reentrant = true;
            NS_TEST_ASSERT_MSG_EQ(m_net->responder->Send(3, 200, Create<Packet>(1)),
                                  true,
                                  "response trace can submit reverse work");
        }
    }

    void ExecutionTrace(uint32_t, uint32_t)
    {
        if (m_mode == AtomicMode::EXECUTION_DISPOSE)
        {
            Dispose();
        }
    }

    void AckTrace(uint32_t, uint32_t)
    {
        if (m_mode == AtomicMode::ACK_DISPOSE)
        {
            Dispose();
        }
    }

    void DoRun() override
    {
        m_initial = m_mode == AtomicMode::WRAP ? 0xffffff : 0;
        m_net = std::make_unique<AtomicNetwork>(m_initial);
        auto requester = m_net->requester;
        auto responder = m_net->responder;
        responder->SetExecutor(MakeCallback(&AtomicTransferTest::Execute, this));
        requester->SetCompletionCallback(MakeCallback(&AtomicTransferTest::Complete, this));
        responder->TraceConnectWithoutContext(
            "ExecutionCompleted",
            MakeCallback(&AtomicTransferTest::ExecutionTrace, this));
        requester->TraceConnectWithoutContext("TransportAcknowledged",
                                              MakeCallback(&AtomicTransferTest::AckTrace, this));
        m_net->source->TraceConnectWithoutContext(
            "PhyTxBegin",
            MakeCallback(&AtomicTransferTest::RequestFrame, this));
        m_net->target->TraceConnectWithoutContext(
            "PhyTxBegin",
            MakeCallback(&AtomicTransferTest::ResponseFrame, this));
        m_net->fault->dropRequest = m_mode == AtomicMode::REQUEST_LOSS;
        m_net->fault->dropResponse =
            m_mode == AtomicMode::RESPONSE_LOSS || m_mode == AtomicMode::RESPONDER_CLOSE_LOSS;
        m_net->fault->dropAllResponses = m_mode == AtomicMode::EXHAUST;
        m_net->fault->duplicateRequest = m_net->fault->duplicateResponse =
            m_mode == AtomicMode::DUPLICATES;
        if (m_mode == AtomicMode::NAK_LOSS)
        {
            responder->SetDropNextAckPackets(1);
        }
        if (m_mode == AtomicMode::WINDOW)
        {
            requester->SetAttribute("SendWindow", UintegerValue(1));
        }
        if (m_mode == AtomicMode::REENTRANT_SUBMIT || m_mode == AtomicMode::BIDIRECTIONAL)
        {
            requester->SetExecutor(MakeCallback(&AtomicTransferTest::Execute, this));
            responder->SetCompletionCallback(MakeCallback(&AtomicTransferTest::Complete, this));
        }
        Ptr<RoceQueuePair> extraLocal, extraRemote;
        if (m_mode == AtomicMode::INDEPENDENT)
        {
            extraLocal = requester->CreateQueuePair(4, 4, Ipv4Address("10.6.0.2"));
            extraRemote = responder->CreateQueuePair(4, 4, Ipv4Address("10.6.0.1"));
        }
        if (m_mode == AtomicMode::BACKPRESSURE)
        {
            m_net->target->SetDataRate(DataRate("8Mbps"));
            requester->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(500)));
            m_net->target->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(100));
            m_net->target->EnqueueFrame(Create<Packet>(100));
            m_net->target->EnqueueFrame(Create<Packet>(100));
            Simulator::Schedule(MicroSeconds(50), [this]() {
                NS_TEST_ASSERT_MSG_EQ(m_executions,
                                      1u,
                                      "executor finished before queue becomes ready");
                NS_TEST_ASSERT_MSG_EQ(m_responses, 0u, "response waits for real device capacity");
                NS_TEST_ASSERT_MSG_EQ(m_net->remote->IsIdle(),
                                      false,
                                      "unsent result participates in drain");
            });
        }
        NS_TEST_ASSERT_MSG_EQ(requester->ReleaseClosedQueuePair(3),
                              false,
                              "open QP cannot be explicitly released");
        NS_TEST_ASSERT_MSG_EQ(Submit(requester), true, "public API admits Atomic");
        if (m_mode == AtomicMode::WRAP || m_mode == AtomicMode::WINDOW)
        {
            NS_TEST_ASSERT_MSG_EQ(requester->Send(3, 101, Create<Packet>(1)),
                                  true,
                                  "Write/Send window is independent from Read/Atomic");
        }
        if (m_mode == AtomicMode::WINDOW)
        {
            NS_TEST_ASSERT_MSG_EQ(Submit(requester, 3, 102), false, "Atomic shares Read quota");
            NS_TEST_ASSERT_MSG_EQ(requester->Read(3, 103, 0x1000, 0, 1),
                                  false,
                                  "Read shares Atomic quota");
            NS_TEST_ASSERT_MSG_EQ(requester->Send(3, 104, Create<Packet>(1)),
                                  false,
                                  "Send quota still applies");
            NS_TEST_ASSERT_MSG_EQ(requester->FetchAdd(3, 105, 0x1001, 0, 1),
                                  false,
                                  "unaligned new Atomic rejected");
        }
        if (m_mode == AtomicMode::INDEPENDENT)
        {
            NS_TEST_ASSERT_MSG_EQ(Submit(requester, 4, 102), true, "second QP");
        }
        if (m_mode == AtomicMode::BIDIRECTIONAL)
        {
            NS_TEST_ASSERT_MSG_EQ(Submit(responder), true, "reverse Atomic");
        }
        if (m_mode == AtomicMode::CLOSE)
        {
            requester->CloseQueuePair(3);
            NS_TEST_ASSERT_MSG_EQ(Submit(requester, 3, 102), false, "closed QP rejects new work");
        }
        if (m_mode == AtomicMode::PENDING || m_mode == AtomicMode::RESPONDER_CLOSE ||
            m_mode == AtomicMode::RESPONDER_CLOSE_LOSS || m_mode == AtomicMode::DISPOSE_PENDING)
        {
            Simulator::Schedule(MicroSeconds(1), [this]() {
                NS_TEST_ASSERT_MSG_EQ(m_responses, 0u, "no placeholder response during execution");
                if (m_mode != AtomicMode::DISPOSE_PENDING)
                {
                    m_net->DuplicateAtomic(m_initial, m_fetch ? 0x14 : 0x13);
                }
                if (m_mode == AtomicMode::RESPONDER_CLOSE ||
                    m_mode == AtomicMode::RESPONDER_CLOSE_LOSS)
                {
                    NS_TEST_ASSERT_MSG_EQ(m_net->responder->CloseQueuePair(3),
                                          true,
                                          "responder stops new admission");
                    NS_TEST_ASSERT_MSG_EQ(m_net->responder->ReleaseClosedQueuePair(3),
                                          false,
                                          "pending execution cannot be released");
                }
                if (m_mode == AtomicMode::DISPOSE_PENDING)
                {
                    Dispose();
                }
            });
        }
        if (IsResponderClose())
        {
            Simulator::Schedule(MicroSeconds(1250), [this]() {
                m_responsesBeforeLateReplay = m_responses;
                m_net->DuplicateAtomic(m_initial, m_fetch ? 0x14 : 0x13);
            });
            Simulator::Schedule(MicroSeconds(1300), [this]() {
                NS_TEST_ASSERT_MSG_EQ(m_completions.size(),
                                      1u,
                                      "accepted peer work completed before management release");
                NS_TEST_ASSERT_MSG_EQ(m_responses,
                                      m_responsesBeforeLateReplay + 1,
                                      "closed QP replays after the ordinary ACK lifetime");
                NS_TEST_ASSERT_MSG_EQ(m_net->requester->CloseQueuePair(3),
                                      true,
                                      "manager stops paired requester admission");
                NS_TEST_ASSERT_MSG_EQ(m_net->local->IsIdle(), true, "paired requester drained");
                NS_TEST_ASSERT_MSG_EQ(m_net->remote->IsIdle(), true, "paired responder drained");
                NS_TEST_ASSERT_MSG_EQ(m_net->responder->ReleaseClosedQueuePair(3),
                                      true,
                                      "manager explicitly releases the drained closed responder");
                NS_TEST_ASSERT_MSG_EQ(m_net->responder->ReleaseClosedQueuePair(3),
                                      false,
                                      "released QP is absent");
                NS_TEST_ASSERT_MSG_EQ(
                    bool(m_net->responder->CreateQueuePair(3, 3, Ipv4Address("10.6.0.1"))),
                    false,
                    "retired QPN is not reused");
                m_responsesAtRelease = m_responses;
                m_released = true;
            });
            Simulator::Schedule(MicroSeconds(1400), [this]() {
                m_net->DuplicateAtomic(m_initial, m_fetch ? 0x14 : 0x13);
            });
        }
        if (m_mode == AtomicMode::INDEPENDENT)
        {
            Simulator::Schedule(MicroSeconds(500), [this]() {
                m_net->requester->CloseQueuePair(3);
                m_net->responder->CloseQueuePair(3);
                NS_TEST_ASSERT_MSG_EQ(m_net->responder->ReleaseClosedQueuePair(3),
                                      true,
                                      "closed QP can release while another QP remains open");
            });
            Simulator::Schedule(MicroSeconds(600), [this]() {
                NS_TEST_ASSERT_MSG_EQ(Submit(m_net->requester, 4, 103),
                                      true,
                                      "independent QP admits work after peer connection release");
            });
        }
        Simulator::Stop(MilliSeconds(2));
        Simulator::Run();
        const uint32_t expected = m_mode == AtomicMode::INDEPENDENT     ? 3
                                  : m_mode == AtomicMode::BIDIRECTIONAL ? 2
                                                                        : 1;
        NS_TEST_ASSERT_MSG_EQ(m_executions,
                              (m_mode == AtomicMode::REQUEST_DISPOSE ? 0 : expected),
                              "one execution per admitted Atomic");
        NS_TEST_ASSERT_MSG_EQ(m_completions.size(), expected, "one completion per admitted Atomic");
        if (m_mode == AtomicMode::REQUEST_LOSS || m_mode == AtomicMode::RESPONSE_LOSS ||
            m_mode == AtomicMode::PENDING || m_mode == AtomicMode::RESPONDER_CLOSE ||
            m_mode == AtomicMode::RESPONDER_CLOSE_LOSS || m_mode == AtomicMode::EXHAUST)
        {
            NS_TEST_ASSERT_MSG_GT(m_requests, 1u, "wire retries observed");
        }
        if (m_mode == AtomicMode::BASIC || m_mode == AtomicMode::DEFAULT_RESULT ||
            m_mode == AtomicMode::BACKPRESSURE)
        {
            NS_TEST_ASSERT_MSG_EQ(m_requests, 1u, "one request regardless of PMTU");
            NS_TEST_ASSERT_MSG_EQ(m_responses, 1u, "one fixed response regardless of PMTU");
        }
        if (m_mode == AtomicMode::ERROR || m_mode == AtomicMode::BAD_RESULT ||
            m_mode == AtomicMode::NAK_LOSS)
        {
            NS_TEST_ASSERT_MSG_EQ(m_responses,
                                  0u,
                                  "execution error uses ordinary NAK, no AtomicAckETH");
        }
        if (m_mode == AtomicMode::NAK_LOSS)
        {
            NS_TEST_ASSERT_MSG_EQ(m_naks,
                                  0u,
                                  "failed Atomic duplicate cannot generate another NAK");
        }
        if (m_mode == AtomicMode::WRAP || m_mode == AtomicMode::WINDOW ||
            m_mode == AtomicMode::REENTRANT_SUBMIT)
        {
            NS_TEST_ASSERT_MSG_EQ(m_otherExecutions, 1u, "other work executes once");
            NS_TEST_ASSERT_MSG_EQ(m_otherCompletions, 1u, "other work completes once");
        }
        if (IsResponderClose())
        {
            NS_TEST_ASSERT_MSG_EQ(m_released, true, "explicit management release executed");
            NS_TEST_ASSERT_MSG_EQ(m_responses,
                                  m_responsesAtRelease,
                                  "retired QPN duplicate cannot produce another response");
            NS_TEST_ASSERT_MSG_GT_OR_EQ(
                m_responsesAtRelease,
                2u,
                "closed result survives beyond the ordinary ACK replay TTL");
        }
        NS_TEST_ASSERT_MSG_EQ(m_net->local->IsIdle(), true, "requester drains");
        NS_TEST_ASSERT_MSG_EQ(m_net->remote->IsIdle(),
                              true,
                              "responder retains only dormant result");
        if (extraLocal)
        {
            NS_TEST_ASSERT_MSG_EQ(extraLocal->IsIdle(), true, "independent requester drains");
            NS_TEST_ASSERT_MSG_EQ(extraRemote->IsIdle(), true, "independent responder drains");
        }
        Simulator::Destroy();
    }

    bool m_fetch, m_reentrant{false}, m_released{false};
    uint32_t m_responsesAtRelease{0}, m_responsesBeforeLateReplay{0};
    uint32_t m_secondaryRequests{0}, m_secondaryResponses{0};
    AtomicMode m_mode;
    uint32_t m_initial{0}, m_executions{0}, m_requests{0}, m_responses{0}, m_naks{0};
    uint32_t m_otherExecutions{0}, m_otherCompletions{0};
    std::unique_ptr<AtomicNetwork> m_net;
    std::vector<RoceCompletion> m_completions;
    const std::array<uint8_t, 8> m_original{0x81, 0x92, 0xa3, 0xb4, 0xc5, 0xd6, 0xe7, 0xf8};
};

class AtomicFifoTest : public TestCase
{
  public:
    AtomicFifoTest(uint32_t depth, bool fetch)
        : TestCase("Read-Atomic FIFO depth=" + std::to_string(depth) +
                   (fetch ? " first=FAA" : " first=CAS")),
          m_depth(depth),
          m_fetch(fetch)
    {
    }

  private:
    void Execute(const RoceExecutionRequest& request, RoceTransportService::ExecutionDone done)
    {
        if (request.operation == RoceOperation::READ)
        {
            ++m_reads;
            done(RoceExecutionResult{true, Create<Packet>(request.bytes)});
            return;
        }
        if (request.operation == RoceOperation::SEND)
        {
            ++m_sends;
            done(RoceExecutionResult{});
            return;
        }
        ++m_atomics;
        std::array<uint8_t, 8> data{};
        data.fill(m_atomics);
        done(RoceExecutionResult{true, Create<Packet>(data.data(), data.size())});
    }

    void Complete(const RoceCompletion& completion)
    {
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(completion.status),
                              static_cast<int>(RoceCompletionStatus::SUCCESS),
                              "FIFO work succeeds");
        m_completions.push_back(completion.workRequestId);
    }

    void Response(Ptr<const Packet> frame)
    {
        auto packet = DecodeFrame(frame);
        if (!packet)
        {
            return;
        }
        RoceBthHeader bth;
        packet->RemoveHeader(bth);
        if (bth.GetOpcode() >= 0x0d && bth.GetOpcode() <= 0x10)
        {
            ++m_readResponses;
            return;
        }
        if (bth.GetOpcode() != 0x12)
        {
            return;
        }
        RoceAethHeader aeth;
        packet->RemoveHeader(aeth);
        RoceAtomicAckEthHeader original;
        packet->RemoveHeader(original);
        const bool first = bth.GetPsn() == 0;
        NS_TEST_ASSERT_MSG_EQ(original.GetOriginalValue(),
                              (first ? 0x0101010101010101ULL : 0x0202020202020202ULL),
                              "retained original survives later target executions");
        if (first)
        {
            m_firstMsns.push_back(aeth.GetMsn());
        }
        else
        {
            NS_TEST_ASSERT_MSG_EQ(bth.GetPsn(), 5u, "Read reserves three response PSNs");
            NS_TEST_ASSERT_MSG_EQ(aeth.GetMsn(), 4u, "duplicate does not increment MSN");
            ++m_lastResponses;
        }
    }

    void RawRead(uint32_t psn = 2, uint32_t bytes = 9)
    {
        RoceRethHeader reth;
        reth.SetVirtualAddress(0x1000);
        reth.SetRkey(0);
        reth.SetDmaLength(bytes);
        auto packet = Create<Packet>();
        packet->AddHeader(reth);
        m_net->Raw(psn, 0x0c, packet);
    }

    void DoRun() override
    {
        m_net = std::make_unique<AtomicNetwork>(0, m_depth);
        m_net->responder->SetExecutor(MakeCallback(&AtomicFifoTest::Execute, this));
        m_net->requester->SetCompletionCallback(MakeCallback(&AtomicFifoTest::Complete, this));
        m_net->target->TraceConnectWithoutContext("PhyTxBegin",
                                                  MakeCallback(&AtomicFifoTest::Response, this));
        const auto submit = [this](bool fetch, uint64_t id) {
            return fetch ? m_net->requester->FetchAdd(3, id, 0x1000, 0, 1)
                         : m_net->requester->CompareSwap(3, id, 0x1000, 0, 1, 2);
        };
        NS_TEST_ASSERT_MSG_EQ(submit(m_fetch, 101), true, "first Atomic");
        Simulator::Schedule(MicroSeconds(5),
                            [this]() { m_net->DuplicateAtomic(0, m_fetch ? 0x14 : 0x13); });
        Simulator::Schedule(MicroSeconds(6),
                            [this]() { m_net->DuplicateAtomic(0, m_fetch ? 0x13 : 0x14); });
        Simulator::Schedule(MicroSeconds(7),
                            [this]() { m_net->DuplicateAtomic(100, m_fetch ? 0x14 : 0x13); });
        Simulator::Schedule(MicroSeconds(8), [this]() { m_net->Raw(1, 0x13, Create<Packet>()); });
        Simulator::Schedule(MicroSeconds(10), [this]() {
            NS_TEST_ASSERT_MSG_EQ(m_net->requester->Send(3, 102, Create<Packet>(1)),
                                  true,
                                  "Send does not retire result");
        });
        Simulator::Schedule(MicroSeconds(15),
                            [this]() { m_net->DuplicateAtomic(0, m_fetch ? 0x14 : 0x13); });
        Simulator::Schedule(MicroSeconds(20), [this]() {
            NS_TEST_ASSERT_MSG_EQ(m_net->requester->Read(3, 103, 0x1000, 0, 9),
                                  true,
                                  "Read enters same FIFO");
        });
        Simulator::Schedule(MicroSeconds(25), [this]() {
            m_net->DuplicateAtomic(0, m_fetch ? 0x14 : 0x13);
            RawRead();
        });
        Simulator::Schedule(MicroSeconds(30), [this, submit]() {
            NS_TEST_ASSERT_MSG_EQ(submit(!m_fetch, 104), true, "next Atomic enters same FIFO");
        });
        Simulator::Schedule(MicroSeconds(35), [this]() {
            m_net->DuplicateAtomic(0, m_fetch ? 0x14 : 0x13);
            RawRead();
            m_net->DuplicateAtomic(5, m_fetch ? 0x13 : 0x14);
        });
        Simulator::Schedule(MicroSeconds(40), [this]() { RawRead(6, 0x2000000); });
        Simulator::Schedule(MicroSeconds(45),
                            [this]() { m_net->DuplicateAtomic(5, m_fetch ? 0x13 : 0x14); });
        Simulator::Stop(MilliSeconds(2));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_atomics, 2u, "only original Atomics execute");
        NS_TEST_ASSERT_MSG_EQ(m_reads, 1u, "Read duplicates reuse original operation");
        NS_TEST_ASSERT_MSG_EQ(m_sends, 1u, "one Send executes");
        const std::vector<uint64_t> expected{101, 102, 103, 104};
        NS_TEST_ASSERT_MSG_EQ((m_completions == expected), true, "duplicates never complete again");
        const std::vector<uint32_t> expectedMsns =
            m_depth == 1 ? std::vector<uint32_t>{1, 1, 2} : std::vector<uint32_t>{1, 1, 2, 3};
        NS_TEST_ASSERT_MSG_EQ(
            (m_firstMsns == expectedMsns),
            true,
            "Atomic retained for N subsequent new Read/Atomic; replay uses current MSN");
        NS_TEST_ASSERT_MSG_EQ(m_lastResponses,
                              3u,
                              "invalid requests and duplicates do not retire latest result");
        NS_TEST_ASSERT_MSG_EQ(m_readResponses,
                              (m_depth == 1 ? 6u : 9u),
                              "Read and Atomic share exactly the negotiated FIFO depth");
        NS_TEST_ASSERT_MSG_EQ(m_net->local->IsIdle(), true, "requester drains");
        NS_TEST_ASSERT_MSG_EQ(m_net->remote->IsIdle(), true, "responder drains");
        Simulator::Destroy();
    }

    uint32_t m_depth;
    bool m_fetch;
    uint32_t m_atomics{0}, m_reads{0}, m_sends{0}, m_lastResponses{0}, m_readResponses{0};
    std::vector<uint32_t> m_firstMsns;
    std::vector<uint64_t> m_completions;
    std::unique_ptr<AtomicNetwork> m_net;
};

class AtomicPipelineTest : public TestCase
{
  public:
    explicit AtomicPipelineTest(bool atomicFirst)
        : TestCase(atomicFirst ? "Atomic gap before Send and Read and reentrant completion"
                               : "Read gap before Send and Atomic and reentrant completion"),
          m_atomicFirst(atomicFirst)
    {
    }

  private:
    void Execute(const RoceExecutionRequest& request, RoceTransportService::ExecutionDone done)
    {
        m_executionOrder.push_back(request.operation);
        done(RoceExecutionResult{
            true,
            request.operation == RoceOperation::SEND ? nullptr : Create<Packet>(request.bytes)});
    }

    void Complete(const RoceCompletion& completion)
    {
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(completion.status),
                              static_cast<int>(RoceCompletionStatus::SUCCESS),
                              "mixed work succeeds");
        m_completions.push_back(completion.workRequestId);
        if (completion.workRequestId == 102)
        {
            NS_TEST_ASSERT_MSG_EQ(m_net->requester->Send(3, 104, Create<Packet>(1)),
                                  true,
                                  "completion can replace a deque entry with new work");
        }
    }

    void DoRun() override
    {
        m_net = std::make_unique<AtomicNetwork>(0, 2);
        m_net->fault->dropResponse = m_atomicFirst;
        m_net->fault->readPsn = m_atomicFirst ? -1 : 1;
        m_net->responder->SetExecutor(MakeCallback(&AtomicPipelineTest::Execute, this));
        m_net->requester->SetCompletionCallback(MakeCallback(&AtomicPipelineTest::Complete, this));
        const auto submit = [this](bool atomic, uint64_t id) {
            return atomic ? m_net->requester->FetchAdd(3, id, 0x1000, 0, 1)
                          : m_net->requester->Read(3, id, 0x1000, 0, 9);
        };
        NS_TEST_ASSERT_MSG_EQ(submit(m_atomicFirst, 101), true, "first result operation");
        NS_TEST_ASSERT_MSG_EQ(m_net->requester->Send(3, 102, Create<Packet>(1)),
                              true,
                              "intervening Send");
        NS_TEST_ASSERT_MSG_EQ(submit(!m_atomicFirst, 103),
                              true,
                              "second result operation shares depth two");
        Simulator::Schedule(MicroSeconds(5), [this]() {
            NS_TEST_ASSERT_MSG_EQ(m_executionOrder.size(),
                                  3u,
                                  "all original operations execute before retry");
            NS_TEST_ASSERT_MSG_EQ(m_completions.size(),
                                  0u,
                                  "later ACK/response cannot skip missing explicit response");
        });
        Simulator::Stop(MilliSeconds(2));
        Simulator::Run();
        const std::vector<uint64_t> expected{101, 102, 103, 104};
        NS_TEST_ASSERT_MSG_EQ((m_completions == expected),
                              true,
                              "contiguous completion survives replacement callback");
        const std::vector<RoceOperation> operations{
            m_atomicFirst ? RoceOperation::FETCH_ADD : RoceOperation::READ,
            RoceOperation::SEND,
            m_atomicFirst ? RoceOperation::READ : RoceOperation::FETCH_ADD,
            RoceOperation::SEND};
        NS_TEST_ASSERT_MSG_EQ((m_executionOrder == operations),
                              true,
                              "FIFO execution and no replay reexecution");
        NS_TEST_ASSERT_MSG_EQ(m_net->local->IsIdle(), true, "requester drains");
        NS_TEST_ASSERT_MSG_EQ(m_net->remote->IsIdle(), true, "responder drains");
        Simulator::Destroy();
    }

    bool m_atomicFirst;
    std::unique_ptr<AtomicNetwork> m_net;
    std::vector<RoceOperation> m_executionOrder;
    std::vector<uint64_t> m_completions;
};

class AtomicSuite : public TestSuite
{
  public:
    AtomicSuite()
        : TestSuite("roce-atomic-replay", Type::UNIT)
    {
        AddTestCase(new AtomicCodecTest(), TestCase::Duration::QUICK);
        for (uint32_t depth : {1u, 2u})
        {
            AddTestCase(new AtomicFifoTest(depth, false), TestCase::Duration::QUICK);
            AddTestCase(new AtomicFifoTest(depth, true), TestCase::Duration::QUICK);
        }
        AddTestCase(new AtomicPipelineTest(true), TestCase::Duration::QUICK);
        AddTestCase(new AtomicPipelineTest(false), TestCase::Duration::QUICK);
        for (bool fetch : {false, true})
        {
            for (auto mode : {AtomicMode::BASIC,
                              AtomicMode::REQUEST_LOSS,
                              AtomicMode::RESPONSE_LOSS,
                              AtomicMode::PENDING,
                              AtomicMode::DUPLICATES,
                              AtomicMode::EXHAUST,
                              AtomicMode::ERROR,
                              AtomicMode::BAD_RESULT,
                              AtomicMode::DEFAULT_RESULT,
                              AtomicMode::NAK_LOSS,
                              AtomicMode::CLOSE,
                              AtomicMode::RESPONDER_CLOSE,
                              AtomicMode::DISPOSE_PENDING,
                              AtomicMode::EXECUTION_DISPOSE,
                              AtomicMode::REQUEST_DISPOSE,
                              AtomicMode::RESPONSE_DISPOSE,
                              AtomicMode::ACK_DISPOSE,
                              AtomicMode::COMPLETION_DISPOSE,
                              AtomicMode::REENTRANT_SUBMIT,
                              AtomicMode::BACKPRESSURE,
                              AtomicMode::WRAP,
                              AtomicMode::WINDOW,
                              AtomicMode::INDEPENDENT,
                              AtomicMode::BIDIRECTIONAL})
            {
                AddTestCase(new AtomicTransferTest(fetch, mode), TestCase::Duration::QUICK);
            }
        }
        AddTestCase(new AtomicTransferTest(false, AtomicMode::RESPONDER_CLOSE_LOSS),
                    TestCase::Duration::QUICK);
        AddTestCase(new AtomicTransferTest(true, AtomicMode::RESPONDER_CLOSE_LOSS),
                    TestCase::Duration::QUICK);
    }
} g_atomicSuite;
} // namespace
