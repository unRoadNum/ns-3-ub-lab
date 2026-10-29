// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/core-module.h"
#include "ns3/ethernet-header.h"
#include "ns3/ethernet-trailer.h"
#include "ns3/roce-network-helper.h"
#include "ns3/roce-transport.h"
#include "ns3/test.h"

#include <functional>
#include <vector>
using namespace ns3;

namespace
{
struct Response
{
    int64_t timeNs;
    uint32_t psn;
    uint32_t msn;
    uint32_t syndrome;
};

// Capture the normal NetDevice callback only for the synchronous reentry test.
class ReentrantPort : public RoceNetDevice
{
  public:
    void SetReceiveCallback(ReceiveCallback callback) override
    {
        m_receive = callback;
        RoceNetDevice::SetReceiveCallback(callback);
    }

    void Inject(Ptr<const Packet> packet)
    {
        m_receive(this, packet, 0x0800, Mac48Address("00:00:00:00:61:01"));
    }

  protected:
    void DoDispose() override
    {
        m_receive = ReceiveCallback();
        RoceNetDevice::DoDispose();
    }

  private:
    ReceiveCallback m_receive;
};

class Fixture
{
  public:
    explicit Fixture(uint32_t mtu = 256, bool reentrantPort = false)
    {
        RoceNetworkHelper helper;
        m_sourceNode = CreateObject<Node>();
        m_targetNode = CreateObject<Node>();
        m_sourcePort =
            helper.AddPort(m_sourceNode, Mac48Address("00:00:00:00:61:01"), DataRate("8Gbps"));
        if (reentrantPort)
        {
            m_injectionPort = CreateObject<ReentrantPort>();
            m_injectionPort->SetAddress(Mac48Address("00:00:00:00:61:02"));
            m_injectionPort->SetDataRate(DataRate("8Gbps"));
            m_targetNode->AddDevice(m_injectionPort);
            m_targetPort = m_injectionPort;
        }
        else
        {
            m_targetPort =
                helper.AddPort(m_targetNode, Mac48Address("00:00:00:00:61:02"), DataRate("8Gbps"));
        }
        helper.Connect(m_sourcePort, m_targetPort, NanoSeconds(1));
        m_requester = helper.InstallEndpoint(m_sourceNode,
                                           m_sourcePort,
                                           Ipv4Address("10.61.0.1"),
                                           Mac48Address::ConvertFrom(m_targetPort->GetAddress()));
        m_responder = helper.InstallEndpoint(m_targetNode,
                                           m_targetPort,
                                           Ipv4Address("10.61.0.2"),
                                           Mac48Address::ConvertFrom(m_sourcePort->GetAddress()));
        m_requester->SetAttribute("PathMtu", UintegerValue(mtu));
        m_responder->SetAttribute("PathMtu", UintegerValue(mtu));
        m_requester->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(100)));
        m_requesterQp = m_requester->CreateQueuePair(3, 3, Ipv4Address("10.61.0.2"));
        m_responderQp = m_responder->CreateQueuePair(3, 3, Ipv4Address("10.61.0.1"));
        m_responder->SetExecutor(MakeCallback(&Fixture::Execute, this));
        m_requester->SetCompletionCallback(MakeCallback(&Fixture::Complete, this));
        m_responder->SetCompletionCallback(MakeCallback(&Fixture::ResponderComplete, this));
        m_sourcePort->TraceConnectWithoutContext("PhyTxBegin",
                                               MakeCallback(&Fixture::SourceFrame, this));
        m_responder->TraceConnectWithoutContext("RxDrop", MakeCallback(&Fixture::Drop, this));
        m_targetPort->TraceConnectWithoutContext("PhyTxBegin",
                                               MakeCallback(&Fixture::TargetFrame, this));
    }

    void Execute(const RoceExecutionRequest& request, RoceTransportService::ExecutionDone done)
    {
        m_executionBytes.push_back(request.bytes);
        done(RoceExecutionResult{});
    }

    void Complete(const RoceCompletion& completion)
    {
        m_completions.push_back(completion.status);
    }

    void ResponderComplete(const RoceCompletion& completion)
    {
        if (m_disposeOnErrorCompletion && completion.status == RoceCompletionStatus::EXECUTION_ERROR)
        {
            ++m_errorCompletions;
            m_responder->Dispose();
        }
    }

    void SourceFrame(Ptr<const Packet>)
    {
        if (m_blockAfterFirst)
        {
            m_sourcePort->GetEgressQueue()->m_maxEgressBytes = 0;
        }
    }

    void Drop(Ptr<const Packet>)
    {
        ++m_drops;
    }

    void TargetFrame(Ptr<const Packet> frame)
    {
        auto packet = frame->Copy();
        EthernetHeader ethernet(false);
        EthernetTrailer trailer;
        packet->RemoveHeader(ethernet);
        packet->RemoveTrailer(trailer);
        Ipv4Header ip;
        UdpHeader udp;
        if (!DecodeRoceDatagram(packet, ip, udp) || packet->GetSize() < 16)
        {
            return;
        }
        RoceBthHeader bth;
        packet->RemoveHeader(bth);
        if (bth.GetOpcode() == RoceBthHeader::CNP)
        {
            ++m_cnps;
        }
        if (bth.GetOpcode() >= RoceBthHeader::RC_RDMA_READ_RESPONSE_FIRST &&
            bth.GetOpcode() <= RoceBthHeader::RC_RDMA_READ_RESPONSE_ONLY)
        {
            RoceAethHeader aeth;
            if (bth.GetOpcode() != RoceBthHeader::RC_RDMA_READ_RESPONSE_MIDDLE)
            {
                packet->RemoveHeader(aeth);
            }
            m_readResponses.push_back(
                {Simulator::Now().GetNanoSeconds(), bth.GetPsn(), aeth.GetMsn(), 0});
        }
        if (bth.GetOpcode() != RoceBthHeader::RC_ACK || packet->GetSize() < 8)
        {
            return;
        }
        RoceAethHeader aeth;
        packet->RemoveHeader(aeth);
        m_responses.push_back(
            {Simulator::Now().GetNanoSeconds(), bth.GetPsn(), aeth.GetMsn(), aeth.GetSyndrome()});
        if (m_onAck)
        {
            m_onAck();
        }
    }

    // Builds the same IPv4/UDP/BTH/pad/abstract-ICRC envelope as the existing raw SEND test.
    // Only Write First/Only carry RETH; DMA length excludes the RETH itself.
    void Raw(uint8_t opcode,
             uint32_t psn,
             uint32_t payloadBytes,
             uint32_t dmaLength = 0,
             uint32_t qpn = 3,
             bool synchronous = false)
    {
        auto packet = Create<Packet>(payloadBytes);
        if (opcode == RoceBthHeader::CNP)
        {
            packet->AddAtEnd(Create<Packet>(16));
        }
        if (opcode == 0x13) // RC Compare & Swap, AtomicETH is 28 bytes.
        {
            RoceAtomicEthHeader atomic;
            atomic.SetVirtualAddress(dmaLength); // Reuse this argument for the raw address.
            atomic.SetRkey(1);
            atomic.SetSwapAdd(2);
            atomic.SetCompare(1);
            packet->AddHeader(atomic);
        }
        if (opcode == RoceBthHeader::RC_RDMA_WRITE_FIRST ||
            opcode == RoceBthHeader::RC_RDMA_WRITE_ONLY ||
            opcode == RoceBthHeader::RC_RDMA_READ_REQUEST)
        {
            RoceRethHeader reth;
            reth.SetVirtualAddress(0x1000 + psn * 0x100);
            reth.SetRkey(1);
            reth.SetDmaLength(dmaLength);
            packet->AddHeader(reth);
        }
        const uint8_t pad = (4u - (payloadBytes & 3u)) & 3u;
        packet->AddAtEnd(Create<Packet>(pad + 4u));
        RoceBthHeader bth;
        bth.SetOpcode(opcode);
        bth.SetDestinationQp(qpn);
        bth.SetPsn(psn);
        bth.SetPadCount(pad);
        bth.SetAckRequest(true);
        packet->AddHeader(bth);
        UdpHeader udp;
        udp.SetSourcePort(49155);
        udp.SetDestinationPort(4791);
        packet->AddHeader(udp);
        Ipv4Header ip;
        ip.SetSource(Ipv4Address("10.61.0.1"));
        ip.SetDestination(Ipv4Address("10.61.0.2"));
        ip.SetProtocol(17);
        if (m_wireMode >= 4)
        {
            ip.SetTos(3);
        }
        ip.SetTtl(64);
        ip.SetDontFragment();
        ip.SetPayloadSize(packet->GetSize());
        ip.EnableChecksum();
        packet->AddHeader(ip);
        std::vector<uint8_t> bytes(packet->GetSize());
        packet->CopyData(bytes.data(), bytes.size());
        if (m_wireMode == 1)
        {
            bytes[29] |= 1;
        }
        if (m_wireMode == 2)
        {
            bytes[30] = bytes[31] = 0;
        }
        if (m_wireMode == 3)
        {
            bytes[10] ^= 1;
        }
        if (m_wireMode == 5)
        {
            bytes[30] = 0x12;
            bytes[31] = 0x34;
        }
        packet = Create<Packet>(bytes.data(), bytes.size());
        ++m_attemptedInjections;
        if (synchronous)
        {
            m_injectionPort->Inject(packet);
            ++m_acceptedInjections;
        }
        else if (m_sourcePort->Send(packet, m_targetPort->GetAddress(), 0x0800))
        {
            ++m_acceptedInjections;
        }
    }

    void At(uint32_t microseconds,
            uint8_t opcode,
            uint32_t psn,
            uint32_t payloadBytes,
            uint32_t dmaLength = 0)
    {
        Simulator::ScheduleWithContext(m_sourceNode->GetId(),
                                       MicroSeconds(microseconds),
                                       [this, opcode, psn, payloadBytes, dmaLength]() {
                                           Raw(opcode, psn, payloadBytes, dmaLength);
                                       });
    }

    void Observe()
    {
        // Stay well within ACK-record retention; raw injections have no requester WQEs/timers.
        Simulator::Stop(MicroSeconds(10));
        Simulator::Run();
        m_observedError = m_responderQp->IsError();
        Cleanup();
    }

    void Cleanup()
    {
        m_requester->Dispose();
        m_responder->Dispose();
        Simulator::Destroy();
    }

    std::function<void()> m_onAck;
    bool m_blockAfterFirst{false};
    bool m_disposeOnErrorCompletion{false};
    uint32_t m_errorCompletions{0};
    std::vector<RoceCompletionStatus> m_completions;
    std::vector<Response> m_readResponses;
    uint32_t m_wireMode{0};
    bool m_observedError{false};
    Ptr<Node> m_sourceNode, m_targetNode;
    Ptr<RoceNetDevice> m_sourcePort, m_targetPort;
    Ptr<ReentrantPort> m_injectionPort;
    Ptr<RoceTransportService> m_requester, m_responder;
    Ptr<RoceQueuePair> m_requesterQp, m_responderQp;
    std::vector<Response> m_responses;
    std::vector<uint32_t> m_executionBytes;
    uint32_t m_drops{0}, m_cnps{0}, m_attemptedInjections{0}, m_acceptedInjections{0};
};

class RoceConformanceTest : public TestCase
{
  public:
    explicit RoceConformanceTest(uint32_t mode)
        : TestCase("RC specification boundary " + std::to_string(mode)),
          m_mode(mode)
    {
    }

  private:
    void DoRun() override
    {
        Config::Reset();
        Fixture f;
        if (m_mode == 0) // C9-92/93: short First.
        {
            f.At(1, 0x06, 0, 1, 2);
            f.At(2, 0x08, 1, 1);
        }
        else if (m_mode == 1) // Zero Last.
        {
            f.At(1, 0x06, 0, 256, 512);
            f.At(2, 0x07, 1, 256);
            f.At(3, 0x08, 2, 0);
        }
        else if (m_mode == 2) // C9-79/80: gap suppression and recovery.
        {
            f.At(1, 0x04, 1, 1);
            f.At(2, 0x04, 2, 1);
            f.At(3, 0x04, 0, 1);
            f.At(4, 0x04, 2, 1);
        }
        else if (m_mode == 3) // Cross-operation continuation.
        {
            f.At(1, 0x00, 0, 256);
            f.At(2, 0x07, 1, 256);
            f.At(3, 0x02, 1, 1);
        }
        else if (m_mode == 4) // C9-105 and C9-149.
        {
            f.At(1, 0x0a, 0, 1, 1);
            f.At(2, 0x0a, 1, 1, 1);
            f.At(3, 0x0a, 0, 1, 1);
        }
        else if (m_mode == 5)
        {
            f.At(1, 0x13, 0, 0, 0x1001);
        }
        else if (m_mode >= 6 && m_mode <= 8)
        {
            f.m_wireMode = m_mode - 5;
            f.At(1, 0x0a, 0, 1, 1);
        }
        else if (m_mode == 9 || m_mode == 10)
        {
            f.m_wireMode = 4;
            f.m_responder->SetAttribute("DcqcnEnabled", BooleanValue(true));
            f.At(1, m_mode == 9 ? 0x81 : 0x0a, 0, m_mode == 9 ? 0 : 1, 1);
        }
        else if (m_mode == 11 || m_mode == 12 || m_mode == 13)
        {
            f.m_responder->SetAttribute("ExecutionDelay", TimeValue(MicroSeconds(3)));
            f.At(1, 0x0a, 0, 1, 1);
            if (m_mode == 12)
            {
                f.At(2, 0x13, 1, 0, 0x1001);
                f.m_targetPort->GetEgressQueue()->m_maxEgressBytes = 32;
                Simulator::Schedule(MicroSeconds(7), [&f]() {
                    f.m_targetPort->GetEgressQueue()->m_maxEgressBytes = 4096;
                    f.m_targetPort->NotifyTxReady();
                });
            }
            else
            {
                f.At(2, 0x04, 2, 1);
                if (m_mode == 13)
                {
                    f.At(3, 0x04, 1, 1); // Corrects unsent gap NAK.
                }
            }
        }
        else if (m_mode == 14)
        {
            f.At(1, 0x0a, 0, 1, 1);
            f.At(2, 0x04, 2, 1);
            f.At(3, 0x0a, 0, 1, 1); // Duplicate must not rearm gap NAK.
            f.At(4, 0x04, 3, 1);
        }
        else if (m_mode == 15)
        {
            f.At(1, 0x06, 0, 256, 258);
            f.At(2, 0x07, 1, 1);
            f.At(3, 0x08, 2, 1);
        }
        else if (m_mode == 16)
        {
            f.At(1, 0x0a, 0, 0, 0);
        }
        else if (m_mode >= 17 && m_mode <= 19)
        {
            f.m_requesterQp->SetAttribute("PKey", UintegerValue(0x1234));
            f.m_responderQp->SetAttribute("PKey",
                                        UintegerValue(m_mode == 17   ? 0x9234
                                                      : m_mode == 18 ? 0x1234
                                                                     : 0x9235));
            // Raw builds the original full default key; override it on the wire.
            f.m_wireMode = 5;
            f.At(1, 0x0a, 0, 1, 1);
        }
        f.Observe();
        if (m_mode == 0 || m_mode == 1 || m_mode == 3 || m_mode == 5 || m_mode == 15)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_executionBytes.size(), 0u, "invalid request is not executed");
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(), 1u, "one Invalid Request NAK");
            if (!f.m_responses.empty())
            {
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[0].syndrome, 0x61u, "Invalid Request syndrome");
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[0].psn,
                                      (m_mode == 0 || m_mode == 5 ? 0u
                                       : m_mode == 1              ? 2u
                                                                  : 1u),
                                      "fault ePSN");
            }
            NS_TEST_ASSERT_MSG_EQ(f.m_observedError, true, "invalid request terminates the QP");
        }
        else if (m_mode == 2)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(), 3u, "gap, recovery ACK, next gap");
            if (f.m_responses.size() == 3)
            {
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[0].syndrome, 0x60u, "first gap NAK");
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[0].psn, 0u, "NAK requests ePSN0");
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[2].syndrome, 0x60u, "new gap after recovery");
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[2].psn, 1u, "recovered ePSN1");
            }
        }
        else if (m_mode == 4)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_executionBytes.size(), 2u, "no duplicate execution");
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(), 3u, "three ACKs");
            if (f.m_responses.size() == 3)
            {
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[2].psn, 1u, "latest completed request PSN");
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[2].msn, 2u, "current MSN");
            }
        }
        else if (m_mode >= 6 && m_mode <= 8)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_executionBytes.size(), 0u, "invalid envelope cannot execute");
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(), 0u, "invalid envelope has no ACK");
            NS_TEST_ASSERT_MSG_EQ(f.m_drops, 1u, "invalid envelope silently discarded");
        }
        else if (m_mode == 9 || m_mode == 10)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_cnps, 1u, "CE control/data generates CNP");
        }
        else if (m_mode == 11)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_executionBytes.size(), 1u, "prior request executes");
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(), 2u, "prior ACK followed by NAK");
            if (f.m_responses.size() == 2)
            {
                NS_TEST_ASSERT_MSG_GT_OR_EQ(f.m_responses[1].timeNs,
                                            4000,
                                            "NAK waits for prior completion");
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[1].psn, 1u, "NAK retains missing PSN");
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[1].msn, 1u, "NAK uses current MSN");
            }
        }
        else if (m_mode == 12)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_executionBytes.size(),
                                  1u,
                                  "prior operation completes before error");
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(),
                                  1u,
                                  "backpressured terminal NAK reaches wire");
            if (!f.m_responses.empty())
            {
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[0].syndrome, 0x61u, "terminal NAK");
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[0].msn, 1u, "prior completion advances MSN");
                NS_TEST_ASSERT_MSG_GT_OR_EQ(f.m_responses[0].timeNs,
                                            7000,
                                            "NAK waits for egress capacity");
            }
            NS_TEST_ASSERT_MSG_EQ(f.m_observedError, true, "terminal NAK completes error transition");
        }
        else if (m_mode == 13)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_executionBytes.size(), 2u, "corrected gap can complete");
            for (const auto& response : f.m_responses)
            {
                NS_TEST_ASSERT_MSG_EQ(response.syndrome, 0x1fu, "unsent stale NAK is superseded");
            }
        }
        else if (m_mode == 14)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(), 3u, "ACK, gap NAK, duplicate ACK only");
            if (f.m_responses.size() == 3)
            {
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[2].syndrome,
                                      0x1fu,
                                      "duplicate responds without rearming gap");
            }
        }
        else if (m_mode == 16 || m_mode == 17)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_executionBytes.size(),
                                  1u,
                                  "legal empty Write or matching full-limited partition executes");
        }
        else if (m_mode == 18 || m_mode == 19)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_executionBytes.size(),
                                  0u,
                                  "limited-limited or different partition is rejected");
        }
        Config::Reset();
    }

    uint32_t m_mode;
};

class RoceControlBoundaryTest : public TestCase
{
  public:
    explicit RoceControlBoundaryTest(uint32_t mode)
        : TestCase("RC control lifecycle boundary " + std::to_string(mode)),
          m_mode(mode)
    {
    }

  private:
    void DoRun() override
    {
        Config::Reset();
        Fixture f(256, m_mode == 29);
        if (m_mode == 20 || m_mode == 21 || m_mode == 30)
        {
            f.m_responder->CreateQueuePair(4, 4, Ipv4Address("10.61.0.1"));
            if (m_mode == 21)
            {
                f.At(1, 0x0a, 0, 1, 1);
                Simulator::Schedule(MicroSeconds(2), [&f]() { f.Raw(0x0a, 0, 1, 1, 4); });
            }
            Simulator::Schedule(MicroSeconds(3), [&f, this]() {
                f.m_targetPort->GetEgressQueue()->m_maxEgressBytes = 0;
                if (m_mode == 30)
                {
                    f.m_disposeOnErrorCompletion = true;
                    f.m_responder->Write(3, 1, 0x1000, 1, Create<Packet>(1));
                    // Stress disposal while many independent local QPs are ready.
                    for (uint32_t qpn = 5; qpn < 1100; ++qpn)
                    {
                        f.m_responder->CreateQueuePair(qpn, qpn, Ipv4Address("10.61.0.1"));
                        f.m_responder->Write(qpn, 1, 0x1000, 1, Create<Packet>(1));
                    }
                }
                else
                {
                    f.m_onAck = [&f]() { f.m_responder->Dispose(); };
                }
            });
            const auto opcode = m_mode == 20 ? 0x04 : m_mode == 30 ? 0x06 : 0x0a;
            const auto psn = m_mode == 20 ? 1 : 0;
            Simulator::Schedule(MicroSeconds(4), [&f, opcode, psn, this]() {
                f.Raw(opcode, psn, 1, m_mode == 30 ? 2 : 1);
            });
            Simulator::Schedule(MicroSeconds(5),
                                [&f, opcode, psn]() { f.Raw(opcode, psn, 1, 1, 4); });
        }
        else if (m_mode == 22)
        {
            f.m_responder->SetAttribute("AckReplayTimeout", TimeValue(MicroSeconds(3)));
            f.At(1, 0x0a, 0, 1, 1);
            Simulator::Schedule(MicroSeconds(2),
                                [&f]() { f.m_targetPort->GetEgressQueue()->m_maxEgressBytes = 0; });
            f.At(3, 0x0a, 0, 1, 1);
            Simulator::Schedule(MicroSeconds(4), [&f, this]() {
                NS_TEST_ASSERT_MSG_EQ(f.m_responder->CloseQueuePair(3), true, "close pending ACK");
            });
        }
        else if (m_mode == 23)
        {
            f.At(1, 0x0c, 0, 0, 256);
            f.At(3, 0x0a, 1, 1, 1);
            f.At(5, 0x0c, 0, 0, 256);
        }
        else if (m_mode == 24)
        {
            f.At(1, 0x0c, 0, 0, 768);
            Simulator::Schedule(MicroSeconds(3),
                                [&f]() { f.m_targetPort->GetEgressQueue()->m_maxEgressBytes = 0; });
            f.At(4, 0x0c, 1, 0, 256);
            f.At(5, 0x0c, 1, 0, 512);
        }
        else if (m_mode == 25 || m_mode == 26)
        {
            f.At(1, 0x06, 0, 256, 768);
            f.At(2, 0x07, 1, 256);
            f.At(3, 0x08, 2, 256);
            f.At(5, m_mode == 25 ? 0x06 : 0x07, m_mode == 25 ? 0 : 1, 256, 768);
        }
        else if (m_mode == 28)
        {
            f.At(1, 0x0c, 0, 0, 1536);
            Simulator::Schedule(MicroSeconds(4),
                                [&f]() { f.m_targetPort->GetEgressQueue()->m_maxEgressBytes = 0; });
            f.At(5, 0x0c, 1, 0, 256);
            f.At(6, 0x0c, 4, 0, 256);
        }
        else if (m_mode == 29)
        {
            f.m_onAck = [&f]() {
                if (f.m_responses.size() == 1)
                {
                    f.Raw(0x06, 0, 1, 2, 3, true);
                }
            };
            f.At(1, 0x04, 1, 1);
        }
        else if (m_mode == 27)
        {
            // A conforming peer rejects this First against its larger configured PMTU.
            // Keep the remaining request segments unsent while the NAK returns.
            f.m_responder->SetAttribute("PathMtu", UintegerValue(512));
            f.m_blockAfterFirst = true;
            f.m_requester->Write(3, 1, 0x1000, 1, Create<Packet>(768));
        }
        if (m_mode <= 22 || m_mode == 24 || m_mode == 28 || m_mode == 30)
        {
            Simulator::Schedule(MicroSeconds(7), [&f]() {
                f.m_targetPort->GetEgressQueue()->m_maxEgressBytes = 4096;
                f.m_targetPort->NotifyTxReady();
            });
        }
        if (m_mode == 22)
        {
            Simulator::Schedule(MicroSeconds(9), [&f, this]() {
                const bool stillPresent = f.m_responder->CloseQueuePair(3);
                NS_TEST_ASSERT_MSG_EQ(stillPresent,
                                      false,
                                      "closed QP was automatically released after ACK");
            });
        }
        f.Observe();
        if (m_mode == 30)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_errorCompletions,
                                  1u,
                                  "fatal NAK completes local work before Dispose");
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(),
                                  1u,
                                  "completion Dispose stops second ready QP");
        }
        else if (m_mode == 20 || m_mode == 21)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(),
                                  (m_mode == 20 ? 1u : 3u),
                                  "dispose stops this pump round before the second ready QP");
        }
        else if (m_mode == 22)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(), 2u, "duplicate ACK survives record expiry");
        }
        else if (m_mode == 23)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_readResponses.size(), 2u, "original and duplicate Read");
            if (f.m_readResponses.size() == 2)
            {
                NS_TEST_ASSERT_MSG_EQ(f.m_readResponses.back().msn,
                                      2u,
                                      "Read replay uses current MSN");
            }
        }
        else if (m_mode == 24)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_readResponses.size(),
                                  5u,
                                  "overlapping retries cover longer end");
            if (!f.m_readResponses.empty())
            {
                NS_TEST_ASSERT_MSG_EQ(f.m_readResponses.back().psn,
                                      2u,
                                      "replay includes original Last");
            }
            NS_TEST_ASSERT_MSG_EQ(f.m_executionBytes.size(), 1u, "Read executes once");
        }
        else if (m_mode == 25 || m_mode == 26)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(), 2u, "nonterminal duplicate receives ACK");
            if (f.m_responses.size() == 2)
            {
                NS_TEST_ASSERT_MSG_EQ(f.m_responses.back().psn, 2u, "latest completed PSN");
                NS_TEST_ASSERT_MSG_EQ(f.m_responses.back().msn, 1u, "current MSN");
            }
            NS_TEST_ASSERT_MSG_EQ(f.m_executionBytes.size(), 1u, "Write executes once");
        }
        else if (m_mode == 28)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_readResponses.size(),
                                  8u,
                                  "six original and two disjoint packets");
            if (f.m_readResponses.size() == 8)
            {
                NS_TEST_ASSERT_MSG_EQ(f.m_readResponses[6].psn, 1u, "first requested subset");
                NS_TEST_ASSERT_MSG_EQ(f.m_readResponses[7].psn, 4u, "no unrequested gap packets");
            }
        }
        else if (m_mode == 29)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_responses.size(),
                                  2u,
                                  "upgraded NAK survives synchronous callback");
            if (f.m_responses.size() == 2)
            {
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[0].syndrome, 0x60u, "initial sequence NAK");
                NS_TEST_ASSERT_MSG_EQ(f.m_responses[1].syndrome, 0x61u, "new fatal NAK");
            }
            NS_TEST_ASSERT_MSG_EQ(f.m_observedError, true, "upgraded fatal NAK terminates QP");
            NS_TEST_ASSERT_MSG_EQ(f.m_executionBytes.size(), 0u, "invalid request cannot execute");
        }
        else if (m_mode == 27)
        {
            NS_TEST_ASSERT_MSG_EQ(f.m_completions.size(),
                                  1u,
                                  "fatal NAK completes partial transmission");
            if (!f.m_completions.empty())
            {
                NS_TEST_ASSERT_MSG_EQ(static_cast<int>(f.m_completions[0]),
                                      static_cast<int>(RoceCompletionStatus::EXECUTION_ERROR),
                                      "fatal NAK reports execution error");
            }
        }
        Config::Reset();
    }

    uint32_t m_mode;
};

class RoceDmaLengthTest : public TestCase
{
  public:
    RoceDmaLengthTest()
        : TestCase("Read and Write admit exactly the 2^31 DMA boundary")
    {
    }

  private:
    void DoRun() override
    {
        for (bool read : {false, true})
        {
            for (uint32_t bytes : {0x80000000u, 0x80000001u})
            {
                Fixture f(4096);
                bool accepted = read ? f.m_requester->Read(3, 1, 0, 1, bytes)
                                     : f.m_requester->Write(3, 1, 0, 1, Create<Packet>(bytes));
                NS_TEST_ASSERT_MSG_EQ(accepted, (bytes == 0x80000000u), "inclusive DMA limit");
                f.Cleanup(); // No Simulator::Run or giant transmission.
            }
        }
    }
};

class RoceConformanceSuite : public TestSuite
{
  public:
    RoceConformanceSuite()
        : TestSuite("roce-conformance", Type::UNIT)
    {
        AddTestCase(new RoceDmaLengthTest(), TestCase::Duration::QUICK);
        for (uint32_t mode : {23, 24, 28, 25, 26, 27, 29, 22, 20, 21, 30})
        {
            AddTestCase(new RoceControlBoundaryTest(mode), TestCase::Duration::QUICK);
        }
        for (uint32_t mode = 0; mode <= 19; ++mode)
        {
            AddTestCase(new RoceConformanceTest(mode), TestCase::Duration::QUICK);
        }
    }
} g_roceConformanceSuite;
} // namespace
