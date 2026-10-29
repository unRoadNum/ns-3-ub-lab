// SPDX-License-Identifier: GPL-2.0-only
#include "../../unified-bus/examples/ub-case-runner.h"

#include "ns3/boolean.h"
#include "ns3/command-line.h"
#include "ns3/double.h"
#include "ns3/integer.h"
#include "ns3/node.h"
#include "ns3/roce-network-helper.h"
#include "ns3/string.h"
#include "ns3/uinteger.h"

#include <cmath>
#include <fstream>
#include <iostream>
#include <map>
#include <optional>
#include <sstream>
#include <string>
#include <vector>

using namespace ns3;

int
main(int argc, char* argv[])
{
    // Select once, before any topology is installed. Existing UB runner/defaults remain active.
    std::string protocol = "UB";
    std::vector<char*> ubArgs{argv[0]};
    for (int i = 1; i < argc; ++i)
    {
        std::string argument(argv[i]);
        if (argument.rfind("--NetworkProtocol=", 0) == 0)
        {
            protocol = argument.substr(18);
        }
        else
        {
            ubArgs.push_back(argv[i]);
        }
    }
    if (protocol == "UB")
    {
        return RunUbCaseRunner(ubArgs.size(), ubArgs.data());
    }
    if (protocol != "ROCE_V2")
    {
        std::cerr << "NetworkProtocol must be UB or ROCE_V2\n";
        return 1;
    }
    std::string casePath;
    CommandLine cmd(__FILE__);
    cmd.AddValue("NetworkProtocol", "Whole-network protocol: UB (default) or ROCE_V2", protocol);
    cmd.AddValue("case-path", "RoCE operation case directory containing roce.conf", casePath);
    cmd.Parse(argc, argv);
    uint32_t payloadBytes = 5, psn = 0x040506, pathMtu = 4096;
    std::optional<uint32_t> readBytes;
    std::optional<uint64_t> compareData, swapAddData;
    std::string operation = "WRITE";
    uint32_t executionDelayNs = 50, linkDelayNs = 7, switchDelayNs = 11, retryTimeoutNs = 1000;
    std::string rate = "8Gbps";
    bool dcqcnEnabled = false, ecnEnabled = false, pfcEnabled = false;
    std::string pfcMode = "FIXED";
    uint32_t pfcQuanta = 65535, pfcRefreshIntervalNs = 50000;
    uint32_t pfcXoffBytes = 65536, pfcXonBytes = 32768;
    uint32_t cnpIntervalNs = 50000, rateIncreaseTimerNs = 55000, alphaUpdateIntervalNs = 55000;
    uint32_t fastRecoveryLimit = 5, kminBytes = 5120, kmaxBytes = 204800, dscp = 0;
    int32_t ackDscp = -1, cnpDscp = -1;
    uint64_t byteCounterThreshold = 10 * 1024 * 1024;
    double alphaGain = 1.0 / 256.0, pmax = .01;
    DataRate initialRate(0), rateAi("40Mbps"), hyperAiRate("100Mbps");
    std::map<uint8_t, uint8_t> priorities;
    if (casePath.empty())
    {
        std::cerr << "missing --case-path\n";
        return 1;
    }
    std::ifstream config(casePath + "/roce.conf");
    if (!config)
    {
        std::cerr << "cannot open " << casePath << "/roce.conf\n";
        return 1;
    }
    std::string line;
    while (std::getline(config, line))
    {
        if (line.empty() || line[0] == '#')
        {
            continue;
        }
        std::istringstream row(line);
        std::string key, value, extra;
        if (!(row >> key >> value) || row >> extra)
        {
            std::cerr << "invalid config line\n";
            return 1;
        }
        if (key == "Operation")
        {
            operation = value;
            continue;
        }
        if (key == "PfcMode")
        {
            if (value != "FIXED" && value != "DYNAMIC" && value != "DYNAMIC_PAPER")
            {
                std::cerr << "PfcMode must be FIXED, DYNAMIC or DYNAMIC_PAPER\n";
                return 1;
            }
            pfcMode = value;
            continue;
        }
        if (key == "DataRate")
        {
            rate = value;
            continue;
        }
        if (key == "InitialRate" || key == "RateAi" || key == "HyperAiRate")
        {
            DataRateValue parsedRate;
            if (!parsedRate.DeserializeFromString(value, MakeDataRateChecker()))
            {
                std::cerr << "invalid data rate for " << key << '\n';
                return 1;
            }
            (key == "InitialRate" ? initialRate
             : key == "RateAi"    ? rateAi
                                  : hyperAiRate) = parsedRate.Get();
            continue;
        }
        if (key == "AlphaGain" || key == "Pmax")
        {
            std::istringstream decimal(value);
            double parsedDouble;
            if (!(decimal >> parsedDouble) || decimal.peek() != EOF ||
                !std::isfinite(parsedDouble) || parsedDouble < 0 || parsedDouble > 1)
            {
                std::cerr << "expected probability in 0..1 for " << key << '\n';
                return 1;
            }
            (key == "AlphaGain" ? alphaGain : pmax) = parsedDouble;
            continue;
        }
        if ((key == "AckDscp" || key == "CnpDscp") && value == "-1")
        {
            (key == "AckDscp" ? ackDscp : cnpDscp) = -1;
            continue;
        }
        std::istringstream number(value);
        uint64_t parsed;
        if (value[0] == '-' || !(number >> parsed) || number.peek() != EOF)
        {
            std::cerr << "invalid numeric value for " << key << '\n';
            return 1;
        }
        if (key == "CompareData" || key == "SwapAddData")
        {
            (key == "CompareData" ? compareData : swapAddData) = parsed;
            continue;
        }
        if (key == "ByteCounterThreshold")
        {
            byteCounterThreshold = parsed;
            continue;
        }
        if (key.rfind("DscpPriority", 0) == 0)
        {
            std::istringstream index(key.substr(12));
            uint32_t parsedDscp;
            if (!(index >> parsedDscp) || index.peek() != EOF || parsedDscp > 63 || parsed > 7)
            {
                std::cerr << "DscpPriority<0..63> requires priority 0..7\n";
                return 1;
            }
            priorities[parsedDscp] = parsed;
            continue;
        }
        if (parsed > UINT32_MAX)
        {
            std::cerr << "numeric value exceeds 32 bits for " << key << '\n';
            return 1;
        }
        if (key == "DcqcnEnabled" || key == "EcnEnabled" || key == "PfcEnabled")
        {
            if (parsed > 1)
            {
                std::cerr << key << " requires 0 or 1\n";
                return 1;
            }
            (key == "DcqcnEnabled" ? dcqcnEnabled
             : key == "EcnEnabled" ? ecnEnabled
                                   : pfcEnabled) = parsed;
        }
        else if (key == "PfcQuanta" || key == "PfcRefreshIntervalNs" || key == "PfcXoffBytes" ||
                 key == "PfcXonBytes")
        {
            if (parsed == 0 || (key == "PfcQuanta" && parsed > 65535))
            {
                std::cerr << "positive PFC value required; PfcQuanta is 1..65535\n";
                return 1;
            }
            (key == "PfcQuanta"              ? pfcQuanta
             : key == "PfcRefreshIntervalNs" ? pfcRefreshIntervalNs
             : key == "PfcXoffBytes"         ? pfcXoffBytes
                                             : pfcXonBytes) = parsed;
        }
        else if (key == "Dscp" || key == "AckDscp" || key == "CnpDscp")
        {
            if (parsed > 63)
            {
                std::cerr << key << " requires DSCP 0..63\n";
                return 1;
            }
            if (key == "Dscp")
            {
                dscp = parsed;
            }
            else
            {
                (key == "AckDscp" ? ackDscp : cnpDscp) = parsed;
            }
        }
        else if (key == "CnpIntervalNs" || key == "RateIncreaseTimerNs" ||
                 key == "AlphaUpdateIntervalNs")
        {
            if (parsed == 0)
            {
                std::cerr << key << " requires a positive interval\n";
                return 1;
            }
            (key == "CnpIntervalNs"         ? cnpIntervalNs
             : key == "RateIncreaseTimerNs" ? rateIncreaseTimerNs
                                            : alphaUpdateIntervalNs) = parsed;
        }
        else if (key == "FastRecoveryLimit")
        {
            fastRecoveryLimit = parsed;
        }
        else if (key == "KminBytes")
        {
            kminBytes = parsed;
        }
        else if (key == "KmaxBytes")
        {
            kmaxBytes = parsed;
        }
        else if (key == "PayloadBytes")
        {
            payloadBytes = parsed;
        }
        else if (key == "ReadBytes")
        {
            readBytes = parsed;
        }
        else if (key == "PathMtu")
        {
            pathMtu = parsed;
        }
        else if (key == "RetryTimeoutNs")
        {
            retryTimeoutNs = parsed;
        }
        else if (key == "InitialPsn")
        {
            psn = parsed;
        }
        else if (key == "ExecutionDelayNs")
        {
            executionDelayNs = parsed;
        }
        else if (key == "LinkDelayNs")
        {
            linkDelayNs = parsed;
        }
        else if (key == "SwitchDelayNs")
        {
            switchDelayNs = parsed;
        }
        else
        {
            std::cerr << "unknown RoCE case key: " << key << '\n';
            return 1;
        }
    }
    if ((operation != "WRITE" && operation != "SEND" && operation != "READ" && operation != "CAS" &&
         operation != "FAA") ||
        pathMtu == 0 || pathMtu > 4096 || psn > 0xffffff || (readBytes && operation != "READ") ||
        (compareData && operation != "CAS") ||
        (swapAddData && operation != "CAS" && operation != "FAA"))
    {
        std::cerr
            << "RoCE case requires Operation WRITE/SEND/READ/CAS/FAA, PathMtu 1..4096 and 24-bit "
               "InitialPsn; "
               "ReadBytes is valid only for READ, CompareData only for CAS, "
               "and SwapAddData only for CAS/FAA\n";
        return 1;
    }
    if (pfcXonBytes >= pfcXoffBytes ||
        (pfcEnabled && NanoSeconds(pfcRefreshIntervalNs) >=
                           DataRate(rate).CalculateBytesTxTime(uint64_t{64} * pfcQuanta)))
    {
        std::cerr << "PFC requires Xon < Xoff and refresh interval < pause duration\n";
        return 1;
    }
    RoceNetworkHelper helper;
    auto source = CreateObject<Node>();
    auto target = CreateObject<Node>();
    auto swNode = CreateObject<Node>();
    auto left = helper.AddPort(source, Mac48Address("00:00:00:00:00:01"), DataRate(rate));
    auto swLeft = helper.AddPort(swNode, Mac48Address("00:00:00:00:00:02"), DataRate(rate));
    auto swRight = helper.AddPort(swNode, Mac48Address("00:00:00:00:00:03"), DataRate(rate));
    auto right = helper.AddPort(target, Mac48Address("00:00:00:00:00:04"), DataRate(rate));
    helper.Connect(left, swLeft, NanoSeconds(linkDelayNs));
    helper.Connect(swRight, right, NanoSeconds(linkDelayNs));
    auto sw = helper.InstallSwitch(swNode);
    sw->SetAttribute("PfcMode", StringValue(pfcMode));
    sw->SetAttribute("PfcXoffBytes", UintegerValue(pfcXoffBytes));
    sw->SetAttribute("PfcXonBytes", UintegerValue(pfcXonBytes));
    sw->SetAttribute("PfcQuanta", UintegerValue(pfcQuanta));
    sw->SetAttribute("PfcRefreshInterval", TimeValue(NanoSeconds(pfcRefreshIntervalNs)));
    sw->SetPfcEnabled(pfcEnabled);
    left->SetPfcEnabled(pfcEnabled);
    right->SetPfcEnabled(pfcEnabled);
    sw->SetAttribute("EcnEnabled", BooleanValue(ecnEnabled));
    sw->SetAttribute("KminBytes", UintegerValue(kminBytes));
    sw->SetAttribute("KmaxBytes", UintegerValue(kmaxBytes));
    sw->SetAttribute("Pmax", DoubleValue(pmax));
    for (const auto& [selectedDscp, priority] : priorities)
    {
        sw->SetDscpPriority(selectedDscp, priority);
    }
    sw->SetAttribute("InPortProcessingDelay", TimeValue(NanoSeconds(switchDelayNs)));
    sw->AddRoute(Ipv4Address("10.0.0.1"), swLeft, Mac48Address::ConvertFrom(left->GetAddress()));
    sw->AddRoute(Ipv4Address("10.0.0.2"), swRight, Mac48Address::ConvertFrom(right->GetAddress()));
    auto requester = helper.InstallEndpoint(source,
                                            left,
                                            Ipv4Address("10.0.0.1"),
                                            Mac48Address::ConvertFrom(swLeft->GetAddress()));
    auto responder = helper.InstallEndpoint(target,
                                            right,
                                            Ipv4Address("10.0.0.2"),
                                            Mac48Address::ConvertFrom(swRight->GetAddress()));
    for (auto service : {requester, responder})
    {
        service->SetAttribute("DcqcnEnabled", BooleanValue(dcqcnEnabled));
        service->SetAttribute("InitialRate", DataRateValue(initialRate));
        service->SetAttribute("CnpInterval", TimeValue(NanoSeconds(cnpIntervalNs)));
        service->SetAttribute("RateIncreaseTimer", TimeValue(NanoSeconds(rateIncreaseTimerNs)));
        service->SetAttribute("AlphaUpdateInterval", TimeValue(NanoSeconds(alphaUpdateIntervalNs)));
        service->SetAttribute("AlphaGain", DoubleValue(alphaGain));
        service->SetAttribute("ByteCounterThreshold", UintegerValue(byteCounterThreshold));
        service->SetAttribute("FastRecoveryLimit", UintegerValue(fastRecoveryLimit));
        service->SetAttribute("RateAi", DataRateValue(rateAi));
        service->SetAttribute("HyperAiRate", DataRateValue(hyperAiRate));
        for (const auto& [selectedDscp, priority] : priorities)
        {
            service->SetDscpPriority(selectedDscp, priority);
        }
    }
    requester->SetAttribute("RetryTimeout", TimeValue(NanoSeconds(retryTimeoutNs)));
    requester->SetAttribute("PathMtu", UintegerValue(pathMtu));
    responder->SetAttribute("PathMtu", UintegerValue(pathMtu));
    auto qp = requester->CreateQueuePair(3, Ipv4Address("10.0.0.2"), psn);
    auto peer = responder->CreateQueuePair(qp->GetQpn(), Ipv4Address("10.0.0.1"), 0, psn);
    for (auto connection : {qp, peer})
    {
        connection->SetAttribute("Dscp", UintegerValue(dscp));
        connection->SetAttribute("AckDscp", IntegerValue(ackDscp));
        connection->SetAttribute("CnpDscp", IntegerValue(cnpDscp));
    }
    responder->SetAttribute("ExecutionDelay", TimeValue(NanoSeconds(executionDelayNs)));
    uint32_t completed = 0;
    requester->SetCompletionCallback(RoceTransportService::CompletionCallback(
        [&completed, &operation](const RoceCompletion& completion) {
            if (completion.status == RoceCompletionStatus::SUCCESS)
            {
                ++completed;
                std::cout << operation << " completed qpn=" << completion.qpn
                          << " wr=" << completion.workRequestId << " bytes=" << completion.bytes
                          << " time_ns=" << Simulator::Now().GetNanoSeconds() << '\n';
            }
        }));
    Simulator::ScheduleWithContext(source->GetId(), NanoSeconds(100), [=]() {
        bool accepted =
            operation == "CAS" ? requester->CompareSwap(qp->GetQpn(),
                                                        1,
                                                        0x1000,
                                                        0,
                                                        compareData.value_or(0),
                                                        swapAddData.value_or(1))
            : operation == "FAA"
                ? requester->FetchAdd(qp->GetQpn(), 1, 0x1000, 0, swapAddData.value_or(1))
            : operation == "READ"
                ? requester->Read(qp->GetQpn(), 1, 0x1000, 0, readBytes.value_or(payloadBytes))
            : operation == "SEND"
                ? requester->Send(qp->GetQpn(), 1, Create<Packet>(payloadBytes))
                : requester->Write(qp->GetQpn(), 1, 0x1000, 0, Create<Packet>(payloadBytes));
        NS_ABORT_MSG_IF(!accepted, "RoCE submission rejected");
    });
    Simulator::Run();
    bool success = completed == 1;
    Simulator::Destroy();
    return success ? 0 : 1;
}
