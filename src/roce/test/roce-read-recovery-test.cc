// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/boolean.h"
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
enum class ReadMode
{
    BASIC,
    REQUEST_LOSS,
    FIRST_LOSS,
    MIDDLE_LOSS,
    LAST_LOSS,
    DUPLICATE,
    PENDING,
    WRAP,
    PIPELINE,
    BACKPRESSURE,
    EXHAUST,
    ERROR,
    BAD_RESULT,
    CLOSE,
    DISPOSE,
    MULTI,
    RETIRE,
    RETAIN,
    INVALID_RETRY,
    DISPOSE_TRACE,
    DEFAULT_RESULT,
    WINDOW,
    NAK_LOSS,
    REQUEST_TRACE_DISPOSE,
    RESPONSE_TRACE_DISPOSE,
    RESPONDER_CLOSE,
    INDEPENDENT,
    COMPLETION_DISPOSE,
    ACK_TRACE_DISPOSE,
    INVALID_RETIRE,
    PIPELINE_GAP,
    PREFIX_REPLAY,
    MULTI_GAP,
    REENTRANT_SUBMIT,
    ACK_REPLAY_ORDER,
    FUTURE_REPLAY,
    MULTI_GAP_COMPLETION,
    ACK_REPLAY_TTL,
    OLD_FIRST_MSN,
    MIDDLE_SUBSET,
    OLD_FIRST_PIPELINE
};

class ReadFaultLink : public UbLink
{
  public:
    bool dropRequest{false}, dropped{false}, dropAllResponses{false}, duplicate{false};
    int64_t responsePsn{-1};
    bool oldFirstMsn{false};

    bool TransmitPacket(Ptr<Packet> frame, Ptr<NetDevice> source, Time txTime) override
    {
        auto packet = frame->Copy();
        EthernetHeader eth(false);
        EthernetTrailer trailer;
        packet->RemoveHeader(eth);
        packet->RemoveTrailer(trailer);
        Ipv4Header ip;
        UdpHeader udp;
        if (DecodeRoceDatagram(packet, ip, udp))
        {
            RoceBthHeader bth;
            packet->RemoveHeader(bth);
            const bool response = bth.GetOpcode() >= 0x0d && bth.GetOpcode() <= 0x10;
            if (oldFirstMsn && bth.GetOpcode() == RoceBthHeader::RC_RDMA_READ_RESPONSE_FIRST)
            {
                // C9-148 permits First to precede the MSN increment required in Last.
                RoceAethHeader aeth;
                packet->RemoveHeader(aeth);
                aeth.SetMsn((aeth.GetMsn() - 1) & 0xffffff);
                packet->AddHeader(aeth);
                packet->AddHeader(bth);
                packet->AddHeader(udp);
                ip.EnableChecksum();
                packet->AddHeader(ip);
                packet->AddHeader(eth);
                packet->AddTrailer(trailer);
                frame = packet;
            }
            if (dropAllResponses && response)
            {
                return true;
            }
            if (!dropped && ((dropRequest && bth.GetOpcode() == 0x0c) ||
                             (response && bth.GetPsn() == responsePsn)))
            {
                dropped = true;
                return true;
            }
            if (duplicate && response)
            {
                UbLink::TransmitPacket(frame->Copy(), source, txTime);
            }
        }
        return UbLink::TransmitPacket(frame, source, txTime);
    }
};

class RoceReadTest : public TestCase
{
  public:
    explicit RoceReadTest(uint32_t bytes, ReadMode mode = ReadMode::BASIC, bool dcqcn = false)
        : TestCase("Read bytes=" + std::to_string(bytes) +
                   " mode=" + std::to_string(static_cast<int>(mode)) + (dcqcn ? " DCQCN" : "")),
          m_bytes(bytes),
          m_mode(mode),
          m_dcqcn(dcqcn)
    {
    }

  private:
    bool IsMultiGap() const
    {
        return m_mode == ReadMode::MULTI_GAP || m_mode == ReadMode::MULTI_GAP_COMPLETION;
    }

    bool IsAckReplay() const
    {
        return m_mode == ReadMode::ACK_REPLAY_ORDER || m_mode == ReadMode::ACK_REPLAY_TTL;
    }

    bool IsPipeline() const
    {
        return m_mode == ReadMode::PIPELINE || m_mode == ReadMode::PIPELINE_GAP ||
               m_mode == ReadMode::PREFIX_REPLAY || m_mode == ReadMode::OLD_FIRST_PIPELINE;
    }

    void Execute(const RoceExecutionRequest& request, RoceTransportService::ExecutionDone done)
    {
        if (m_mode == ReadMode::FUTURE_REPLAY && request.bytes != m_bytes)
        {
            return; // Keep the large reservation pending without generating millions of packets.
        }
        m_executionOrder.push_back(request.operation);
        if (request.operation != RoceOperation::READ)
        {
            done(RoceExecutionResult{});
            return;
        }
        ++m_executions;
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(request.operation),
                              static_cast<int>(RoceOperation::READ),
                              "Read executor operation");
        NS_TEST_ASSERT_MSG_EQ(request.address, 0x10000u, "Read address from RETH");
        NS_TEST_ASSERT_MSG_EQ(request.rkey, 0x1234u, "Read rkey from RETH");
        NS_TEST_ASSERT_MSG_EQ(request.bytes, m_bytes, "executor sees original Read length");
        RoceExecutionResult result{m_mode != ReadMode::ERROR && m_mode != ReadMode::NAK_LOSS,
                                   m_mode == ReadMode::DEFAULT_RESULT
                                       ? nullptr
                                       : Create<Packet>(m_payload.data(), m_bytes)};
        if (m_mode == ReadMode::BAD_RESULT)
        {
            result.data = Create<Packet>(m_bytes + 1);
        }
        if (m_mode == ReadMode::PENDING || m_mode == ReadMode::DISPOSE ||
            m_mode == ReadMode::RESPONDER_CLOSE)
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
        m_completions.push_back(completion);
        if (m_mode == ReadMode::MULTI_GAP_COMPLETION && completion.workRequestId == 5002)
        {
            NS_TEST_ASSERT_MSG_EQ(m_requester->Send(3, 5004, Create<Packet>(1)),
                                  true,
                                  "completion may replace a completed Send with later work");
        }
        if (completion.operation != RoceOperation::READ)
        {
            return;
        }
        if (m_mode == ReadMode::EXHAUST || m_mode == ReadMode::ERROR ||
            m_mode == ReadMode::NAK_LOSS || m_mode == ReadMode::BAD_RESULT ||
            m_mode == ReadMode::DISPOSE || m_mode == ReadMode::DISPOSE_TRACE ||
            m_mode == ReadMode::REQUEST_TRACE_DISPOSE ||
            m_mode == ReadMode::RESPONSE_TRACE_DISPOSE || m_mode == ReadMode::ACK_TRACE_DISPOSE)
        {
            return;
        }
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(completion.operation),
                              static_cast<int>(RoceOperation::READ),
                              "Read completion operation");
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(completion.status),
                              static_cast<int>(RoceCompletionStatus::SUCCESS),
                              "Read succeeds");
        NS_TEST_ASSERT_MSG_EQ(completion.bytes, m_bytes, "complete Read byte count");
        NS_TEST_ASSERT_MSG_EQ(bool(completion.data), true, "Read returns a data reference");
        if (completion.data)
        {
            std::vector<uint8_t> data(completion.data->GetSize());
            completion.data->CopyData(data.data(), data.size());
            const auto expected =
                m_mode == ReadMode::DEFAULT_RESULT ? std::vector<uint8_t>(m_bytes) : m_payload;
            NS_TEST_ASSERT_MSG_EQ((data == expected),
                                  true,
                                  "all returned bytes match the executor");
        }
        if (m_mode == ReadMode::COMPLETION_DISPOSE)
        {
            m_requester->Dispose();
            m_responder->Dispose();
        }
    }

    void RawDatagram(uint32_t psn, uint8_t opcode, Ptr<Packet> packet)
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
        ip.SetSource(Ipv4Address("10.5.0.1"));
        ip.SetDestination(Ipv4Address("10.5.0.2"));
        ip.SetProtocol(17);
        ip.SetTtl(64);
        if (m_dcqcn && m_mode == ReadMode::INVALID_RETRY)
        {
            ip.SetTos(3);
        }
        ip.SetPayloadSize(packet->GetSize());
        ip.EnableChecksum();
        packet->AddHeader(ip);
        m_source->Send(packet, m_left->GetAddress(), 0x0800);
    }

    void RawRequest(uint32_t psn, uint64_t address, uint32_t bytes, uint32_t rkey = 0x1234)
    {
        auto packet = Create<Packet>();
        RoceRethHeader reth;
        reth.SetVirtualAddress(address);
        reth.SetRkey(rkey);
        reth.SetDmaLength(bytes);
        packet->AddHeader(reth);
        RawDatagram(psn, 0x0c, packet);
    }

    uint32_t ResponseSegment(uint32_t psn) const
    {
        const uint32_t count = m_bytes == 0 ? 1 : 1 + (m_bytes - 1) / m_mtu;
        if (IsMultiGap() && psn >= count + 1)
        {
            return psn - count - 1;
        }
        return ((psn - m_firstPsn) & 0xffffff) % count;
    }

    void Dropped(Ptr<const Packet> packet)
    {
        auto copy = packet->Copy();
        Ipv4Header ip;
        UdpHeader udp;
        if (!DecodeRoceDatagram(copy, ip, udp))
        {
            return;
        }
        RoceBthHeader bth;
        copy->RemoveHeader(bth);
        if (bth.GetOpcode() == 0x0c)
        {
            ++m_invalidRequests;
        }
    }

    void ExecutionTrace(uint32_t, uint32_t)
    {
        if (m_mode == ReadMode::DISPOSE_TRACE)
        {
            m_requester->Dispose();
            m_responder->Dispose();
        }
    }

    void Acknowledged(uint32_t, uint32_t)
    {
        if (m_mode == ReadMode::ACK_TRACE_DISPOSE)
        {
            m_requester->Dispose();
            m_responder->Dispose();
        }
    }

    void RequestFrame(Ptr<const Packet> frame)
    {
        auto packet = Decode(frame);
        RoceBthHeader bth;
        packet->RemoveHeader(bth);
        if (bth.GetOpcode() >= 0x06 && bth.GetOpcode() <= 0x0a)
        {
            ++m_writeFrames;
        }
        if (bth.GetOpcode() != 0x0c)
        {
            return;
        }
        const uint32_t segment = ResponseSegment(bth.GetPsn());
        packet->RemoveAtEnd(4 + bth.GetPadCount());
        NS_TEST_ASSERT_MSG_EQ(packet->GetSize(), 16u, "one RETH and no request payload");
        RoceRethHeader reth;
        packet->RemoveHeader(reth);
        const bool injectedInvalid =
            (m_mode == ReadMode::INVALID_RETRY &&
             (reth.GetVirtualAddress() == 0xdead || reth.GetRkey() != 0x1234 ||
              reth.GetDmaLength() != m_bytes - segment * m_mtu)) ||
            (m_mode == ReadMode::INVALID_RETIRE && reth.GetDmaLength() == 0x800000 * m_mtu) ||
            (m_mode == ReadMode::FUTURE_REPLAY && reth.GetDmaLength() == 0x7fffff * m_mtu);
        if (!injectedInvalid)
        {
            NS_TEST_ASSERT_MSG_EQ(reth.GetVirtualAddress(),
                                  uint64_t(0x10000 + segment * m_mtu),
                                  "retry advances original address by missing offset");
            NS_TEST_ASSERT_MSG_EQ(reth.GetDmaLength(),
                                  (m_mode == ReadMode::MIDDLE_SUBSET && m_requests == 1
                                       ? m_mtu
                                       : m_bytes - segment * m_mtu),
                                  "retry requests an original packet range");
        }
        m_requestPsns.push_back(bth.GetPsn());
        ++m_requests;
        if (m_mode == ReadMode::REQUEST_TRACE_DISPOSE)
        {
            m_requester->Dispose();
            m_responder->Dispose();
        }
    }

    void ResponseFrame(Ptr<const Packet> frame)
    {
        auto packet = Decode(frame);
        RoceBthHeader bth;
        packet->RemoveHeader(bth);
        packet->RemoveAtEnd(4 + bth.GetPadCount());
        if (bth.GetOpcode() == RoceBthHeader::CNP)
        {
            ++m_cnpFrames;
        }
        if (m_mode == ReadMode::PIPELINE_GAP && bth.GetOpcode() == 0x11 && bth.GetPsn() == 4 &&
            m_completions.size() == 1)
        {
            m_laterAckBeforeRead = true;
        }
        if (IsAckReplay() && bth.GetOpcode() == 0x11)
        {
            ++m_ackFrames;
            if (Simulator::Now() >= MicroSeconds(m_mode == ReadMode::ACK_REPLAY_TTL ? 1 : 5))
            {
                NS_TEST_ASSERT_MSG_EQ(m_responses,
                                      20u,
                                      "duplicate Send ACK follows Read replay Last");
            }
        }
        if (bth.GetOpcode() < 0x0d || bth.GetOpcode() > 0x10)
        {
            return;
        }
        const uint32_t count = m_bytes == 0 ? 1 : 1 + (m_bytes - 1) / m_mtu;
        const uint32_t segment = ResponseSegment(bth.GetPsn());
        const uint32_t expectedOpcode = count == 1             ? 0x10
                                        : segment == 0         ? 0x0d
                                        : segment + 1 == count ? 0x0f
                                                               : 0x0e;
        NS_TEST_ASSERT_MSG_EQ(bth.GetOpcode(),
                              expectedOpcode,
                              "retry preserves original response opcode at each PSN");
        if (segment == 0 || segment + 1 == count)
        {
            RoceAethHeader aeth;
            packet->RemoveHeader(aeth);
            NS_TEST_ASSERT_MSG_EQ(aeth.GetSyndrome(), 0x1fu, "successful AETH on First/Last/Only");
            if (m_mode == ReadMode::RETAIN)
            {
                NS_TEST_ASSERT_MSG_EQ(aeth.GetMsn(),
                                      (m_responses < count ? 1u : 2u),
                                      "AETH uses current MSN before and after later Send");
            }
        }
        const uint32_t length = m_bytes == 0 ? 0 : std::min(m_mtu, m_bytes - segment * m_mtu);
        NS_TEST_ASSERT_MSG_EQ(packet->GetSize(), length, "Read response payload length");
        if (IsPipeline() && segment == 0)
        {
            m_firstResponseAfterPriorExecution =
                m_executionOrder.size() >= 2 && m_executionOrder[0] == RoceOperation::WRITE;
            if (m_mode == ReadMode::PREFIX_REPLAY)
            {
                m_implicitAckDuringReplay = m_writeFrames > 10 && m_writeFrames < 20;
            }
        }
        ++m_responses;
        if (IsAckReplay() && m_responses == (m_mode == ReadMode::ACK_REPLAY_TTL ? 11u : 18u))
        {
            RawDatagram(10, 0x04, Create<Packet>(1));
        }
        if (m_mode == ReadMode::REENTRANT_SUBMIT && !m_reverseSubmitted)
        {
            m_reverseSubmitted = true;
            NS_TEST_ASSERT_MSG_EQ(m_responder->Send(3, 5002, Create<Packet>(1)),
                                  true,
                                  "synchronous response trace can submit reverse work");
        }
        if (m_mode == ReadMode::RESPONSE_TRACE_DISPOSE)
        {
            m_requester->Dispose();
            m_responder->Dispose();
        }
    }

    Ptr<Packet> Decode(Ptr<const Packet> frame)
    {
        auto packet = frame->Copy();
        EthernetHeader ethernet(false);
        packet->RemoveHeader(ethernet);
        EthernetTrailer trailer;
        packet->RemoveTrailer(trailer);
        Ipv4Header ip;
        UdpHeader udp;
        DecodeRoceDatagram(packet, ip, udp);
        return packet;
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto sourceNode = CreateObject<Node>();
        auto targetNode = CreateObject<Node>();
        auto switchNode = CreateObject<Node>();
        auto source =
            helper.AddPort(sourceNode, Mac48Address("00:00:00:00:50:01"), DataRate("8Gbps"));
        auto left =
            helper.AddPort(switchNode, Mac48Address("00:00:00:00:50:02"), DataRate("8Gbps"));
        auto right =
            helper.AddPort(switchNode, Mac48Address("00:00:00:00:50:03"), DataRate("8Gbps"));
        auto target =
            helper.AddPort(targetNode, Mac48Address("00:00:00:00:50:04"), DataRate("8Gbps"));
        auto fault = CreateObject<ReadFaultLink>();
        fault->SetAttribute("Delay", TimeValue(NanoSeconds(1)));
        target->Attach(fault);
        right->Attach(fault);
        helper.Connect(source, left, NanoSeconds(1));
        fault->dropRequest = m_mode == ReadMode::REQUEST_LOSS;
        fault->responsePsn = IsMultiGap()                       ? 1
                             : m_mode == ReadMode::FIRST_LOSS   ? 0
                             : m_mode == ReadMode::PIPELINE_GAP ? 2
                             : m_mode == ReadMode::MIDDLE_LOSS || m_mode == ReadMode::INVALID_RETRY
                                 ? 1
                             : m_mode == ReadMode::LAST_LOSS || m_mode == ReadMode::WRAP
                                 ? (m_mode == ReadMode::WRAP ? 0 : 2)
                                 : -1;
        fault->dropAllResponses = m_mode == ReadMode::EXHAUST;
        fault->duplicate = m_mode == ReadMode::DUPLICATE;
        fault->oldFirstMsn =
            m_mode == ReadMode::OLD_FIRST_MSN || m_mode == ReadMode::OLD_FIRST_PIPELINE;
        auto sw = helper.InstallSwitch(switchNode);
        if (IsAckReplay())
        {
            source->SetDataRate(DataRate("64Gbps"));
            left->SetDataRate(DataRate("64Gbps"));
            right->SetDataRate(DataRate("64Gbps"));
            sw->SetAttribute("InPortProcessingDelay", TimeValue(NanoSeconds(0)));
        }
        sw->AddRoute(Ipv4Address("10.5.0.1"),
                     left,
                     Mac48Address::ConvertFrom(source->GetAddress()));
        sw->AddRoute(Ipv4Address("10.5.0.2"),
                     right,
                     Mac48Address::ConvertFrom(target->GetAddress()));
        auto requester = helper.InstallEndpoint(sourceNode,
                                                source,
                                                Ipv4Address("10.5.0.1"),
                                                Mac48Address::ConvertFrom(left->GetAddress()));
        auto responder = helper.InstallEndpoint(targetNode,
                                                target,
                                                Ipv4Address("10.5.0.2"),
                                                Mac48Address::ConvertFrom(right->GetAddress()));
        m_requester = requester;
        m_responder = responder;
        if (m_dcqcn)
        {
            responder->SetAttribute("DcqcnEnabled", BooleanValue(true));
            responder->SetAttribute("InitialRate", DataRateValue(DataRate("4Gbps")));
        }
        m_source = source;
        m_left = left;
        m_mtu = m_mode == ReadMode::BASIC ? 4096
                : m_mode == ReadMode::OLD_FIRST_MSN || m_mode == ReadMode::OLD_FIRST_PIPELINE ||
                        m_mode == ReadMode::MIDDLE_SUBSET
                    ? 256
                    : 4;
        requester->SetAttribute("PathMtu", UintegerValue(m_mtu));
        responder->SetAttribute("PathMtu", UintegerValue(m_mtu));
        requester->SetAttribute(
            "RetryTimeout",
            TimeValue(m_mode == ReadMode::BASIC ? MilliSeconds(10) : MicroSeconds(10)));
        m_firstPsn = m_mode == ReadMode::WRAP            ? 0xfffffe
                     : m_mode == ReadMode::PREFIX_REPLAY ? 10
                     : IsPipeline()                      ? 1
                                                         : 0;
        const uint32_t initial = IsPipeline() ? 0 : m_firstPsn;
        auto requesterQp = requester->CreateQueuePair(3, Ipv4Address("10.5.0.2"), initial);
        auto responderQp = responder->CreateQueuePair(3, Ipv4Address("10.5.0.1"), 0, initial);
        if (m_mode == ReadMode::MULTI || IsMultiGap())
        {
            requester->SetAttribute("MaxReadOutstanding", UintegerValue(2));
            responder->SetAttribute("MaxReadOutstanding", UintegerValue(2));
        }
        if (m_mode == ReadMode::WINDOW)
        {
            requester->SetAttribute("SendWindow", UintegerValue(1));
        }
        if (m_mode == ReadMode::REENTRANT_SUBMIT)
        {
            requester->SetAttribute("MaxRetries", UintegerValue(0));
            requester->SetExecutor(MakeCallback(&RoceReadTest::Execute, this));
            responder->SetCompletionCallback(MakeCallback(&RoceReadTest::Complete, this));
        }
        if (m_mode == ReadMode::NAK_LOSS)
        {
            responder->SetDropNextAckPackets(1);
        }
        if (m_mode == ReadMode::ACK_REPLAY_TTL)
        {
            responder->SetAttribute("AckReplayTimeout", TimeValue(NanoSeconds(500)));
        }
        if (m_mode == ReadMode::FUTURE_REPLAY)
        {
            responder->SetAttribute("MaxReadOutstanding", UintegerValue(2));
        }
        Ptr<RoceQueuePair> extraRequester, extraResponder;
        if (m_mode == ReadMode::INDEPENDENT)
        {
            extraRequester = requester->CreateQueuePair(4, 4, Ipv4Address("10.5.0.2"));
            extraResponder = responder->CreateQueuePair(4, 4, Ipv4Address("10.5.0.1"));
            requester->SetExecutor(MakeCallback(&RoceReadTest::Execute, this));
            responder->SetCompletionCallback(MakeCallback(&RoceReadTest::Complete, this));
        }
        if (m_mode == ReadMode::BACKPRESSURE || IsAckReplay())
        {
            target->GetEgressQueue()->SetAttribute("MaxEgressBytes",
                                                   UintegerValue(IsAckReplay() ? 130 : 100));
        }
        if (IsPipeline())
        {
            responder->SetAttribute("ExecutionDelay", TimeValue(MicroSeconds(1)));
            responder->SetDropNextAckPackets(1);
        }
        if (m_mode == ReadMode::PREFIX_REPLAY)
        {
            source->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(100));
            requester->SetAttribute("RetryTimeout", TimeValue(NanoSeconds(400)));
            responder->SetAttribute("ExecutionDelay", TimeValue(NanoSeconds(150)));
        }
        responder->TraceConnectWithoutContext("RxDrop", MakeCallback(&RoceReadTest::Dropped, this));
        responder->TraceConnectWithoutContext("ExecutionCompleted",
                                              MakeCallback(&RoceReadTest::ExecutionTrace, this));
        responder->SetExecutor(MakeCallback(&RoceReadTest::Execute, this));
        requester->SetCompletionCallback(MakeCallback(&RoceReadTest::Complete, this));
        requester->TraceConnectWithoutContext("TransportAcknowledged",
                                              MakeCallback(&RoceReadTest::Acknowledged, this));
        source->TraceConnectWithoutContext("PhyTxBegin",
                                           MakeCallback(&RoceReadTest::RequestFrame, this));
        target->TraceConnectWithoutContext("PhyTxBegin",
                                           MakeCallback(&RoceReadTest::ResponseFrame, this));
        for (uint32_t i = 0; i < m_bytes; ++i)
        {
            m_payload.push_back(i % 251);
        }
        Simulator::ScheduleWithContext(sourceNode->GetId(), Seconds(0), [this, requester]() {
            if (IsPipeline())
            {
                const uint32_t writeBytes = m_mode == ReadMode::PREFIX_REPLAY ? 40 : 4;
                NS_TEST_ASSERT_MSG_EQ(
                    requester->Write(3, 5000, 0x9000, 0, Create<Packet>(writeBytes)),
                    true,
                    "leading Write accepted");
            }
            NS_TEST_ASSERT_MSG_EQ(requester->Read(3, 5001, 0x10000, 0x1234, m_bytes),
                                  true,
                                  "Read is admitted");
            if (m_mode == ReadMode::MULTI)
            {
                NS_TEST_ASSERT_MSG_EQ(requester->Read(3, 5002, 0x10000, 0x1234, m_bytes),
                                      true,
                                      "second Read admitted with limit two");
            }
            else if (!IsMultiGap())
            {
                NS_TEST_ASSERT_MSG_EQ(requester->Read(3, 5999, 0x10000, 0x1234, m_bytes),
                                      false,
                                      "default one outstanding Read limit");
            }
            if (IsPipeline() || m_mode == ReadMode::RETAIN || m_mode == ReadMode::WINDOW ||
                IsMultiGap() || IsAckReplay())
            {
                NS_TEST_ASSERT_MSG_EQ(requester->Send(3, 5002, Create<Packet>(1)),
                                      true,
                                      "following Send can pipeline");
            }
            if (IsMultiGap())
            {
                NS_TEST_ASSERT_MSG_EQ(requester->Read(3, 5003, 0x10000, 0x1234, m_bytes),
                                      true,
                                      "Read-Send-Read uses two independent Read slots");
            }
            if (m_mode == ReadMode::WINDOW)
            {
                NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 5998, 0, 0, Create<Packet>(1)),
                                      false,
                                      "Write and Send share a window independent of Read");
            }
            if (m_mode == ReadMode::INDEPENDENT)
            {
                NS_TEST_ASSERT_MSG_EQ(requester->Read(4, 5003, 0x10000, 0x1234, m_bytes),
                                      true,
                                      "another QP has its own Read admission and PSN state");
                NS_TEST_ASSERT_MSG_EQ(m_responder->Read(3, 5004, 0x10000, 0x1234, m_bytes),
                                      true,
                                      "one QP supports simultaneous Read in both directions");
            }
            if (m_mode == ReadMode::CLOSE)
            {
                requester->CloseQueuePair(3);
            }
        });
        if (m_mode == ReadMode::RETIRE)
        {
            Simulator::Schedule(MicroSeconds(5), [this, requester]() {
                NS_TEST_ASSERT_MSG_EQ(requester->Read(3, 5002, 0x10000, 0x1234, m_bytes),
                                      true,
                                      "next Read reuses a bounded responder FIFO slot");
            });
            Simulator::Schedule(MicroSeconds(8), [this]() { RawRequest(0, 0x10000, m_bytes); });
        }
        if (m_mode == ReadMode::RETAIN)
        {
            Simulator::Schedule(MicroSeconds(5), [this]() { RawRequest(0, 0x10000, m_bytes); });
        }
        if (m_mode == ReadMode::MIDDLE_SUBSET)
        {
            Simulator::Schedule(MicroSeconds(5), [this]() { RawRequest(1, 0x10100, 256); });
            Simulator::Schedule(MicroSeconds(8), [this]() {
                NS_TEST_ASSERT_MSG_EQ(m_responses, 4u, "middle subset returns exactly one packet");
                RawRequest(1, 0x10100, 512);
            });
        }
        if (IsAckReplay())
        {
            Simulator::Schedule(MicroSeconds(m_mode == ReadMode::ACK_REPLAY_TTL ? 1 : 5),
                                [this]() { RawRequest(0, 0x10000, m_bytes); });
        }
        if (m_mode == ReadMode::INVALID_RETRY)
        {
            Simulator::Schedule(MicroSeconds(5), [this]() { RawRequest(1, 0xdead, m_bytes - 4); });
            Simulator::Schedule(MicroSeconds(6),
                                [this]() { RawRequest(1, 0x10004, m_bytes - 4, 0x9999); });
            Simulator::Schedule(MicroSeconds(7), [this]() { RawRequest(1, 0x10004, m_bytes - 5); });
        }
        if (m_mode == ReadMode::INVALID_RETIRE)
        {
            Simulator::Schedule(MicroSeconds(5),
                                [this]() { RawRequest(3, 0x10000, 0x800000 * m_mtu); });
            Simulator::Schedule(MicroSeconds(6), [this]() { RawRequest(0, 0x10000, m_bytes); });
        }
        if (m_mode == ReadMode::FUTURE_REPLAY)
        {
            Simulator::Schedule(MicroSeconds(5),
                                [this]() { RawRequest(3, 0x10000, 0x7fffff * m_mtu); });
            Simulator::Schedule(MicroSeconds(6), [this]() { RawRequest(0, 0x10000, m_bytes); });
            Simulator::Schedule(MicroSeconds(8), [responder]() { responder->Dispose(); });
        }
        if (m_mode == ReadMode::DISPOSE)
        {
            Simulator::Schedule(MicroSeconds(5), [requester, responder]() {
                requester->Dispose();
                responder->Dispose();
            });
        }
        if (m_mode == ReadMode::RESPONDER_CLOSE)
        {
            Simulator::Schedule(MicroSeconds(5), [requester, responder]() {
                requester->CloseQueuePair(3);
                responder->CloseQueuePair(3);
            });
            Simulator::Schedule(MicroSeconds(50), [this]() { RawRequest(0, 0x10000, m_bytes); });
        }
        if (m_mode == ReadMode::MULTI_GAP_COMPLETION)
        {
            Simulator::Stop(MilliSeconds(2));
        }
        Simulator::Run();
        const uint32_t messages =
            m_mode == ReadMode::MULTI || m_mode == ReadMode::RETIRE || IsMultiGap() ? 2
            : m_mode == ReadMode::INDEPENDENT                                       ? 3
            : m_mode == ReadMode::REQUEST_TRACE_DISPOSE                             ? 0
                                                                                    : 1;
        NS_TEST_ASSERT_MSG_EQ(m_executions,
                              messages,
                              "Read executor executes original operations only");
        const uint32_t completionCount =
            m_mode == ReadMode::MULTI_GAP_COMPLETION ? 4
            : IsPipeline() || IsMultiGap()           ? 3
            : m_mode == ReadMode::RETAIN || m_mode == ReadMode::WINDOW ||
                    m_mode == ReadMode::REENTRANT_SUBMIT || IsAckReplay()
                ? 2
            : m_mode == ReadMode::REQUEST_TRACE_DISPOSE ? 1
                                                        : messages;
        NS_TEST_ASSERT_MSG_EQ(m_completions.size(),
                              completionCount,
                              "each operation has one terminal completion");
        const auto status = m_mode == ReadMode::EXHAUST || m_mode == ReadMode::NAK_LOSS
                                ? RoceCompletionStatus::RETRY_EXHAUSTED
                            : m_mode == ReadMode::ERROR || m_mode == ReadMode::BAD_RESULT
                                ? RoceCompletionStatus::EXECUTION_ERROR
                            : m_mode == ReadMode::DISPOSE || m_mode == ReadMode::DISPOSE_TRACE ||
                                    m_mode == ReadMode::REQUEST_TRACE_DISPOSE ||
                                    m_mode == ReadMode::RESPONSE_TRACE_DISPOSE ||
                                    m_mode == ReadMode::ACK_TRACE_DISPOSE
                                ? RoceCompletionStatus::ABORTED
                                : RoceCompletionStatus::SUCCESS;
        for (const auto& completion : m_completions)
        {
            NS_TEST_ASSERT_MSG_EQ(static_cast<int>(completion.status),
                                  static_cast<int>(status),
                                  "terminal completion status");
        }
        if (m_mode == ReadMode::BASIC)
        {
            NS_TEST_ASSERT_MSG_EQ(m_requests, 1u, "normal Read emits exactly one request");
            NS_TEST_ASSERT_MSG_EQ(m_responses,
                                  (m_bytes == 0 ? 1u : 1 + (m_bytes - 1) / m_mtu),
                                  "PMTU determines response count");
        }
        if (m_mode == ReadMode::MIDDLE_LOSS || m_mode == ReadMode::LAST_LOSS ||
            m_mode == ReadMode::WRAP || m_mode == ReadMode::INVALID_RETRY)
        {
            NS_TEST_ASSERT_MSG_GT_OR_EQ(m_requestPsns.size(),
                                        2u,
                                        "partial loss causes a suffix retry");
            if (m_requestPsns.size() >= 2)
            {
                const uint32_t expected =
                    (m_firstPsn +
                     (m_mode == ReadMode::MIDDLE_LOSS || m_mode == ReadMode::INVALID_RETRY ? 1
                                                                                           : 2)) &
                    0xffffff;
                NS_TEST_ASSERT_MSG_EQ(m_requestPsns.back(),
                                      expected,
                                      "retry starts at first missing response");
            }
        }
        if (m_mode == ReadMode::INVALID_RETRY || m_mode == ReadMode::INVALID_RETIRE ||
            m_mode == ReadMode::FUTURE_REPLAY || m_mode == ReadMode::RETIRE ||
            m_mode == ReadMode::RESPONDER_CLOSE)
        {
            NS_TEST_ASSERT_MSG_GT_OR_EQ(m_invalidRequests,
                                        1u,
                                        "malformed or retired request is rejected");
        }
        if (m_mode == ReadMode::INVALID_RETRY)
        {
            NS_TEST_ASSERT_MSG_GT_OR_EQ(m_invalidRequests, 3u, "address/key/length each validated");
            NS_TEST_ASSERT_MSG_EQ(m_cnpFrames, 0u, "invalid Read suffixes cannot generate CNP");
        }
        if (m_mode == ReadMode::INVALID_RETIRE)
        {
            NS_TEST_ASSERT_MSG_EQ(m_responses,
                                  6u,
                                  "invalid new Read cannot retire original result");
        }
        if (m_mode == ReadMode::MIDDLE_SUBSET)
        {
            NS_TEST_ASSERT_MSG_EQ(m_responses, 6u, "suffix control returns Middle and Last");
        }
        if (m_mode == ReadMode::FUTURE_REPLAY)
        {
            NS_TEST_ASSERT_MSG_EQ(m_responses,
                                  3u,
                                  "cached PSN outside duplicate region is rejected");
        }
        if (IsAckReplay())
        {
            NS_TEST_ASSERT_MSG_GT_OR_EQ(m_ackFrames, 1u, "deferred duplicate ACK reaches the wire");
        }
        if (IsPipeline())
        {
            const std::vector<RoceOperation> expected{RoceOperation::WRITE,
                                                      RoceOperation::READ,
                                                      RoceOperation::SEND};
            NS_TEST_ASSERT_MSG_EQ((m_executionOrder == expected),
                                  true,
                                  "mixed operations execute in order");
            NS_TEST_ASSERT_MSG_EQ(m_firstResponseAfterPriorExecution,
                                  true,
                                  "implicit ACK cannot precede Write execution");
            for (size_t i = 0; i < m_completions.size(); ++i)
            {
                NS_TEST_ASSERT_MSG_EQ(m_completions[i].workRequestId,
                                      5000 + i,
                                      "mixed completions preserve submission order");
            }
        }
        if (m_mode == ReadMode::PIPELINE_GAP)
        {
            NS_TEST_ASSERT_MSG_EQ(
                m_laterAckBeforeRead,
                true,
                "later ACK arrives while Read and following Send remain incomplete");
        }
        if (m_mode == ReadMode::PREFIX_REPLAY)
        {
            NS_TEST_ASSERT_MSG_EQ(m_implicitAckDuringReplay,
                                  true,
                                  "Read First confirms Write during a backpressured replay");
        }
        NS_TEST_ASSERT_MSG_EQ(requesterQp->IsIdle(), true, "requester has no pending operations");
        NS_TEST_ASSERT_MSG_EQ(responderQp->IsIdle(),
                              true,
                              "responder is idle with bounded dormant replay or released state");
        if (m_mode == ReadMode::INDEPENDENT)
        {
            NS_TEST_ASSERT_MSG_EQ(extraRequester->IsIdle(), true, "independent requester drains");
            NS_TEST_ASSERT_MSG_EQ(extraResponder->IsIdle(), true, "independent responder drains");
        }
        Simulator::Destroy();
    }

    uint32_t m_bytes;
    ReadMode m_mode;
    bool m_dcqcn;
    uint32_t m_firstPsn{0}, m_mtu{4096}, m_invalidRequests{0};
    Ptr<RoceTransportService> m_requester, m_responder;
    Ptr<RoceNetDevice> m_source, m_left;
    std::vector<RoceCompletion> m_completions;
    std::vector<RoceOperation> m_executionOrder;
    std::vector<uint32_t> m_requestPsns;
    bool m_firstResponseAfterPriorExecution{false};
    bool m_laterAckBeforeRead{false}, m_implicitAckDuringReplay{false};
    uint32_t m_writeFrames{0}, m_ackFrames{0}, m_cnpFrames{0};
    bool m_reverseSubmitted{false};
    uint32_t m_executions{0}, m_requests{0}, m_responses{0};
    std::vector<uint8_t> m_payload;
};

class RoceReadPsnWindowTest : public TestCase
{
  public:
    RoceReadPsnWindowTest()
        : TestCase("Read reservation counts toward the aggregate half-range PSN window")
    {
    }

  private:
    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto node = CreateObject<Node>();
        auto peer = CreateObject<Node>();
        auto port = helper.AddPort(node, Mac48Address("00:00:00:00:51:01"), DataRate("8Gbps"));
        auto other = helper.AddPort(peer, Mac48Address("00:00:00:00:51:02"), DataRate("8Gbps"));
        helper.Connect(port, other, NanoSeconds(1));
        auto service = helper.InstallEndpoint(node,
                                              port,
                                              Ipv4Address("10.5.1.1"),
                                              Mac48Address::ConvertFrom(other->GetAddress()));
        service->SetAttribute("PathMtu", UintegerValue(1));
        service->SetAttribute("MaxReadOutstanding", UintegerValue(2));
        auto qp = service->CreateQueuePair(3, Ipv4Address("10.5.1.2"), 0xfffffe);
        NS_TEST_ASSERT_MSG_EQ(service->Read(3, 1, 0, 0, 0x800000), false, "one Read is bounded");
        NS_TEST_ASSERT_MSG_EQ(service->Read(3, 2, UINT64_MAX, 0, 2), false, "address cannot wrap");
        NS_TEST_ASSERT_MSG_EQ(service->Read(3, 3, 0, 0, 0x7ffffe),
                              true,
                              "large reservation admitted");
        NS_TEST_ASSERT_MSG_EQ(service->Send(3, 4, Create<Packet>(1)),
                              true,
                              "one PSN remains usable");
        NS_TEST_ASSERT_MSG_EQ(service->Read(3, 5, 0, 0, 1), false, "mixed range cannot reach half");
        service->Dispose();
        NS_TEST_ASSERT_MSG_EQ(qp->IsIdle(), true, "dispose releases unexecuted reservations");
        Simulator::Destroy();
    }
};

class RoceReadSuite : public TestSuite
{
  public:
    RoceReadSuite()
        : TestSuite("roce-read-recovery", Type::UNIT)
    {
        for (auto bytes : {0u, 5u, 1048576u})
        {
            AddTestCase(new RoceReadTest(bytes), TestCase::Duration::QUICK);
        }
        AddTestCase(new RoceReadPsnWindowTest(), TestCase::Duration::QUICK);
        AddTestCase(new RoceReadTest(768, ReadMode::OLD_FIRST_MSN), TestCase::Duration::QUICK);
        AddTestCase(new RoceReadTest(768, ReadMode::OLD_FIRST_PIPELINE), TestCase::Duration::QUICK);
        AddTestCase(new RoceReadTest(768, ReadMode::MIDDLE_SUBSET), TestCase::Duration::QUICK);
        AddTestCase(new RoceReadTest(10, ReadMode::MULTI_GAP), TestCase::Duration::QUICK);
        AddTestCase(new RoceReadTest(10, ReadMode::REENTRANT_SUBMIT), TestCase::Duration::QUICK);
        AddTestCase(new RoceReadTest(40, ReadMode::ACK_REPLAY_ORDER), TestCase::Duration::QUICK);
        AddTestCase(new RoceReadTest(40, ReadMode::ACK_REPLAY_ORDER, true),
                    TestCase::Duration::QUICK);
        AddTestCase(new RoceReadTest(10, ReadMode::INVALID_RETRY, true), TestCase::Duration::QUICK);
        AddTestCase(new RoceReadTest(10, ReadMode::FUTURE_REPLAY), TestCase::Duration::QUICK);
        AddTestCase(new RoceReadTest(10, ReadMode::MULTI_GAP_COMPLETION),
                    TestCase::Duration::QUICK);
        AddTestCase(new RoceReadTest(40, ReadMode::ACK_REPLAY_TTL), TestCase::Duration::QUICK);
        for (auto mode : {ReadMode::REQUEST_LOSS,
                          ReadMode::FIRST_LOSS,
                          ReadMode::MIDDLE_LOSS,
                          ReadMode::LAST_LOSS,
                          ReadMode::DUPLICATE,
                          ReadMode::PENDING,
                          ReadMode::WRAP,
                          ReadMode::PIPELINE,
                          ReadMode::BACKPRESSURE,
                          ReadMode::EXHAUST,
                          ReadMode::ERROR,
                          ReadMode::BAD_RESULT,
                          ReadMode::CLOSE,
                          ReadMode::DISPOSE,
                          ReadMode::MULTI,
                          ReadMode::RETIRE,
                          ReadMode::RETAIN,
                          ReadMode::INVALID_RETRY,
                          ReadMode::DISPOSE_TRACE,
                          ReadMode::DEFAULT_RESULT,
                          ReadMode::WINDOW,
                          ReadMode::NAK_LOSS,
                          ReadMode::REQUEST_TRACE_DISPOSE,
                          ReadMode::RESPONSE_TRACE_DISPOSE,
                          ReadMode::RESPONDER_CLOSE,
                          ReadMode::INDEPENDENT,
                          ReadMode::COMPLETION_DISPOSE,
                          ReadMode::ACK_TRACE_DISPOSE,
                          ReadMode::INVALID_RETIRE,
                          ReadMode::PIPELINE_GAP,
                          ReadMode::PREFIX_REPLAY})
        {
            AddTestCase(new RoceReadTest(10, mode), TestCase::Duration::QUICK);
        }
    }
} g_roceReadSuite;
} // namespace
