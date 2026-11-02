// SPDX-License-Identifier: GPL-2.0-only
#include "roce-case-runner.h"

#include "roce-case-fault-link.h"
#include "roce-case-flow-stats.h"

#include "ns3/boolean.h"
#include "ns3/command-line.h"
#include "ns3/double.h"
#include "ns3/global-value.h"
#include "ns3/integer.h"
#include "ns3/node.h"
#include "ns3/roce-network-helper.h"
#include "ns3/string.h"
#include "ns3/uinteger.h"

#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <optional>
#include <set>
#include <sstream>
#include <string>
#include <tuple>
#include <vector>

#ifdef NS3_MPI
#include "ns3/mpi-interface.h"
#endif
#ifdef NS3_MTP
#include "ns3/mtp-interface.h"
#endif

using namespace ns3;

namespace
{
struct Work
{
    uint32_t source{0}, peer{1}, qpn{3}, peerQpn{3};
    uint64_t id{1};
    std::string operation{"WRITE"};
    uint32_t bytes{5}, dscp{0}, completedBytes{0};
    uint64_t start{100};
    bool submitted{false}, accepted{false}, finished{false};
    RoceCompletionStatus status{RoceCompletionStatus::ABORTED};
    int64_t finish{0};
};

struct PortStats
{
    uint64_t frames{0}, frameBytes{0}, wireNs{0}, pauses{0};
    int64_t firstTxNs{-1};   //!< First frame start, or -1 for an idle port (ns).
    int64_t lastTxEndNs{-1}; //!< Last frame serialization end, or -1 for an idle port (ns).
    int64_t firstPfcAssertNs{-1}, firstPfcResumeNs{-1};
    uint64_t pauseEpisodes{0}, pausedPriorityNs{0};
    std::array<std::optional<int64_t>, 8> pauseStarts;
    std::array<int64_t, 8> pauseDeadlines{};
    DataRate rate;

    void Tx(Ptr<const Packet> frame)
    {
        ++frames;
        frameBytes += frame->GetSize();
        const auto duration = rate.CalculateBytesTxTime(frame->GetSize() + 20).GetNanoSeconds();
        const auto now = Simulator::Now().GetNanoSeconds();
        if (firstTxNs < 0)
        {
            firstTxNs = now;
        }
        lastTxEndNs = now + duration;
        wireNs += duration;
    }

    void Pfc(uint8_t priority, uint16_t quanta, Time deadline)
    {
        const auto now = Simulator::Now().GetNanoSeconds();
        pauses += quanta != 0;
        auto& eventTime = quanta != 0 ? firstPfcAssertNs : firstPfcResumeNs;
        if (eventTime < 0)
        {
            eventTime = now;
        }
        auto& start = pauseStarts.at(priority);
        if (quanta != 0)
        {
            if (!start)
            {
                start = now;
                ++pauseEpisodes;
            }
            pauseDeadlines.at(priority) = deadline.GetNanoSeconds();
        }
        else if (start)
        {
            pausedPriorityNs += now - *start;
            start.reset();
        }
    }

    uint64_t PausedPriorityNs(int64_t now) const
    {
        auto total = pausedPriorityNs;
        for (uint32_t i = 0; i < pauseStarts.size(); ++i)
        {
            if (pauseStarts[i])
            {
                total += std::max<int64_t>(0, std::min(now, pauseDeadlines[i]) - *pauseStarts[i]);
            }
        }
        return total;
    }
};

struct EndpointStats
{
    uint32_t node{0};
    uint64_t executions{0}, cnpRx{0}, rateCuts{0}, badContext{0};
    uint64_t lineRate{0};
    uint32_t worker{0};
    int64_t firstCnpTxNs{-1}, firstCnpRxNs{-1}, firstRateCutNs{-1};

    void CheckOwner()
    {
        badContext += Simulator::GetContext() != node;
#ifdef NS3_MTP
        if (MtpInterface::isEnabled())
        {
            worker = MtpInterface::GetSystem()->GetSystemId();
            badContext += worker != MtpInterface::RequireNodeLocalLpId(node);
        }
#endif
    }

    void Executed(uint32_t, uint32_t)
    {
        CheckOwner();
        ++executions;
    }

    void Cnp(uint32_t, bool tx)
    {
        CheckOwner();
        cnpRx += !tx;
        auto& eventTime = tx ? firstCnpTxNs : firstCnpRxNs;
        if (eventTime < 0)
        {
            eventTime = Simulator::Now().GetNanoSeconds();
        }
    }

    void Rate(uint32_t, double, uint64_t current, uint64_t)
    {
        CheckOwner();
        rateCuts += current < lineRate;
        if (current < lineRate && firstRateCutNs < 0)
        {
            firstRateCutNs = Simulator::Now().GetNanoSeconds();
        }
    }
};

struct SwitchStats
{
    uint64_t marks{0};
    uint64_t peakIngressQueueBytes{0};
    int64_t firstMarkNs{-1};
    uint64_t firstMarkBacklogBytes{0};
    std::map<uint32_t, uint64_t> drops;

    void Ingress(uint32_t, uint32_t, uint64_t bytes)
    {
        peakIngressQueueBytes = std::max(peakIngressQueueBytes, bytes);
    }

    void Mark(uint32_t, uint32_t, uint64_t backlogBytes, double)
    {
        ++marks;
        if (firstMarkNs < 0)
        {
            firstMarkNs = Simulator::Now().GetNanoSeconds();
            firstMarkBacklogBytes = backlogBytes;
        }
    }

    void Drop(Ptr<const Packet>, uint32_t reason)
    {
        ++drops[reason];
    }
};

const char*
StatusName(RoceCompletionStatus status)
{
    switch (status)
    {
    case RoceCompletionStatus::SUCCESS:
        return "SUCCESS";
    case RoceCompletionStatus::EXECUTION_ERROR:
        return "EXECUTION_ERROR";
    case RoceCompletionStatus::RETRY_EXHAUSTED:
        return "RETRY_EXHAUSTED";
    case RoceCompletionStatus::ABORTED:
        return "ABORTED";
    }
    return "UNKNOWN";
}

bool
IsOperation(const std::string& op)
{
    return op == "WRITE" || op == "SEND" || op == "READ" || op == "CAS" || op == "FAA";
}

bool
ReadWorkload(const std::string& path, uint32_t endpoints, uint64_t stop, std::vector<Work>& works)
{
    std::ifstream input(path);
    if (!input)
    {
        std::cerr << "cannot open " << path << '\n';
        return false;
    }
    std::string line;
    while (std::getline(input, line))
    {
        if (line.empty() || line[0] == '#')
        {
            continue;
        }
        std::istringstream row(line);
        std::vector<std::string> fields;
        for (std::string field; row >> field;)
        {
            fields.push_back(field);
        }
        if (fields.size() != 9)
        {
            std::cerr << "workload requires 9 columns\n";
            return false;
        }
        uint64_t values[9]{};
        for (size_t i = 0; i < fields.size(); ++i)
        {
            if (i == 5)
            {
                continue;
            }
            auto result =
                std::from_chars(fields[i].data(), fields[i].data() + fields[i].size(), values[i]);
            if (result.ec != std::errc{} || result.ptr != fields[i].data() + fields[i].size())
            {
                std::cerr << "invalid workload integer\n";
                return false;
            }
        }
        if (values[0] >= endpoints || values[1] >= endpoints || values[0] == values[1] ||
            values[2] < 3 || values[2] > 0xfffffe || values[3] < 3 || values[3] > 0xfffffe ||
            values[6] > UINT32_MAX || values[7] > 63 || values[8] >= stop ||
            !IsOperation(fields[5]) ||
            ((fields[5] == "CAS" || fields[5] == "FAA") && values[6] != 8))
        {
            std::cerr << "invalid workload endpoint/QPN/operation/size/DSCP/time\n";
            return false;
        }
        Work work;
        work.source = values[0];
        work.peer = values[1];
        work.qpn = values[2];
        work.peerQpn = values[3];
        work.id = values[4];
        work.operation = fields[5];
        work.bytes = values[6];
        work.dscp = values[7];
        work.start = values[8];
        works.push_back(work);
    }
    return !works.empty();
}

// Full IPv4 datagram limits; PMTU is the transport payload segment size.
uint32_t
RequiredMtu(const Work& work, uint32_t pmtu)
{
    const uint32_t segment = std::min(work.bytes, pmtu);
    const uint32_t padded = (segment + 3) / 4 * 4;
    if (work.operation == "CAS" || work.operation == "FAA")
    {
        return 72;
    }
    if (work.operation == "READ")
    {
        return std::max(60u, padded + 48);
    }
    return padded + (work.operation == "WRITE" ? 60 : 44);
}
} // namespace

int
ns3::RunRoceCaseRunner(int argc, char* argv[])
{
    std::string casePath, execution = "SERIAL", flowStatsFile;
    uint64_t flowBinNs = 10000;
    uint32_t mtpThreads = 2;
    CommandLine cmd(__FILE__);
    cmd.AddValue("case-path", "RoCE operation case directory containing roce.conf", casePath);
    cmd.AddValue("execution",
                 "SERIAL, MTP, MPI (2 ranks), or HYBRID (2 ranks with MTP)",
                 execution);
    cmd.AddValue("mtp-threads", "Worker threads per process for MTP/HYBRID", mtpThreads);
    cmd.AddValue("flow-stats-file",
                 "Optional sparse unique-arrival WRITE payload CSV (SERIAL)",
                 flowStatsFile);
    cmd.AddValue("flow-bin-ns", "Receiver throughput bin width in ns", flowBinNs);
    cmd.Parse(argc, argv);
    uint32_t payloadBytes = 5, psn = 0x040506, pathMtu = 4096;
    std::optional<uint32_t> readBytes;
    std::optional<uint64_t> compareData, swapAddData;
    std::string operation = "WRITE";
    uint32_t executionDelayNs = 50, linkDelayNs = 7, switchDelayNs = 11, retryTimeoutNs = 1000;
    std::string rate = "8Gbps", uplinkRate, workload, fault = "NONE";
    uint32_t sourceCount = 1, portMtu = 9000, egressQueueBytes = 0, stopTimeNs = 2000000;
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
        if (key == "Workload" || key == "UplinkDataRate" || key == "Fault")
        {
            (key == "Workload" ? workload : key == "Fault" ? fault : uplinkRate) = value;
            continue;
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
        else if (key == "SourceCount")
        {
            sourceCount = parsed;
        }
        else if (key == "PortMtu")
        {
            portMtu = parsed;
        }
        else if (key == "EgressQueueBytes")
        {
            egressQueueBytes = parsed;
        }
        else if (key == "StopTimeNs")
        {
            stopTimeNs = parsed;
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
    if (sourceCount == 0 || sourceCount > 253 || portMtu < 68 || portMtu > 65535 ||
        stopTimeNs <= 100)
    {
        std::cerr << "SourceCount must be 1..253, PortMtu 68..65535, StopTimeNs > 100\n";
        return 1;
    }
    DataRateValue parsedRate;
    if (!parsedRate.DeserializeFromString(rate, MakeDataRateChecker()) ||
        parsedRate.Get().GetBitRate() == 0)
    {
        std::cerr << "invalid DataRate\n";
        return 1;
    }
    if (uplinkRate.empty())
    {
        uplinkRate = rate;
    }
    if (!parsedRate.DeserializeFromString(uplinkRate, MakeDataRateChecker()) ||
        parsedRate.Get().GetBitRate() == 0)
    {
        std::cerr << "invalid UplinkDataRate\n";
        return 1;
    }
    if (pfcXonBytes >= pfcXoffBytes ||
        (pfcEnabled &&
         NanoSeconds(pfcRefreshIntervalNs) >=
             DataRate(std::max(DataRate(rate).GetBitRate(), DataRate(uplinkRate).GetBitRate()))
                 .CalculateBytesTxTime(uint64_t{64} * pfcQuanta)))
    {
        std::cerr << "PFC requires Xon < Xoff and refresh interval < pause duration\n";
        return 1;
    }
    std::vector<Work> works;
    if (workload.empty())
    {
        Work work;
        work.peer = sourceCount;
        work.operation = operation;
        work.dscp = dscp;
        work.bytes = operation == "READ"                          ? readBytes.value_or(payloadBytes)
                     : (operation == "CAS" || operation == "FAA") ? 8
                                                                  : payloadBytes;
        works.push_back(work);
    }
    else if (!ReadWorkload(casePath + "/" + workload, sourceCount + 1, stopTimeNs, works))
    {
        return 1;
    }
    using Key = std::pair<uint32_t, uint32_t>;
    std::ofstream flowOutput;
    if (!flowStatsFile.empty())
    {
        for (const auto& work : works)
        {
            if (execution != "SERIAL" || flowBinNs == 0 || work.operation != "WRITE")
            {
                std::cerr << "flow stats require SERIAL, positive bin width and WRITE operations\n";
                return 1;
            }
        }
        flowOutput.open(flowStatsFile);
        if (!flowOutput)
        {
            std::cerr << "cannot open flow stats file\n";
            return 1;
        }
    }
    using Peer = std::tuple<uint32_t, uint32_t, uint32_t>;
    std::map<Key, Peer> connections;
    std::set<std::tuple<uint32_t, uint32_t, uint64_t>> identities;
    for (const auto& work : works)
    {
        if (RequiredMtu(work, pathMtu) > portMtu)
        {
            std::cerr << "known path MTU exceeded: required=" << RequiredMtu(work, pathMtu)
                      << " PortMtu=" << portMtu << '\n';
            return 1;
        }
        if (!identities.emplace(work.source, work.qpn, work.id).second)
        {
            std::cerr << "duplicate workload WR identity\n";
            return 1;
        }
        for (auto entry :
             {std::make_pair(Key{work.source, work.qpn}, Peer{work.peer, work.peerQpn, work.dscp}),
              std::make_pair(Key{work.peer, work.peerQpn}, Peer{work.source, work.qpn, work.dscp})})
        {
            auto [it, inserted] = connections.emplace(entry);
            if (!inserted && it->second != entry.second)
            {
                std::cerr << "conflicting QP peer or DSCP\n";
                return 1;
            }
        }
    }
    const std::set<std::string> faults{"NONE",
                                       "TTL",
                                       "NO_ROUTE",
                                       "DROP_DATA",
                                       "DUPLICATE_DATA",
                                       "REORDER_DATA",
                                       "REORDER_RESPONSE",
                                       "REORDER_CONTROL",
                                       "REORDER_CNP"};
    if (!faults.count(fault))
    {
        std::cerr << "unknown Fault\n";
        return 1;
    }
    if (fault != "NONE" && fault != "NO_ROUTE" && works.front().source != 0)
    {
        std::cerr << "link Fault requires the first workload source to be endpoint 0\n";
        return 1;
    }
    Ptr<RoceCaseFaultLink<>> faultLink;
    const bool mpiMode = execution == "MPI" || execution == "HYBRID";
    const bool mtpMode = execution == "MTP" || execution == "HYBRID";
    if ((execution != "SERIAL" && execution != "MTP" && !mpiMode) || mtpThreads == 0 ||
        ((mpiMode || mtpMode) && linkDelayNs == 0))
    {
        std::cerr << "invalid execution mode/threads or nonpositive parallel link delay\n";
        return 1;
    }
#ifndef NS3_MPI
    if (mpiMode)
    {
        std::cerr << "MPI support is not built\n";
        return 1;
    }
#endif
#ifndef NS3_MTP
    if (mtpMode)
    {
        std::cerr << "MTP support is not built\n";
        return 1;
    }
#else
    if (execution == "HYBRID")
    {
        MtpInterface::Enable(mtpThreads);
    }
    else if (execution == "MTP")
    {
        MtpInterface::Enable(mtpThreads, sourceCount + 2);
    }
#endif
    uint32_t rank = 0;
#ifdef NS3_MPI
    if (mpiMode)
    {
        StringValue simulatorType;
        GlobalValue::GetValueByName("SimulatorImplementationType", simulatorType);
        if (simulatorType.Get() == "ns3::NullMessageSimulatorImpl")
        {
            std::cerr << "RoCE example management requires granted-time-window MPI\n";
            return 1;
        }
        MpiInterface::Enable(&argc, &argv);
        rank = MpiInterface::GetSystemId();
        if (MpiInterface::GetSize() != 2)
        {
            std::cerr << "MPI/HYBRID require exactly 2 ranks\n";
            MpiInterface::Disable();
            return 1;
        }
    }
#endif
    RoceNetworkHelper helper;
    std::vector<Ptr<Node>> nodes;
    for (uint32_t i = 0; i <= sourceCount; ++i)
    {
        nodes.push_back(CreateObject<Node>(mpiMode   ? (i == sourceCount ? 1 : 0)
                                           : mtpMode ? i + 1
                                                     : 0));
    }
    auto swNode = CreateObject<Node>(execution == "MTP" ? sourceCount + 2 : 0);
    auto local = [&](uint32_t endpoint) {
        return !mpiMode || nodes[endpoint]->GetSystemId() == rank;
    };
    std::vector<Ptr<RoceNetDevice>> ports, switchPorts;
    std::vector<Ptr<RoceTransportService>> services;
    for (uint32_t i = 0; i <= sourceCount; ++i)
    {
        DataRate linkRate(i == sourceCount ? rate : uplinkRate);
        auto port = helper.AddPort(nodes[i], Mac48Address::Allocate(), linkRate);
        auto switchPort = helper.AddPort(swNode, Mac48Address::Allocate(), linkRate);
        port->SetMtu(portMtu);
        switchPort->SetMtu(portMtu);
        if (i == 0 && fault != "NONE" && fault != "NO_ROUTE")
        {
            faultLink = CreateObject<RoceCaseFaultLink<>>();
            faultLink->fault = fault;
            faultLink->selectedQpn = (fault == "REORDER_RESPONSE" || fault == "REORDER_CONTROL" ||
                                      fault == "REORDER_CNP")
                                         ? works.front().qpn
                                         : works.front().peerQpn;
            faultLink->SetAttribute("Delay", TimeValue(NanoSeconds(linkDelayNs)));
            port->Attach(faultLink);
            switchPort->Attach(faultLink);
        }
        else
        {
            helper.Connect(port, switchPort, NanoSeconds(linkDelayNs));
        }
        port->SetPfcEnabled(pfcEnabled);
        if (egressQueueBytes)
        {
            switchPort->GetEgressQueue()->SetAttribute("MaxEgressBytes",
                                                       UintegerValue(egressQueueBytes));
        }
        ports.push_back(port);
        switchPorts.push_back(switchPort);
    }
    auto sw = helper.InstallSwitch(swNode);
    sw->SetAttribute("PfcMode", StringValue(pfcMode));
    sw->SetAttribute("PfcXoffBytes", UintegerValue(pfcXoffBytes));
    sw->SetAttribute("PfcXonBytes", UintegerValue(pfcXonBytes));
    sw->SetAttribute("PfcQuanta", UintegerValue(pfcQuanta));
    sw->SetAttribute("PfcRefreshInterval", TimeValue(NanoSeconds(pfcRefreshIntervalNs)));
    sw->SetPfcEnabled(pfcEnabled);
    sw->SetAttribute("EcnEnabled", BooleanValue(ecnEnabled));
    sw->SetAttribute("KminBytes", UintegerValue(kminBytes));
    sw->SetAttribute("KmaxBytes", UintegerValue(kmaxBytes));
    sw->SetAttribute("Pmax", DoubleValue(pmax));
    for (const auto& [selectedDscp, priority] : priorities)
    {
        sw->SetDscpPriority(selectedDscp, priority);
    }
    sw->SetAttribute("InPortProcessingDelay", TimeValue(NanoSeconds(switchDelayNs)));
    for (uint32_t i = 0; i <= sourceCount; ++i)
    {
        Ipv4Address ip(0x0a000001 + i);
        if (fault != "NO_ROUTE" || i != sourceCount)
        {
            sw->AddRoute(ip, switchPorts[i], Mac48Address::ConvertFrom(ports[i]->GetAddress()));
        }
        services.push_back(
            helper.InstallEndpoint(nodes[i],
                                   ports[i],
                                   ip,
                                   Mac48Address::ConvertFrom(switchPorts[i]->GetAddress())));
    }
    for (auto service : services)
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
    std::map<Key, Ptr<RoceQueuePair>> qps;
    for (auto service : services)
    {
        service->SetAttribute("RetryTimeout", TimeValue(NanoSeconds(retryTimeoutNs)));
        service->SetAttribute("PathMtu", UintegerValue(pathMtu));
        service->SetAttribute("ExecutionDelay", TimeValue(NanoSeconds(executionDelayNs)));
    }
    for (const auto& [key, peer] : connections)
    {
        auto [endpoint, qpn] = key;
        auto [other, peerQpn, selectedDscp] = peer;
        auto qp = services[endpoint]->CreateQueuePair(qpn,
                                                      peerQpn,
                                                      Ipv4Address(0x0a000001 + other),
                                                      psn,
                                                      psn);
        NS_ABORT_MSG_IF(!qp, "invalid preconfigured QP");
        qp->SetAttribute("Dscp", UintegerValue(selectedDscp));
        qp->SetAttribute("AckDscp", IntegerValue(ackDscp));
        qp->SetAttribute("CnpDscp", IntegerValue(cnpDscp));
        qps[key] = qp;
    }
    // The driver owns both ends of every planned pair. Each terminal request
    // notifies both owners; only the last planned use closes admission. Retained
    // replay records drain under their existing timers before explicit release.
    std::vector<EndpointStats> endpointStats(nodes.size());
    std::map<Key, uint32_t> remaining;
    std::vector<uint32_t> released(nodes.size(), 0);
    for (const auto& work : works)
    {
        ++remaining[{work.source, work.qpn}];
        ++remaining[{work.peer, work.peerQpn}];
    }
    std::function<void(uint32_t, uint32_t)> pollRelease, terminal;
    pollRelease = [&](uint32_t endpoint, uint32_t qpn) {
        endpointStats[endpoint].CheckOwner();
        auto qp = qps.at({endpoint, qpn});
        if (qp->IsIdle())
        {
            services[endpoint]->ReleaseClosedQueuePair(qpn);
            NS_ABORT_MSG_IF(services[endpoint]->CloseQueuePair(qpn), "closed QP was not released");
            ++released[endpoint];
        }
        else
        {
            Simulator::Schedule(MicroSeconds(1),
                                [&, endpoint, qpn]() { pollRelease(endpoint, qpn); });
        }
    };
    terminal = [&](uint32_t endpoint, uint32_t qpn) {
        endpointStats[endpoint].CheckOwner();
        auto& count = remaining.at({endpoint, qpn});
        NS_ABORT_MSG_IF(count == 0, "duplicate driver terminal notification");
        if (--count == 0)
        {
            NS_ABORT_MSG_IF(!services[endpoint]->CloseQueuePair(qpn), "QP close failed");
            pollRelease(endpoint, qpn);
        }
    };
#ifdef NS3_MPI
    if (mpiMode)
    {
        MpiInterface::SetCausalControlHandler([&](const auto& record) {
            NS_ABORT_MSG_IF(record.protocol != 0x524f4345, "unexpected example management message");
            terminal(record.payload[0], record.payload[1]);
        });
    }
#endif
    auto notifyTerminal = [&](const Work& work) {
        terminal(work.source, work.qpn);
#ifdef NS3_MPI
        if (mpiMode && !local(work.peer))
        {
            ParallelCommunicationInterface::CausalControlRecord record;
            record.targetNodeId = nodes[work.peer]->GetId();
            record.protocol =
                0x524f4345; // driver management only, outside the modeled Ethernet network
            record.visibleTs =
                (Simulator::Now() + MpiInterface::GetCausalControlLookAhead()).GetTimeStep();
            record.orderKey = work.id;
            record.payload[0] = work.peer;
            record.payload[1] = work.peerQpn;
            MpiInterface::SendCausalControl(record);
            return;
        }
#endif
        Time delay = NanoSeconds(1);
#ifdef NS3_MTP
        if (mtpMode)
        {
            delay = MtpInterface::GetCausalDeliveryDelay(nodes[work.peer]->GetId());
        }
#endif
        Simulator::ScheduleWithContext(
            nodes[work.peer]->GetId(),
            delay,
            [&, endpoint = work.peer, qpn = work.peerQpn]() { terminal(endpoint, qpn); });
    };
    std::vector<RoceCaseFlowStats> flowStats(ports.size());
    if (!flowStatsFile.empty())
    {
        for (const auto& work : works)
        {
            auto& observer = flowStats[work.peer];
            observer.binNs = flowBinNs;
            auto& flow = observer.flows[{0x0a000001u + work.source, work.peerQpn}];
            flow.source = work.source;
            flow.sourceQpn = work.qpn;
            flow.destination = work.peer;
            flow.destinationQpn = work.peerQpn;
        }
        for (uint32_t i = 0; i < ports.size(); ++i)
        {
            ports[i]->TraceConnectWithoutContext(
                "PhyRxEnd",
                MakeCallback(&RoceCaseFlowStats::Receive, &flowStats[i]));
        }
    }
    std::vector<PortStats> stats(ports.size() * 2);
    bool observing = true;
    SwitchStats switchStats;
    sw->TraceConnectWithoutContext("EcnMarked", MakeCallback(&SwitchStats::Mark, &switchStats));
    sw->TraceConnectWithoutContext("Drop", MakeCallback(&SwitchStats::Drop, &switchStats));
    sw->GetQueueManager()->TraceConnectWithoutContext(
        "IngressQueueOccupancyBytes",
        MakeCallback(&SwitchStats::Ingress, &switchStats));
    for (uint32_t i = 0; i < ports.size(); ++i)
    {
        for (auto [device, index] :
             {std::make_pair(ports[i], i * 2), std::make_pair(switchPorts[i], i * 2 + 1)})
        {
            stats[index].rate = device->GetDataRate();
            device->TraceConnectWithoutContext("PhyTxBegin",
                                               MakeCallback(&PortStats::Tx, &stats[index]));
            device->TraceConnectWithoutContext("PfcState",
                                               MakeCallback(&PortStats::Pfc, &stats[index]));
        }
        auto& es = endpointStats[i];
        es.node = nodes[i]->GetId();
        es.lineRate = ports[i]->GetDataRate().GetBitRate();
        services[i]->TraceConnectWithoutContext("ExecutionCompleted",
                                                MakeCallback(&EndpointStats::Executed, &es));
        services[i]->TraceConnectWithoutContext("Cnp", MakeCallback(&EndpointStats::Cnp, &es));
        services[i]->TraceConnectWithoutContext("DcqcnRate",
                                                MakeCallback(&EndpointStats::Rate, &es));
        services[i]->SetCompletionCallback(
            RoceTransportService::CompletionCallback([&, i](const RoceCompletion& completion) {
                if (!observing)
                {
                    return;
                }
                endpointStats[i].CheckOwner();
                auto found = std::find_if(works.begin(), works.end(), [&](const Work& work) {
                    return work.source == i && work.qpn == completion.qpn &&
                           work.id == completion.workRequestId;
                });
                NS_ABORT_MSG_IF(found == works.end() || found->finished,
                                "unexpected/duplicate completion");
                found->completedBytes = completion.bytes;
                found->finished = true;
                found->status = completion.status;
                found->finish = Simulator::Now().GetNanoSeconds();
                notifyTerminal(*found);
            }));
    }
    // Each callback writes only the work and counters owned by its endpoint.
    for (size_t i = 0; i < works.size(); ++i)
    {
        if (!local(works[i].source))
        {
            continue;
        }
        Simulator::ScheduleWithContext(
            nodes[works[i].source]->GetId(),
            NanoSeconds(works[i].start),
            [&, i]() {
                auto& work = works[i];
                endpointStats[work.source].CheckOwner();
                auto service = services[work.source];
                work.submitted = true;
                work.accepted =
                    work.operation == "CAS" ? service->CompareSwap(work.qpn,
                                                                   work.id,
                                                                   0x1000,
                                                                   0,
                                                                   compareData.value_or(0),
                                                                   swapAddData.value_or(1))
                    : work.operation == "FAA"
                        ? service->FetchAdd(work.qpn, work.id, 0x1000, 0, swapAddData.value_or(1))
                    : work.operation == "READ"
                        ? service->Read(work.qpn, work.id, 0x1000, 0, work.bytes)
                    : work.operation == "SEND"
                        ? service->Send(work.qpn, work.id, Create<Packet>(work.bytes))
                        : service->Write(work.qpn, work.id, 0x1000, 0, Create<Packet>(work.bytes));
                if (!work.accepted)
                {
                    notifyTerminal(work);
                }
            });
    }
    Simulator::Stop(NanoSeconds(stopTimeNs));
    Simulator::Run();
    observing = false;
    if (!flowStatsFile.empty())
    {
        flowOutput << "bin_start_ns,bin_end_ns,source,source_qpn,destination,destination_qpn,"
                      "unique_payload_bytes,duplicate_payload_bytes\n";
        for (const auto& observer : flowStats)
        {
            observer.Write(flowOutput);
        }
        flowOutput.flush();
    }
    std::ostringstream report;
    bool success = true, drained = true;
    for (const auto& work : works)
    {
        if (!local(work.source))
        {
            continue;
        }
        const char* status = !work.submitted  ? "NOT_SUBMITTED"
                             : !work.accepted ? "REJECTED"
                             : !work.finished ? "STALLED"
                                              : StatusName(work.status);
        success &= work.accepted && work.finished && work.status == RoceCompletionStatus::SUCCESS;
        drained &= work.accepted && work.finished;
        if (workload.empty() && work.finished && work.status == RoceCompletionStatus::SUCCESS)
        {
            report << work.operation << " completed qpn=" << work.qpn << " wr=" << work.id
                   << " bytes=" << work.bytes << " time_ns=" << work.finish << '\n';
        }
        report << "RESULT endpoint=" << work.source << " qpn=" << work.qpn << " wr=" << work.id
               << " operation=" << work.operation << " status=" << status
               << " submit_ns=" << work.start << " finish_ns=" << work.finish
               << " fct_ns=" << (work.finished ? work.finish - int64_t(work.start) : -1)
               << " completed_bytes=" << work.completedBytes << " payload_bytes=" << work.bytes
               << '\n';
    }
    for (const auto& [key, qp] : qps)
    {
        if (!local(key.first))
        {
            continue;
        }
        drained &= qp->IsIdle() && remaining.at(key) == 0;
    }
    for (uint32_t i = 0; i < stats.size(); ++i)
    {
        if (mpiMode && ((i % 2 == 0 && !local(i / 2)) || (i % 2 != 0 && rank != 0)))
        {
            continue;
        }
        const auto& port = stats[i];
        report << "PORT index=" << i << " frames=" << port.frames
               << " frame_bytes=" << port.frameBytes
               << " wire_bytes=" << port.frameBytes + 20 * port.frames
               << " wire_time_ns=" << port.wireNs << " pfc_pauses=" << port.pauses
               << " rate_bps=" << port.rate.GetBitRate() << " first_tx_ns=" << port.firstTxNs
               << " last_tx_end_ns=" << port.lastTxEndNs
               << " pfc_pause_episodes=" << port.pauseEpisodes << " pfc_paused_priority_ns="
               << port.PausedPriorityNs(Simulator::Now().GetNanoSeconds()) << '\n';
    }
    for (uint32_t i = 0; i < endpointStats.size(); ++i)
    {
        if (!local(i))
        {
            continue;
        }
        const auto& es = endpointStats[i];
        const auto expected = std::count_if(qps.begin(), qps.end(), [i](const auto& entry) {
            return entry.first.first == i;
        });
        drained &= released[i] == expected;
        success &= es.badContext == 0;
        report << "ENDPOINT index=" << i << " executions=" << es.executions
               << " cnp_rx=" << es.cnpRx << " rate_cuts=" << es.rateCuts << " worker=" << es.worker
               << " owner_errors=" << es.badContext << " released=" << released[i] << '\n';
    }
    if (!mpiMode || rank == 0)
    {
        report << "SWITCH ecn_marks=" << switchStats.marks
               << " peak_ingress_queue_bytes=" << switchStats.peakIngressQueueBytes;
        for (const auto& [reason, count] : switchStats.drops)
        {
            report << " drop_" << reason << '=' << count;
        }
        report << '\n';
        auto firstEvent = [](const std::vector<int64_t>& times) {
            int64_t result = -1;
            for (int64_t time : times)
            {
                if (time >= 0 && (result < 0 || time < result))
                {
                    result = time;
                }
            }
            return result;
        };
        std::vector<int64_t> cnpTx, cnpRx, rateCut, pfcAssert, pfcResume;
        for (const auto& endpoint : endpointStats)
        {
            cnpTx.push_back(endpoint.firstCnpTxNs);
            cnpRx.push_back(endpoint.firstCnpRxNs);
            rateCut.push_back(endpoint.firstRateCutNs);
        }
        for (const auto& port : stats)
        {
            pfcAssert.push_back(port.firstPfcAssertNs);
            pfcResume.push_back(port.firstPfcResumeNs);
        }
        report << "TIMELINE first_mark_ns=" << switchStats.firstMarkNs
               << " first_mark_backlog_bytes=" << switchStats.firstMarkBacklogBytes
               << " first_cnp_tx_ns=" << firstEvent(cnpTx)
               << " first_cnp_rx_ns=" << firstEvent(cnpRx)
               << " first_rate_cut_ns=" << firstEvent(rateCut)
               << " first_pfc_assert_ns=" << firstEvent(pfcAssert)
               << " first_pfc_resume_ns=" << firstEvent(pfcResume) << '\n';
        if (faultLink)
        {
            report << "FAULT mode=" << fault << " hits=" << faultLink->hits
                   << " overtook=" << faultLink->overtook << '\n';
        }
    }
    int exitCode = success && drained && (flowStatsFile.empty() || flowOutput.good()) ? 0 : 1;
#ifdef NS3_MPI
    if (mpiMode)
    {
        int globalCode = 0;
        MPI_Allreduce(&exitCode, &globalCode, 1, MPI_INT, MPI_MAX, MpiInterface::GetCommunicator());
        exitCode = globalCode;
    }
#endif
#ifdef NS3_MPI
    if (mpiMode)
    {
        for (uint32_t writer = 0; writer < 2; ++writer)
        {
            if (rank == writer)
            {
                std::cout << report.str() << std::flush;
            }
            MPI_Barrier(MpiInterface::GetCommunicator());
        }
    }
    else
#endif
    {
        std::cout << report.str();
    }
    Simulator::Destroy();
#ifdef NS3_MPI
    if (mpiMode)
    {
        MpiInterface::SetCausalControlHandler({});
        MpiInterface::Disable();
    }
#endif
    return exitCode;
}
