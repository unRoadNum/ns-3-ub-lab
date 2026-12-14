// SPDX-License-Identifier: GPL-2.0-only

#include "../model/protocol/ub-rule-routing-row-cache.h"

#include "ns3/config.h"
#include "ns3/enum.h"
#include "ns3/simulator.h"
#include "ns3/test.h"
#include "ns3/ub-next-hop-index.h"
#include "ns3/ub-routing-process.h"
#include "ns3/ub-rule-routing.h"
#include "ns3/ub-switch.h"
#include "ns3/ub-utils.h"

#include <algorithm>
#include <atomic>
#include <barrier>
#include <csignal>
#include <cstdint>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <functional>
#include <future>
#include <limits>
#include <map>
#include <memory>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#ifndef _WIN32
#include <sys/wait.h>
#include <unistd.h>
#endif

using namespace ns3;

namespace
{

void
AppendUint16(std::string& output, uint16_t value)
{
    output.push_back(static_cast<char>(value));
    output.push_back(static_cast<char>(value >> 8));
}

void
AppendUint32(std::string& output, uint32_t value)
{
    for (uint32_t index = 0; index < 4; ++index)
    {
        output.push_back(static_cast<char>(value >> (index * 8)));
    }
}

void
AppendUint64(std::string& output, uint64_t value)
{
    for (uint32_t index = 0; index < 8; ++index)
    {
        output.push_back(static_cast<char>(value >> (index * 8)));
    }
}

uint32_t
CalculateFixtureCrc32(const std::string& bytes)
{
    uint32_t crc = 0xffffffffU;
    for (unsigned char byte : bytes)
    {
        crc ^= byte;
        for (uint32_t bit = 0; bit < 8; ++bit)
        {
            const uint32_t mask = 0U - (crc & 1U);
            crc = (crc >> 1) ^ (0xedb88320U & mask);
        }
    }
    return crc ^ 0xffffffffU;
}

void
ReplaceUint32(std::string& output, std::size_t offset, uint32_t value)
{
    for (uint32_t index = 0; index < 4; ++index)
    {
        output[offset + index] = static_cast<char>(value >> (index * 8));
    }
}

void
RewriteFixtureCrc32(std::string& artifact)
{
    constexpr std::size_t headerSize = 88;
    constexpr std::size_t crcOffset = 84;
    const std::string payload = artifact.substr(headerSize);
    ReplaceUint32(artifact, crcOffset, CalculateFixtureCrc32(payload));
}

std::string
BuildCompressedRoutingFixture(bool corruptChecksum = false,
                              uint32_t shortestCount = 2,
                              uint16_t firstShortestPort = 2,
                              uint64_t extraDeclaredPayloadBytes = 0,
                              uint16_t secondShortestPort = 3,
                              uint16_t nonShortestPort = 4)
{
    constexpr uint32_t nodeCount = 44;
    constexpr uint32_t invalid = UINT32_MAX;
    std::string payload;
    for (uint32_t nodeId = 0; nodeId < nodeCount; ++nodeId)
    {
        AppendUint32(payload, nodeId == 7 ? 0 : invalid);
    }
    for (uint32_t nodeId = 0; nodeId < nodeCount; ++nodeId)
    {
        AppendUint32(payload, nodeId == 42 ? 0 : invalid);
    }
    for (uint32_t address = 0; address < nodeCount * 256; ++address)
    {
        AppendUint32(payload, address == 42 * 256 + 2 ? 0 : invalid);
    }
    AppendUint32(payload, 0);
    AppendUint32(payload, 0);
    AppendUint32(payload, shortestCount);
    AppendUint32(payload, 1);
    AppendUint16(payload, firstShortestPort);
    AppendUint16(payload, secondShortestPort);
    AppendUint16(payload, nonShortestPort);
    payload.push_back(1);
    payload.push_back(1);

    std::string artifact("UBCRIDX\0", 8);
    AppendUint16(artifact, 1);
    AppendUint16(artifact, 0);
    AppendUint32(artifact, 0x01020304);
    AppendUint32(artifact, 88);
    AppendUint32(artifact, nodeCount);
    AppendUint32(artifact, 1);
    AppendUint32(artifact, 1);
    AppendUint32(artifact, 1);
    AppendUint32(artifact, 2);
    artifact.push_back(1);
    artifact.push_back(1);
    AppendUint16(artifact, 0);
    artifact.append(32, '\0');
    AppendUint64(artifact, payload.size() + extraDeclaredPayloadBytes);
    AppendUint32(artifact, CalculateFixtureCrc32(payload) ^ (corruptChecksum ? 1U : 0U));
    artifact += payload;
    return artifact;
}

std::vector<std::vector<bool>>
BuildFixtureConnectedPorts()
{
    std::vector<std::vector<bool>> ports(44, std::vector<bool>(16, false));
    ports[7][2] = true;
    ports[7][3] = true;
    ports[7][4] = true;
    return ports;
}

std::string
BuildStructuredTopologyPayload(uint32_t nodeCount,
                               const std::string& nodeLines,
                               uint32_t linkCount,
                               const std::string& linkLines,
                               const std::string& topologyRuleLines)
{
    std::stringstream payload;
    payload << "NS3_UB_STRUCTURED 5\n"
            << "NODES " << nodeCount << "\n"
            << nodeLines << "LINKS " << linkCount << "\n"
            << linkLines << "ROUTING_FINGERPRINT " << std::string(64, '0') << "\n"
            << "TABLE 0\n"
            << "PORT_GROUPS 0\n"
            << "RULES 0\n"
            << "RULE_RANGES 0\n"
            << topologyRuleLines << "END\n";
    return payload.str();
}

const std::string OWNERSHIP_NODE_LINES = "0 DEVICE 5 1ns 0ns 0\n"
                                         "1 DEVICE 4 1ns 0ns 0\n"
                                         "2 DEVICE 2 1ns 0ns 0\n"
                                         "3 DEVICE 3 1ns 0ns 0\n";

const std::string OWNERSHIP_LINK_LINES = "0 0 0 1 0 400Gbps 10ns\n"
                                         "1 0 1 1 1 400Gbps 10ns\n"
                                         "2 0 2 2 0 400Gbps 10ns\n"
                                         "3 2 1 3 0 400Gbps 10ns\n"
                                         "4 1 2 3 1 400Gbps 10ns\n"
                                         "5 0 3 3 2 400Gbps 10ns\n"
                                         "6 0 4 1 3 400Gbps 10ns\n";

const std::string OWNERSHIP_RULE_NODES = "0 HOST 2 0 0\n"
                                         "1 HOST 2 0 1\n"
                                         "2 HOST 2 1 0\n"
                                         "3 HOST 2 1 1\n";

struct ResidualShortestPathFixture
{
    std::vector<std::string> nodeTypes;
    std::vector<UbTopologyLink> links;
    std::vector<uint32_t> ruleHosts;
    std::string topologyRuleLines;
};

ResidualShortestPathFixture
BuildResidualShortestPathFixture()
{
    ResidualShortestPathFixture fixture{
        {"DEVICE",
         "DEVICE",
         "DEVICE",
         "DEVICE",
         "SWITCH",
         "SWITCH",
         "SWITCH",
         "SWITCH",
         "DEVICE",
         "DEVICE",
         "DEVICE",
         "DEVICE",
         "SWITCH",
         "SWITCH",
         "SWITCH",
         "SWITCH",
         "DEVICE",
         "DEVICE"},
        {},
        {0, 1, 2, 3, 8, 9, 10, 11},
        {},
    };
    fixture.links = {
        {0, 0, 4, 0, 0},
        {1, 0, 4, 1, 1},
        {2, 0, 5, 0, 2},
        {3, 0, 5, 1, 3},
        {4, 2, 6, 0, 4},
        {4, 3, 7, 0, 5},
        {5, 2, 6, 1, 6},
        {5, 3, 7, 1, 7},
        {8, 0, 12, 0, 8},
        {9, 0, 12, 1, 9},
        {10, 0, 13, 0, 10},
        {11, 0, 13, 1, 11},
        {12, 2, 14, 0, 12},
        {12, 3, 15, 0, 13},
        {13, 2, 14, 1, 14},
        {13, 3, 15, 1, 15},
        // Leaf-level residual shortcut and two parallel residual host/spine links.
        {4, 4, 12, 4, 16},
        {0, 1, 14, 2, 17},
        {0, 2, 14, 3, 18},
        // Host outside every topology rule and one isolated high-ID host.
        {16, 0, 4, 5, 19},
    };

    std::stringstream rules;
    rules << "TOPOLOGY_RULES 2\n"
          << "two-level-switch 0 0 8 8 0 1 2 3 4 5 6 7\n"
          << "0 HOST 3 0 0 0\n"
          << "1 HOST 3 0 0 1\n"
          << "2 HOST 3 0 1 0\n"
          << "3 HOST 3 0 1 1\n"
          << "4 SWITCH 3 1 0 0\n"
          << "5 SWITCH 3 1 1 0\n"
          << "6 SWITCH 3 2 0 0\n"
          << "7 SWITCH 3 2 1 0\n"
          << "two-level-switch 0 0 8 8 8 9 10 11 12 13 14 15\n"
          << "8 HOST 3 0 0 0\n"
          << "9 HOST 3 0 0 1\n"
          << "10 HOST 3 0 1 0\n"
          << "11 HOST 3 0 1 1\n"
          << "12 SWITCH 3 1 0 0\n"
          << "13 SWITCH 3 1 1 0\n"
          << "14 SWITCH 3 2 0 0\n"
          << "15 SWITCH 3 2 1 0\n";
    fixture.topologyRuleLines = rules.str();
    return fixture;
}

std::string
BuildResidualShortestPathPayload(const ResidualShortestPathFixture& fixture)
{
    std::vector<uint32_t> portCounts(fixture.nodeTypes.size(), 0);
    for (const auto& link : fixture.links)
    {
        portCounts[link.node1] =
            std::max(portCounts[link.node1], static_cast<uint32_t>(link.port1) + 1);
        portCounts[link.node2] =
            std::max(portCounts[link.node2], static_cast<uint32_t>(link.port2) + 1);
    }
    std::stringstream nodeLines;
    for (std::size_t nodeId = 0; nodeId < fixture.nodeTypes.size(); ++nodeId)
    {
        nodeLines << nodeId << " " << fixture.nodeTypes[nodeId] << " " << portCounts[nodeId]
                  << " 1ns 0ns 0\n";
    }
    std::stringstream linkLines;
    for (const auto& link : fixture.links)
    {
        linkLines << link.linkId << " " << link.node1 << " " << link.port1 << " " << link.node2
                  << " " << link.port2 << " 400Gbps 10ns\n";
    }
    return BuildStructuredTopologyPayload(fixture.nodeTypes.size(),
                                          nodeLines.str(),
                                          fixture.links.size(),
                                          linkLines.str(),
                                          fixture.topologyRuleLines);
}

std::shared_ptr<UbRuleRoutingTable>
BuildResidualRuleTable(const UbRuleRoutingCacheOptions& options)
{
    const auto fixture = BuildResidualShortestPathFixture();
    std::stringstream payload(BuildResidualShortestPathPayload(fixture));
    const auto config = utils::UbUtils::ReadStructuredTopologyConfig(payload);
    auto rules = std::make_shared<UbRuleRoutingTable>(options);
    for (const auto& link : config.links)
    {
        rules->AddTopologyLink({link.node1,
                                static_cast<uint16_t>(link.port1),
                                link.node2,
                                static_cast<uint16_t>(link.port2),
                                link.linkId});
    }
    for (const auto& rule : config.topologyRules)
    {
        rules->AddTopologyRule(rule);
    }
    rules->PrepareForLookup();
    return rules;
}

std::vector<uint32_t>
BuildPhysicalDistances(const std::vector<UbTopologyLink>& links,
                       uint32_t nodeCount,
                       uint32_t source)
{
    constexpr uint32_t unreachable = std::numeric_limits<uint32_t>::max();
    std::vector<uint32_t> distances(nodeCount, unreachable);
    distances[source] = 0;
    std::vector<uint32_t> pending{source};
    for (std::size_t cursor = 0; cursor < pending.size(); ++cursor)
    {
        const uint32_t current = pending[cursor];
        for (const auto& link : links)
        {
            const uint32_t peer = link.node1 == current   ? link.node2
                                  : link.node2 == current ? link.node1
                                                          : unreachable;
            if (peer != unreachable && distances[peer] == unreachable)
            {
                distances[peer] = distances[current] + 1;
                pending.push_back(peer);
            }
        }
    }
    return distances;
}

std::vector<bool>
BuildPhysicalUpstreamSources(const std::vector<UbTopologyLink>& links,
                             const std::vector<uint32_t>& destinationDistances,
                             const std::vector<uint32_t>& hostNodeIds)
{
    constexpr uint32_t unreachable = std::numeric_limits<uint32_t>::max();
    std::vector<bool> upstream(destinationDistances.size(), false);
    std::vector<uint32_t> pending;
    for (uint32_t hostNodeId : hostNodeIds)
    {
        if (destinationDistances[hostNodeId] != unreachable)
        {
            upstream[hostNodeId] = true;
            pending.push_back(hostNodeId);
        }
    }
    for (std::size_t cursor = 0; cursor < pending.size(); ++cursor)
    {
        const uint32_t current = pending[cursor];
        for (const auto& link : links)
        {
            const uint32_t peer = link.node1 == current   ? link.node2
                                  : link.node2 == current ? link.node1
                                                          : unreachable;
            if (peer != unreachable && !upstream[peer] &&
                destinationDistances[peer] + 1 == destinationDistances[current])
            {
                upstream[peer] = true;
                pending.push_back(peer);
            }
        }
    }
    return upstream;
}

std::vector<uint16_t>
BuildPhysicalNodeCandidates(const std::vector<UbTopologyLink>& links,
                            uint32_t source,
                            const std::vector<uint32_t>& destinationDistances)
{
    constexpr uint32_t unreachable = std::numeric_limits<uint32_t>::max();
    std::vector<uint16_t> candidates;
    if (destinationDistances[source] == unreachable || destinationDistances[source] == 0)
    {
        return candidates;
    }
    for (const auto& link : links)
    {
        uint32_t peer = unreachable;
        uint16_t localPort = 0;
        if (link.node1 == source)
        {
            peer = link.node2;
            localPort = link.port1;
        }
        else if (link.node2 == source)
        {
            peer = link.node1;
            localPort = link.port2;
        }
        if (peer != unreachable && destinationDistances[peer] != unreachable &&
            destinationDistances[peer] + 1 == destinationDistances[source])
        {
            candidates.push_back(localPort);
        }
    }
    std::sort(candidates.begin(), candidates.end());
    candidates.erase(std::unique(candidates.begin(), candidates.end()), candidates.end());
    return candidates;
}

std::vector<uint16_t>
BuildExpectedPhysicalPortCandidates(const std::vector<UbTopologyLink>& links,
                                    uint32_t nodeCount,
                                    uint32_t source,
                                    uint32_t destination,
                                    uint32_t destinationPort,
                                    const std::vector<uint32_t>& hostNodeIds)
{
    constexpr uint32_t unreachable = std::numeric_limits<uint32_t>::max();
    std::vector<uint16_t> expected;
    if (source >= nodeCount || destination >= nodeCount)
    {
        return expected;
    }
    uint32_t predecessor = 0;
    uint16_t predecessorPort = 0;
    bool foundEndpoint = false;
    for (const auto& link : links)
    {
        if (link.node1 == destination && link.port1 == destinationPort)
        {
            predecessor = link.node2;
            predecessorPort = link.port2;
            foundEndpoint = true;
            break;
        }
        if (link.node2 == destination && link.port2 == destinationPort)
        {
            predecessor = link.node1;
            predecessorPort = link.port1;
            foundEndpoint = true;
            break;
        }
    }
    if (!foundEndpoint)
    {
        return expected;
    }
    const auto predecessorDistances = BuildPhysicalDistances(links, nodeCount, predecessor);
    const auto destinationDistances = BuildPhysicalDistances(links, nodeCount, destination);
    if (predecessorDistances[source] == unreachable ||
        predecessorDistances[source] + 1 != destinationDistances[source])
    {
        return expected;
    }
    const auto upstream = BuildPhysicalUpstreamSources(links, destinationDistances, hostNodeIds);
    if (!upstream[source])
    {
        return expected;
    }
    if (source == predecessor)
    {
        expected.push_back(predecessorPort);
        return expected;
    }
    for (const auto& link : links)
    {
        uint32_t peer = unreachable;
        uint16_t localPort = 0;
        if (link.node1 == source)
        {
            peer = link.node2;
            localPort = link.port1;
        }
        else if (link.node2 == source)
        {
            peer = link.node1;
            localPort = link.port2;
        }
        if (peer != unreachable && predecessorDistances[peer] != unreachable &&
            predecessorDistances[peer] + 1 == predecessorDistances[source])
        {
            expected.push_back(localPort);
        }
    }
    std::sort(expected.begin(), expected.end());
    expected.erase(std::unique(expected.begin(), expected.end()), expected.end());
    return expected;
}

std::vector<uint16_t>
BuildExpectedPhysicalNodeCandidates(const std::vector<UbTopologyLink>& links,
                                    uint32_t nodeCount,
                                    uint32_t source,
                                    uint32_t destination,
                                    const std::vector<uint32_t>& hostNodeIds)
{
    if (source >= nodeCount || destination >= nodeCount || source == destination)
    {
        return {};
    }
    const auto destinationDistances = BuildPhysicalDistances(links, nodeCount, destination);
    const auto upstream = BuildPhysicalUpstreamSources(links, destinationDistances, hostNodeIds);
    if (!upstream[source])
    {
        return {};
    }
    return BuildPhysicalNodeCandidates(links, source, destinationDistances);
}

std::shared_ptr<UbRuleRoutingTable>
BuildLegacyPhysicalRuleTable(const std::vector<UbTopologyLink>& links,
                             uint32_t nodeCount,
                             const std::vector<uint32_t>& hostNodeIds,
                             bool prepare = true)
{
    auto table = std::make_shared<UbRuleRoutingTable>();
    for (const auto& link : links)
    {
        table->AddTopologyLink(link);
    }
    UbTopologyRule rule;
    rule.type = UbTopologyRuleType::DIRECT_SWITCH;
    rule.hasPhysicalLinkOwnership = false;
    for (uint32_t nodeId = 0; nodeId < nodeCount; ++nodeId)
    {
        const bool isHost =
            std::find(hostNodeIds.begin(), hostNodeIds.end(), nodeId) != hostNodeIds.end();
        rule.nodes.push_back(UbTopologyRuleNode{nodeId, isHost, {isHost ? 0u : 1u, nodeId}});
    }
    table->AddTopologyRule(rule);
    if (prepare)
    {
        table->PrepareForLookup();
    }
    return table;
}

#ifndef _WIN32
int
RunStructuredTestInChild(const std::function<void()>& function)
{
    const pid_t pid = fork();
    if (pid == -1)
    {
        return -1;
    }
    if (pid == 0)
    {
        function();
        std::_Exit(0);
    }

    int status = 0;
    if (waitpid(pid, &status, 0) != pid)
    {
        return -1;
    }
    return status;
}
#endif

class UbRuleRoutingTableTest : public TestCase
{
  public:
    UbRuleRoutingTableTest()
        : TestCase("Structured rule routing preserves exact and range precedence")
    {
    }

    void DoRun() override
    {
        auto rules = std::make_shared<UbRuleRoutingTable>();
        rules->AddPortGroup({7, 10, {2, 3}});
        rules->AddPortGroup({7, 11, {4}});
        rules->AddPortGroup({7, 12, {9}});
        rules->AddRule({7, {42, UbRuleDestination::ANY_PORT}, {10}, {11}});
        rules->AddRule({7, {42, 2}, {12}, {}});
        rules->AddRangeRule({7, 100, 199, 2, {10}, {11}});
        rules->AddRule({7, {150, 2}, {12}, {}});
        rules->PrepareForLookup();

        std::vector<uint16_t> shortestPorts;
        std::vector<uint16_t> nonShortestPorts;
        bool handled = rules->TryLookup(7, 42, 2, shortestPorts, nonShortestPorts);
        NS_TEST_ASSERT_MSG_EQ(handled, true, "exact destination-port rule should be handled");
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({9})),
                              true,
                              "exact rule should win");
        NS_TEST_ASSERT_MSG_EQ(nonShortestPorts.empty(), true, "exact result should be complete");

        handled = rules->TryLookup(7, 42, 3, shortestPorts, nonShortestPorts);
        NS_TEST_ASSERT_MSG_EQ(handled, true, "node rule should serve unmatched ports");
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({2, 3})),
                              true,
                              "node rule ports");
        NS_TEST_ASSERT_MSG_EQ((nonShortestPorts == std::vector<uint16_t>({4})),
                              true,
                              "alternate ports");

        handled = rules->TryLookupExact(7, 42, 3, shortestPorts, nonShortestPorts);
        NS_TEST_ASSERT_MSG_EQ(handled,
                              false,
                              "exact endpoint lookup must not consume an ANY_PORT rule");
        NS_TEST_ASSERT_MSG_EQ(shortestPorts.empty(),
                              true,
                              "exact lookup should clear shortest ports");
        NS_TEST_ASSERT_MSG_EQ(nonShortestPorts.empty(),
                              true,
                              "exact lookup should clear non-shortest ports");

        handled = rules->TryLookup(7, 120, 2, shortestPorts, nonShortestPorts);
        NS_TEST_ASSERT_MSG_EQ(handled, true, "range should own an in-range lookup");
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({2, 3})),
                              true,
                              "range ports");

        handled = rules->TryLookup(7, 150, 2, shortestPorts, nonShortestPorts);
        NS_TEST_ASSERT_MSG_EQ(handled, true, "exact rule should override range");
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({9})),
                              true,
                              "exact range override");

        Ptr<UbRoutingProcess> routing = CreateObject<UbRoutingProcess>();
        routing->SetNodeId(7);
        routing->SetRuleRoutingTable(rules);
        routing->AddShortestRoute(utils::NodeIdToIp(43).Get(), {6});

        RoutingKey key{};
        key.sip = utils::NodeIdToIp(1).Get();
        key.dip = utils::NodeIdToIp(42, 2).Get();
        key.routingType = RoutingType::PER_FLOW_SHORTEST_PATHS;
        bool selectedShortestPath = false;
        NS_TEST_ASSERT_MSG_EQ(routing->GetOutPort(key, selectedShortestPath),
                              9,
                              "rule source should feed the existing selector");

        key.dip = utils::NodeIdToIp(42, 3).Get();
        NS_TEST_ASSERT_MSG_EQ(routing->GetOutPortForEndpoint(key, selectedShortestPath),
                              -1,
                              "endpoint lookup must reject a missing exact destination-port rule");

        key.dip = utils::NodeIdToIp(43).Get();
        NS_TEST_ASSERT_MSG_EQ(routing->GetOutPort(key, selectedShortestPath),
                              6,
                              "rule miss should preserve CSV table fallback");
    }
};

class UbComposableTopologyRoutingTest : public TestCase
{
  public:
    UbComposableTopologyRoutingTest()
        : TestCase("Composable structured regions preserve physical shortest-hop candidates")
    {
    }

    void DoRun() override
    {
        UbRuleRoutingTable rules;
        const std::vector<UbTopologyLink> links{
            {0, 0, 1, 0},
            {0, 1, 7, 0},
            {1, 2, 8, 0},
            {7, 1, 8, 1},
            {1, 3, 2, 0},
            {2, 1, 3, 0},
            {2, 2, 6, 0},
            {4, 0, 5, 0},
            {5, 1, 3, 1},
            {5, 2, 6, 1},
            {10, 0, 12, 0},
            {11, 0, 13, 0},
            {12, 1, 14, 0},
            {12, 2, 15, 0},
            {13, 1, 14, 1},
            {13, 2, 15, 1},
            {14, 2, 16, 0},
            {15, 2, 16, 1},
        };
        // 2D full-mesh hosts 0/1 join a two-level switching fabric at host 1.
        for (const auto& link : links)
        {
            rules.AddTopologyLink(link);
        }
        rules.AddTopologyRule(
            {UbTopologyRuleType::DIMENSION,
             {2, 2},
             {UbDimensionConnection::FULL_MESH, UbDimensionConnection::FULL_MESH},
             {{0, true, {0, 0}}, {1, true, {0, 1}}, {7, true, {1, 0}}, {8, true, {1, 1}}}});
        rules.AddTopologyRule({UbTopologyRuleType::TWO_LEVEL_SWITCH,
                               {},
                               {},
                               {{1, true, {0, 0, 0}},
                                {4, true, {0, 1, 0}},
                                {2, false, {1, 0, 0}},
                                {5, false, {1, 1, 0}},
                                {3, false, {2, 0, 0}},
                                {6, false, {2, 1, 0}}}});

        // Three-layer Clos: host/leaf, leaf/spine, and spine/core are distinct
        // rule regions. Switch IDs and coordinates intentionally restart by region.
        rules.AddTopologyRule({UbTopologyRuleType::TWO_LEVEL_SWITCH,
                               {},
                               {},
                               {{10, true, {0, 0, 0}},
                                {11, true, {0, 1, 0}},
                                {12, false, {1, 0, 0}},
                                {13, false, {1, 1, 0}}}});
        rules.AddTopologyRule({UbTopologyRuleType::TWO_LEVEL_SWITCH,
                               {},
                               {},
                               {{12, false, {1, 0, 0}},
                                {13, false, {1, 1, 0}},
                                {14, false, {2, 0, 0}},
                                {15, false, {2, 1, 0}}}});
        rules.AddTopologyRule(
            {UbTopologyRuleType::TWO_LEVEL_SWITCH,
             {},
             {},
             {{14, false, {1, 0, 0}}, {15, false, {1, 1, 0}}, {16, false, {2, 0, 0}}}});
        rules.PrepareForLookup();

        std::vector<uint16_t> shortest;
        std::vector<uint16_t> nonShortest;
        NS_TEST_ASSERT_MSG_EQ(
            rules.TryLookup(0, 4, UbRuleDestination::ANY_PORT, shortest, nonShortest),
            true,
            "a route must compose from the dimension region into the fabric");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{0}),
                              true,
                              "the dimension boundary must retain its physical output port");

        shortest.clear();
        NS_TEST_ASSERT_MSG_EQ(rules.TryLookup(2, 4, 0, shortest, nonShortest),
                              true,
                              "the fabric route must compose across equal-cost spines");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{1, 2}),
                              true,
                              "both equal-cost physical spine ports must remain candidates");

        shortest.clear();
        NS_TEST_ASSERT_MSG_EQ(
            rules.TryLookup(10, 11, UbRuleDestination::ANY_PORT, shortest, nonShortest),
            true,
            "a three-layer Clos route must compose through every switch layer");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{0}),
                              true,
                              "the host/leaf physical port must be selected at the source");

        // Exhaustively compare all node destinations in both fixtures with a BFS
        // over their authoritative physical links, including disconnected pairs.
        const std::vector<uint32_t> nodeIds{0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15, 16};
        for (uint32_t source : nodeIds)
        {
            for (uint32_t destination : nodeIds)
            {
                std::map<uint32_t, uint32_t> distance{{destination, 0}};
                std::vector<uint32_t> pending{destination};
                for (std::size_t cursor = 0; cursor < pending.size(); ++cursor)
                {
                    const uint32_t current = pending[cursor];
                    for (const auto& link : links)
                    {
                        const uint32_t peer = link.node1 == current   ? link.node2
                                              : link.node2 == current ? link.node1
                                                                      : UINT32_MAX;
                        if (peer != UINT32_MAX && !distance.contains(peer))
                        {
                            distance.emplace(peer, distance[current] + 1);
                            pending.push_back(peer);
                        }
                    }
                }
                std::vector<bool> upstreamSource(17, false);
                std::vector<uint32_t> upstreamPending;
                for (uint32_t host : {0u, 1u, 4u, 7u, 8u, 10u, 11u})
                {
                    if (distance.contains(host))
                    {
                        upstreamSource[host] = true;
                        upstreamPending.push_back(host);
                    }
                }
                for (std::size_t cursor = 0; cursor < upstreamPending.size(); ++cursor)
                {
                    const uint32_t current = upstreamPending[cursor];
                    for (const auto& link : links)
                    {
                        const uint32_t peer = link.node1 == current   ? link.node2
                                              : link.node2 == current ? link.node1
                                                                      : UINT32_MAX;
                        if (peer != UINT32_MAX && distance.contains(peer) &&
                            distance.at(peer) + 1 == distance.at(current) && !upstreamSource[peer])
                        {
                            upstreamSource[peer] = true;
                            upstreamPending.push_back(peer);
                        }
                    }
                }
                std::vector<uint16_t> expected;
                if (source != destination && source < upstreamSource.size() &&
                    upstreamSource[source] && distance.contains(source))
                {
                    for (const auto& link : links)
                    {
                        if (link.node1 == source && distance.contains(link.node2) &&
                            distance.at(link.node2) + 1 == distance.at(source))
                        {
                            expected.push_back(link.port1);
                        }
                        else if (link.node2 == source && distance.contains(link.node1) &&
                                 distance.at(link.node1) + 1 == distance.at(source))
                        {
                            expected.push_back(link.port2);
                        }
                    }
                    std::sort(expected.begin(), expected.end());
                }
                shortest.clear();
                const bool actualHandled = rules.TryLookup(source,
                                                           destination,
                                                           UbRuleDestination::ANY_PORT,
                                                           shortest,
                                                           nonShortest);
                NS_TEST_ASSERT_MSG_EQ(actualHandled,
                                      !expected.empty(),
                                      "reachability mismatch for source "
                                          << source << " destination " << destination);
                NS_TEST_ASSERT_MSG_EQ((shortest == expected),
                                      true,
                                      "candidate mismatch for source " << source << " destination "
                                                                       << destination);
            }
        }
    }
};

class UbNextHopIndexTest : public TestCase
{
  public:
    UbNextHopIndexTest()
        : TestCase("Packed next-hop index preserves complete table candidates")
    {
    }

    void DoRun() override
    {
        const std::vector<utils::UbStructuredTableRoute> routes = {
            {7, 42, 2, {3, 2}, {4}},
            {7, 42, 3, {5}, {6}},
            {7, 42, 2, {7}, {8}},
        };
        const auto index = UbNextHopIndex::Build(routes, 44);
        NS_TEST_ASSERT_MSG_EQ(index->GetPortIdWidthBits(), 8u, "small IDs should use 8 bits");

        std::vector<uint16_t> shortestPorts;
        std::vector<uint16_t> nonShortestPorts;
        bool handled = index->TryLookup(7, 42, 2, shortestPorts, nonShortestPorts);
        NS_TEST_ASSERT_MSG_EQ(handled, true, "exact destination port should be indexed");
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({2, 3, 7})),
                              true,
                              "duplicate rows should merge shortest candidates");
        NS_TEST_ASSERT_MSG_EQ((nonShortestPorts == std::vector<uint16_t>({4, 8})),
                              true,
                              "duplicate rows should merge non-shortest candidates");

        handled = index->TryLookup(7, 42, 10, shortestPorts, nonShortestPorts);
        NS_TEST_ASSERT_MSG_EQ(handled, false, "exact lookup must not hide a missing port");

        handled =
            index->TryLookup(7, 42, UbRuleDestination::ANY_PORT, shortestPorts, nonShortestPorts);
        NS_TEST_ASSERT_MSG_EQ(handled, true, "primary address should aggregate destination ports");
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({2, 3, 5, 7})),
                              true,
                              "primary address should aggregate shortest candidates");

        Ptr<UbRoutingProcess> routing = CreateObject<UbRoutingProcess>();
        routing->SetNodeId(7);
        routing->SetNextHopIndex(index);
        routing->GetShortestOutPorts(utils::NodeIdToIp(42, 2).Get(), shortestPorts);
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({2, 3, 7})),
                              true,
                              "direct lookup should use the packed exact index");

        routing->GetShortestOutPorts(utils::NodeIdToIp(42, 10).Get(), shortestPorts);
        NS_TEST_ASSERT_MSG_EQ(shortestPorts.empty(),
                              true,
                              "direct lookup should not hide a missing destination port");

        routing->AddShortestRouteRange(40, 45, 2, {11});
        routing->GetShortestOutPorts(utils::NodeIdToIp(42, 2).Get(), shortestPorts);
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({2, 3, 7})),
                              true,
                              "indexed exact route should take precedence over a CSV range");
        routing->GetShortestOutPorts(utils::NodeIdToIp(43, 2).Get(), shortestPorts);
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({11})),
                              true,
                              "indexed exact miss should fall back to a CSV range");

        RoutingKey key{};
        key.sip = utils::NodeIdToIp(1).Get();
        key.dip = utils::NodeIdToIp(42, 10).Get();
        key.routingType = RoutingType::PER_FLOW_SHORTEST_PATHS;
        bool selectedShortestPath = false;
        const int outPort = routing->GetOutPort(key, selectedShortestPath);
        const bool foundOutPort = outPort >= 0;
        const bool usedAggregatedShortestPort =
            outPort == 2 || outPort == 3 || outPort == 5 || outPort == 7;
        NS_TEST_ASSERT_MSG_EQ(foundOutPort,
                              true,
                              "packet lookup should preserve primary-address fallback");
        NS_TEST_ASSERT_MSG_EQ(usedAggregatedShortestPort,
                              true,
                              "primary-address fallback should use aggregated shortest candidates");

        const auto fallbackIndex = UbNextHopIndex::Build(
            {
                {7, 42, 2, {2}, {}},
                {7, 42, 3, {5}, {6}},
            },
            44);
        auto fallbackRules = std::make_shared<UbRuleRoutingTable>();
        fallbackRules->AddPortGroup({7, 20, {2}});
        fallbackRules->AddPortGroup({7, 21, {5}});
        fallbackRules->AddPortGroup({7, 22, {6}});
        fallbackRules->AddRule({7, {42, 2}, {20}, {}});
        fallbackRules->AddRule({7, {42, 3}, {21}, {22}});
        fallbackRules->AddTopologyLink({42, 2, 100, 0});
        fallbackRules->AddTopologyLink({42, 3, 101, 0});
        fallbackRules->PrepareForLookup();

        Ptr<UbRoutingProcess> indexedRouting = CreateObject<UbRoutingProcess>();
        indexedRouting->SetNodeId(7);
        indexedRouting->SetNextHopIndex(fallbackIndex);
        indexedRouting->SetAttribute("MultipathSelector",
                                     EnumValue(MultipathSelector::ROUND_ROBIN));
        Ptr<UbRoutingProcess> ruleRouting = CreateObject<UbRoutingProcess>();
        ruleRouting->SetNodeId(7);
        ruleRouting->SetRuleRoutingTable(fallbackRules);
        ruleRouting->SetAttribute("MultipathSelector", EnumValue(MultipathSelector::ROUND_ROBIN));

        key.dip = utils::NodeIdToIp(42, 2).Get();
        key.routingType = RoutingType::PER_PACKET_ALL_PATHS;
        bool indexedShortest = false;
        bool ruleShortest = false;
        const int indexedPort = indexedRouting->GetOutPort(key, indexedShortest);
        const int rulePort = ruleRouting->GetOutPort(key, ruleShortest);
        NS_TEST_ASSERT_MSG_EQ(indexedPort,
                              rulePort,
                              "rule and index should fill missing candidate groups identically");
        NS_TEST_ASSERT_MSG_EQ(indexedShortest,
                              ruleShortest,
                              "rule and index should agree on detour selection");
        NS_TEST_ASSERT_MSG_EQ(
            indexedRouting->GetOutPort(key, indexedShortest),
            ruleRouting->GetOutPort(key, ruleShortest),
            "round robin should see the same second candidate without ANY_PORT rules");
        NS_TEST_ASSERT_MSG_EQ(indexedShortest,
                              ruleShortest,
                              "round robin detour marking should match without ANY_PORT rules");

        key.routingType = RoutingType::PER_PACKET_SHORTEST_PATHS;
        NS_TEST_ASSERT_MSG_EQ(indexedRouting->GetOutPort(key, indexedShortest, 2),
                              -1,
                              "ingress filtering must happen after primary fallback");
        NS_TEST_ASSERT_MSG_EQ(ruleRouting->GetOutPort(key, ruleShortest, 2),
                              -1,
                              "rule ingress filtering must match the index");

        key.routingType = RoutingType::PER_PACKET_ALL_PATHS;
        NS_TEST_ASSERT_MSG_EQ(indexedRouting->GetOutPort(key, indexedShortest, 2),
                              6,
                              "a valid non-shortest candidate remains after ingress filtering");
        NS_TEST_ASSERT_MSG_EQ(ruleRouting->GetOutPort(key, ruleShortest, 2),
                              6,
                              "rule and index should use the same remaining candidate");
        NS_TEST_ASSERT_MSG_EQ(indexedShortest,
                              false,
                              "the remaining candidate must retain non-shortest semantics");
        NS_TEST_ASSERT_MSG_EQ(ruleShortest, false, "rule detour marking must match the index");

        key.dip = utils::NodeIdToIp(42).Get();
        NS_TEST_ASSERT_MSG_EQ(indexedRouting->GetOutPort(key, indexedShortest),
                              ruleRouting->GetOutPort(key, ruleShortest),
                              "node-primary lookup should match across runtime modes");
    }
};

class UbCsvRoutingMetricAggregationTest : public TestCase
{
  public:
    UbCsvRoutingMetricAggregationTest()
        : TestCase("CSV routing preserves global node and exact-port metric groups")
    {
    }

    void DoRun() override
    {
        Config::Reset();
        const std::filesystem::path directory =
            std::filesystem::path(CreateTempDirFilename("ub-routing-metric-aggregation"));
        std::error_code error;
        std::filesystem::create_directories(directory, error);
        NS_TEST_ASSERT_MSG_EQ(error.value(), 0, "temporary directory creation should succeed");

        const auto nodeFile = directory / "node.csv";
        std::ofstream nodes(nodeFile);
        nodes << "nodeId,nodeType,portNum,allocationDelay,forwardDelay\n"
              << "0,DEVICE,4,1ns,0ns\n"
              << "1,DEVICE,2,1ns,0ns\n";
        nodes.close();
        utils::UbUtils::Get()->CreateNode(nodeFile.string());

        const auto routeFile = directory / "routing_table.csv";
        std::ofstream routes(routeFile);
        routes << "nodeId,dstNodeId,dstPortId,outPorts,metrics\n"
               << "0,1,0,0,1\n"
               << "0,1,0,1,3\n"
               << "0,1,1,2 3,2 4\n";
        routes.close();
        utils::UbUtils::Get()->AddRoutingTable(routeFile.string());

        auto routing = NodeList::GetNode(0)->GetObject<UbSwitch>()->GetRoutingProcess();
        std::vector<uint16_t> shortestPorts;
        std::vector<uint16_t> nonShortestPorts;
        routing->GetShortestOutPorts(utils::NodeIdToIp(1, 0).Get(), shortestPorts);
        routing->GetOtherOutPorts(utils::NodeIdToIp(1, 0).Get(), nonShortestPorts);
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({0})),
                              true,
                              "duplicate exact rows must share one minimum metric");
        NS_TEST_ASSERT_MSG_EQ((nonShortestPorts == std::vector<uint16_t>({1})),
                              true,
                              "duplicate exact rows must retain higher metrics");

        routing->GetShortestOutPorts(utils::NodeIdToIp(1).Get(), shortestPorts);
        routing->GetOtherOutPorts(utils::NodeIdToIp(1).Get(), nonShortestPorts);
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({0})),
                              true,
                              "node-primary route must use the global minimum metric");
        NS_TEST_ASSERT_MSG_EQ((nonShortestPorts == std::vector<uint16_t>({1, 2, 3})),
                              true,
                              "node-primary route must combine all higher metric groups");

        Simulator::Destroy();
        Config::Reset();
        std::filesystem::remove_all(directory, error);
    }
};

class UbCompressedNextHopArtifactTest : public TestCase
{
  public:
    UbCompressedNextHopArtifactTest()
        : TestCase("Portable compressed next-hop artifact loads without rebuilding routes")
    {
    }

    void DoRun() override
    {
        std::stringstream input(BuildCompressedRoutingFixture());
        const auto index =
            UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        std::vector<uint16_t> shortestPorts;
        std::vector<uint16_t> nonShortestPorts;
        NS_TEST_ASSERT_MSG_EQ(index->TryLookup(7, 42, 2, shortestPorts, nonShortestPorts),
                              true,
                              "binary exact route should resolve");
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>({2, 3})),
                              true,
                              "binary shortest candidates");
        NS_TEST_ASSERT_MSG_EQ((nonShortestPorts == std::vector<uint16_t>({4})),
                              true,
                              "binary non-shortest candidates");
        NS_TEST_ASSERT_MSG_EQ(
            index->TryLookup(7, 42, UbRuleDestination::ANY_PORT, shortestPorts, nonShortestPorts),
            true,
            "binary node-primary route should resolve");
    }
};

class UbStructuredTopologyInstallTest : public TestCase
{
  public:
    UbStructuredTopologyInstallTest()
        : TestCase("Prepared structured protocol installs topology and routing")
    {
    }

    void DoRun() override
    {
        Config::Reset();
        Time::SetResolution(Time::PS);
        std::stringstream payload;
        payload << "NS3_UB_STRUCTURED 5\n"
                << "NODES 2\n"
                << "1 DEVICE 1 1ns 2ns 0\n"
                << "0 DEVICE 1 1ns 2ns 0\n"
                << "LINKS 1\n"
                << "0 0 0 1 0 400Gbps 10ns\n"
                << "ROUTING_FINGERPRINT " << std::string(64, '0') << "\n"
                << "TABLE 1\n"
                << "0 1 0 1 0 0\n"
                << "PORT_GROUPS 1\n"
                << "1 0 1 0\n"
                << "RULES 1\n"
                << "1 0 0 1 0 0\n"
                << "RULE_RANGES 0\n"
                << "TOPOLOGY_RULES 1\n"
                << "dimension 1 2 1 fullMesh 2 1 0\n"
                << "0 HOST 1 0\n"
                << "1 HOST 1 1\n"
                << "END\n";

        const auto config = utils::UbUtils::ReadStructuredTopologyConfig(payload);
        NS_TEST_ASSERT_MSG_EQ(config.nodes.size(), 2u, "parser should retain both nodes");
        NS_TEST_ASSERT_MSG_EQ(config.nodes[0].nodeId,
                              0u,
                              "parser should normalize unambiguous node record order");
        NS_TEST_ASSERT_MSG_EQ(config.nodes[1].nodeId,
                              1u,
                              "parser should preserve canonical node identity after normalization");
        NS_TEST_ASSERT_MSG_EQ(config.tableRouteCount, 1u, "parser should count table routes");
        NS_TEST_ASSERT_MSG_EQ((config.tableNextHopIndex != nullptr),
                              true,
                              "table should compile while reading");
        NS_TEST_ASSERT_MSG_EQ(config.topologyRules.size(),
                              1u,
                              "parser should retain topology rules");
        NS_TEST_ASSERT_MSG_EQ(config.links[0].linkId, 0u, "parser should retain the link ID");
        NS_TEST_ASSERT_MSG_EQ(config.topologyRules[0].hasPhysicalLinkOwnership,
                              true,
                              "parsed topology rules must declare ownership");
        NS_TEST_ASSERT_MSG_EQ((config.topologyRules[0].physicalLinkIds == std::vector<uint32_t>{0}),
                              true,
                              "parser should retain topology rule ownership");

        utils::UbUtils::Get()->InstallStructuredTopology(config, Time(0), 1);
        const auto tablePorts =
            NodeList::GetNode(0)->GetObject<UbSwitch>()->GetRoutingProcess()->GetAllOutPorts(
                utils::NodeIdToIp(1, 0).Get());
        const auto rulePorts =
            NodeList::GetNode(1)->GetObject<UbSwitch>()->GetRoutingProcess()->GetAllOutPorts(
                utils::NodeIdToIp(0, 0).Get());
        NS_TEST_ASSERT_MSG_EQ((tablePorts == std::vector<uint16_t>({0})),
                              true,
                              "table route should resolve");
        NS_TEST_ASSERT_MSG_EQ((rulePorts == std::vector<uint16_t>({0})),
                              true,
                              "rule route should resolve");

        Simulator::Destroy();
        Config::Reset();
    }
};

class UbStructuredTopologyOwnershipInstallTest : public TestCase
{
  public:
    UbStructuredTopologyOwnershipInstallTest()
        : TestCase("Structured topology ownership keeps every physical shortcut port")
    {
    }

    void DoRun() override
    {
        Config::Reset();
        const std::string topologyRuleLines = "TOPOLOGY_RULES 1\n"
                                              "dimension 2 2 2 2 fullMesh fullMesh 4 4 0 1 2 3\n" +
                                              OWNERSHIP_RULE_NODES;
        std::stringstream payload(BuildStructuredTopologyPayload(4,
                                                                 OWNERSHIP_NODE_LINES,
                                                                 7,
                                                                 OWNERSHIP_LINK_LINES,
                                                                 topologyRuleLines));
        const auto config = utils::UbUtils::ReadStructuredTopologyConfig(payload);
        NS_TEST_ASSERT_MSG_EQ(
            (config.topologyRules[0].physicalLinkIds == std::vector<uint32_t>{0, 1, 2, 3}),
            true,
            "ownership should keep the explicitly owned logical links");
        NS_TEST_ASSERT_MSG_EQ(config.links.size(), 7u, "all physical links should be retained");
        NS_TEST_ASSERT_MSG_EQ(config.links[4].linkId,
                              4u,
                              "the residual link ID should be retained");

        utils::UbUtils::Get()->InstallStructuredTopology(config, Time(0), 1);
        auto sourceZero = NodeList::GetNode(0)->GetObject<UbSwitch>()->GetRoutingProcess();
        auto sourceOne = NodeList::GetNode(1)->GetObject<UbSwitch>()->GetRoutingProcess();

        std::vector<uint16_t> ports = sourceZero->GetAllOutPorts(utils::NodeIdToIp(1).Get());
        NS_TEST_ASSERT_MSG_EQ((ports == std::vector<uint16_t>{0, 1, 4}),
                              true,
                              "owned and residual parallel links must all remain candidates");

        ports = sourceZero->GetAllOutPorts(utils::NodeIdToIp(1, 3).Get());
        NS_TEST_ASSERT_MSG_EQ((ports == std::vector<uint16_t>{4}),
                              true,
                              "a residual parallel destination port must use its local port");

        ports = sourceZero->GetAllOutPorts(utils::NodeIdToIp(3, 0).Get());
        NS_TEST_ASSERT_MSG_EQ(ports.empty(),
                              true,
                              "a destination port outside the physical shortest path is empty");

        ports = sourceZero->GetAllOutPorts(utils::NodeIdToIp(3, 2).Get());
        NS_TEST_ASSERT_MSG_EQ((ports == std::vector<uint16_t>{3}),
                              true,
                              "the residual shortcut must expose its destination port");

        ports = sourceOne->GetAllOutPorts(utils::NodeIdToIp(3, 0).Get());
        NS_TEST_ASSERT_MSG_EQ(
            ports.empty(),
            true,
            "an owned destination port behind a residual shortcut is not shortest");

        ports = sourceOne->GetAllOutPorts(utils::NodeIdToIp(3, 1).Get());
        NS_TEST_ASSERT_MSG_EQ((ports == std::vector<uint16_t>{2}),
                              true,
                              "the parallel residual destination port must use its local port");

        Simulator::Destroy();
        Config::Reset();
    }
};

class UbResidualShortestPathInstallTest : public TestCase
{
  public:
    UbResidualShortestPathInstallTest()
        : TestCase("Explicit ownership installs residual physical shortest-path candidates")
    {
    }

    void DoRun() override
    {
        Config::Reset();
        const auto fixture = BuildResidualShortestPathFixture();
        const uint32_t nodeCount = fixture.nodeTypes.size();
        std::stringstream payload(BuildResidualShortestPathPayload(fixture));
        const auto config = utils::UbUtils::ReadStructuredTopologyConfig(payload);
        NS_TEST_ASSERT_MSG_EQ(config.links.size(),
                              fixture.links.size(),
                              "the artifact must retain every physical link");
        NS_TEST_ASSERT_MSG_EQ(config.topologyRules.size(), 2u, "both regions must compile");

        utils::UbUtils::Get()->InstallStructuredTopology(config, Time(0), 1);

        const std::vector<uint32_t> physicalHosts{0, 1, 2, 3, 8, 9, 10, 11, 16};
        std::map<uint32_t, Ptr<UbRoutingProcess>> processes;
        for (uint32_t nodeId : physicalHosts)
        {
            processes.emplace(
                nodeId,
                NodeList::GetNode(nodeId)->GetObject<UbSwitch>()->GetRoutingProcess());
        }

        auto destinationPorts = [&](uint32_t nodeId) {
            std::vector<uint16_t> ports;
            for (const auto& link : fixture.links)
            {
                if (link.node1 == nodeId)
                {
                    ports.push_back(link.port1);
                }
                else if (link.node2 == nodeId)
                {
                    ports.push_back(link.port2);
                }
            }
            std::sort(ports.begin(), ports.end());
            ports.erase(std::unique(ports.begin(), ports.end()), ports.end());
            return ports;
        };

        for (uint32_t source : physicalHosts)
        {
            const auto& process = processes.at(source);
            for (uint32_t destination : fixture.ruleHosts)
            {
                std::vector<uint16_t> shortest;
                std::vector<uint16_t> nonShortest;
                const auto expectedAny = BuildExpectedPhysicalNodeCandidates(fixture.links,
                                                                             nodeCount,
                                                                             source,
                                                                             destination,
                                                                             physicalHosts);
                const bool handled =
                    process->TryGetRuleCandidates(utils::NodeIdToIp(destination).Get(),
                                                  shortest,
                                                  nonShortest);
                NS_TEST_ASSERT_MSG_EQ(handled,
                                      !expectedAny.empty(),
                                      "ANY_PORT reachability mismatch for source "
                                          << source << " destination " << destination);
                NS_TEST_ASSERT_MSG_EQ((shortest == expectedAny),
                                      true,
                                      "ANY_PORT candidates mismatch for source "
                                          << source << " destination " << destination);
                NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(),
                                      true,
                                      "topology rules must not fabricate non-shortest candidates");

                for (uint16_t destinationPort : destinationPorts(destination))
                {
                    const auto expected = BuildExpectedPhysicalPortCandidates(fixture.links,
                                                                              nodeCount,
                                                                              source,
                                                                              destination,
                                                                              destinationPort,
                                                                              physicalHosts);
                    shortest.clear();
                    nonShortest.clear();
                    const bool portHandled = process->TryGetRuleCandidates(
                        utils::NodeIdToIp(destination, destinationPort).Get(),
                        shortest,
                        nonShortest);
                    NS_TEST_ASSERT_MSG_EQ(portHandled,
                                          !expected.empty(),
                                          "port reachability mismatch for source "
                                              << source << " destination " << destination
                                              << " port " << destinationPort);
                    NS_TEST_ASSERT_MSG_EQ((shortest == expected),
                                          true,
                                          "port candidates mismatch for source "
                                              << source << " destination " << destination
                                              << " port " << destinationPort);
                    NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(),
                                          true,
                                          "destination-port lookups must stay shortest-only");
                }
            }
        }

        // Residual host/spine links make every parallel local port a shortest candidate.
        std::vector<uint16_t> shortest;
        std::vector<uint16_t> nonShortest;
        const auto& sourceZero = processes.at(0);
        NS_TEST_ASSERT_MSG_EQ(
            sourceZero->TryGetRuleCandidates(utils::NodeIdToIp(8).Get(), shortest, nonShortest),
            true,
            "the cross-region destination must be reachable");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{0, 1, 2}),
                              true,
                              "owned and parallel residual first hops must all be shortest");

        shortest.clear();
        NS_TEST_ASSERT_MSG_EQ(
            sourceZero->TryGetRuleCandidates(utils::NodeIdToIp(10).Get(), shortest, nonShortest),
            true,
            "the second residual branch must be reachable");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{1, 2}),
                              true,
                              "only the residual parallel ports are shortest on this branch");

        const auto& sourceEight = processes.at(8);
        for (uint16_t destinationPort : {1, 2})
        {
            shortest.clear();
            NS_TEST_ASSERT_MSG_EQ(
                sourceEight->TryGetRuleCandidates(utils::NodeIdToIp(0, destinationPort).Get(),
                                                  shortest,
                                                  nonShortest),
                true,
                "each parallel residual destination port must be lookup-key material");
            NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{0}),
                                  true,
                                  "a residual final hop must keep the predecessor physical port");
        }

        shortest.clear();
        NS_TEST_ASSERT_MSG_EQ(
            processes.at(10)->TryGetRuleCandidates(utils::NodeIdToIp(0, 0).Get(),
                                                   shortest,
                                                   nonShortest),
            false,
            "a destination port outside the physical shortest path must stay unhandled");

        const auto& sourceSixteen = processes.at(16);
        shortest.clear();
        NS_TEST_ASSERT_MSG_EQ(
            sourceSixteen->TryGetRuleCandidates(utils::NodeIdToIp(0).Get(), shortest, nonShortest),
            true,
            "a physical host outside every rule must seed its own source reachability");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{0}),
                              true,
                              "the residual host must use its physical first-hop port");

        auto isolatedHighIdHost = NodeList::GetNode(17)->GetObject<UbSwitch>()->GetRoutingProcess();
        shortest.clear();
        NS_TEST_ASSERT_MSG_EQ(isolatedHighIdHost->TryGetRuleCandidates(utils::NodeIdToIp(8).Get(),
                                                                       shortest,
                                                                       nonShortest),
                              false,
                              "an isolated high-ID host must return a clean miss");
        NS_TEST_ASSERT_MSG_EQ(shortest.empty(),
                              true,
                              "an isolated high-ID host must not fabricate candidates");

        Simulator::Destroy();
        Config::Reset();
    }
};

class UbRuleRoutingCompressedDistanceTest : public TestCase
{
  public:
    UbRuleRoutingCompressedDistanceTest()
        : TestCase("Exact compressed transitions preserve full physical distances")
    {
    }

    void DoRun() override
    {
        {
            constexpr uint32_t nodeCount = 5;
            std::vector<UbTopologyLink> links;
            std::vector<uint16_t> nextPort(nodeCount, 0);
            uint32_t linkId = 0;
            for (uint32_t left = 0; left < nodeCount; ++left)
            {
                for (uint32_t right = left + 1; right < nodeCount; ++right)
                {
                    links.push_back({left, nextPort[left]++, right, nextPort[right]++, linkId++});
                }
            }
            UbTopologyRule rule;
            rule.type = UbTopologyRuleType::DIMENSION;
            rule.shape = {nodeCount};
            rule.connections = {UbDimensionConnection::FULL_MESH};
            rule.hasPhysicalLinkOwnership = true;
            for (uint32_t node = 0; node < nodeCount; ++node)
            {
                rule.nodes.push_back(UbTopologyRuleNode{node, true, {node}});
                rule.physicalLinkIds.push_back(node);
            }
            // Replace the placeholder IDs with every actual full-mesh link ID.
            rule.physicalLinkIds.clear();
            for (uint32_t id = 0; id < links.size(); ++id)
            {
                rule.physicalLinkIds.push_back(id);
            }

            for (const auto& options : {UbRuleRoutingCacheOptions{},
                                        UbRuleRoutingCacheOptions{0, 0, 0, 0, 0},
                                        UbRuleRoutingCacheOptions{1, 1, 1, 1, 1}})
            {
                auto table = std::make_shared<UbRuleRoutingTable>(options);
                for (const auto& link : links)
                {
                    table->AddTopologyLink(link);
                }
                table->AddTopologyRule(rule);
                table->PrepareForLookup();
                const auto compression = table->CompressionSnapshot();
                NS_TEST_ASSERT_MSG_EQ(compression.transitions, 1u, "full-mesh transition count");
                NS_TEST_ASSERT_MSG_EQ(compression.residualEdges, 0u, "full-mesh residual edges");
                NS_TEST_ASSERT_MSG_EQ(
                    (compression.replacedDirectedEdges >
                     compression.membershipEntries + compression.targetEntries + 4),
                    true,
                    "full-mesh transition must replace more adjacency");
                CheckCandidates(table, links, nodeCount, {0, 1, 2, 3, 4}, {0, 1, 2, 3, 4});
            }

            auto legacyRule = rule;
            legacyRule.hasPhysicalLinkOwnership = false;
            legacyRule.physicalLinkIds.clear();
            auto legacy = std::make_shared<UbRuleRoutingTable>();
            for (const auto& link : links)
            {
                legacy->AddTopologyLink(link);
            }
            legacy->AddTopologyRule(legacyRule);
            legacy->PrepareForLookup();
            NS_TEST_ASSERT_MSG_EQ(legacy->CompressionSnapshot().transitions,
                                  0u,
                                  "legacy no-ownership rules must keep physical BFS");
            CheckCandidates(legacy, links, nodeCount, {0, 1, 2, 3, 4}, {0, 1, 2, 3, 4});
        }

        {
            constexpr uint32_t hostCount = 6;
            constexpr uint32_t switchCount = 4;
            constexpr uint32_t nodeCount = hostCount + switchCount;
            std::vector<UbTopologyLink> links;
            std::vector<uint16_t> nextPort(nodeCount, 0);
            uint32_t linkId = 0;
            for (uint32_t host = 0; host < hostCount; ++host)
            {
                for (uint32_t sw = 0; sw < switchCount; ++sw)
                {
                    links.push_back({host,
                                     nextPort[host]++,
                                     hostCount + sw,
                                     nextPort[hostCount + sw]++,
                                     linkId++});
                }
            }
            UbTopologyRule rule;
            rule.type = UbTopologyRuleType::DIRECT_SWITCH;
            rule.hasPhysicalLinkOwnership = true;
            for (uint32_t host = 0; host < hostCount; ++host)
            {
                rule.nodes.push_back(UbTopologyRuleNode{host, true, {0, host}});
            }
            for (uint32_t sw = 0; sw < switchCount; ++sw)
            {
                rule.nodes.push_back(UbTopologyRuleNode{hostCount + sw, false, {1, sw}});
            }
            for (uint32_t id = 0; id < links.size(); ++id)
            {
                rule.physicalLinkIds.push_back(id);
            }
            auto table = std::make_shared<UbRuleRoutingTable>();
            for (const auto& link : links)
            {
                table->AddTopologyLink(link);
            }
            table->AddTopologyRule(rule);
            table->PrepareForLookup();
            const auto compression = table->CompressionSnapshot();
            NS_TEST_ASSERT_MSG_EQ(compression.transitions, 2u, "direct-switch transition count");
            NS_TEST_ASSERT_MSG_EQ(compression.residualEdges, 0u, "direct-switch residual edges");
            NS_TEST_ASSERT_MSG_EQ((compression.replacedDirectedEdges >
                                   compression.membershipEntries + compression.targetEntries + 4),
                                  true,
                                  "direct-switch transitions must replace more adjacency");
            CheckCandidates(table,
                            links,
                            nodeCount,
                            {0, 1, 2, 3, 4, 5, 6, 7, 8, 9},
                            {0, 1, 2, 3, 4, 5});
        }

        {
            constexpr uint32_t hostCount = 3;
            constexpr uint32_t leafCount = 3;
            constexpr uint32_t upperCount = 4;
            constexpr uint32_t nodeCount = hostCount + leafCount + upperCount;
            std::vector<UbTopologyLink> links;
            std::vector<uint16_t> nextPort(nodeCount, 0);
            uint32_t linkId = 0;
            for (uint32_t host = 0; host < hostCount; ++host)
            {
                links.push_back({host,
                                 nextPort[host]++,
                                 hostCount + host,
                                 nextPort[hostCount + host]++,
                                 linkId++});
            }
            for (uint32_t leaf = 0; leaf < leafCount; ++leaf)
            {
                for (uint32_t upper = 0; upper < upperCount; ++upper)
                {
                    links.push_back({hostCount + leaf,
                                     nextPort[hostCount + leaf]++,
                                     hostCount + leafCount + upper,
                                     nextPort[hostCount + leafCount + upper]++,
                                     linkId++});
                }
            }
            UbTopologyRule rule;
            rule.type = UbTopologyRuleType::TWO_LEVEL_SWITCH;
            rule.hasPhysicalLinkOwnership = true;
            for (uint32_t host = 0; host < hostCount; ++host)
            {
                rule.nodes.push_back(UbTopologyRuleNode{host, true, {0, host, 0}});
            }
            for (uint32_t leaf = 0; leaf < leafCount; ++leaf)
            {
                rule.nodes.push_back(UbTopologyRuleNode{hostCount + leaf, false, {1, leaf, 0}});
            }
            for (uint32_t upper = 0; upper < upperCount; ++upper)
            {
                rule.nodes.push_back(
                    UbTopologyRuleNode{hostCount + leafCount + upper, false, {2, 0, upper}});
            }
            for (uint32_t id = 0; id < links.size(); ++id)
            {
                rule.physicalLinkIds.push_back(id);
            }
            auto table = std::make_shared<UbRuleRoutingTable>();
            for (const auto& link : links)
            {
                table->AddTopologyLink(link);
            }
            table->AddTopologyRule(rule);
            table->PrepareForLookup();
            const auto compression = table->CompressionSnapshot();
            NS_TEST_ASSERT_MSG_EQ(compression.transitions, 2u, "two-level transition count");
            NS_TEST_ASSERT_MSG_EQ(compression.residualEdges,
                                  3u,
                                  "two-level host links stay residual");
            NS_TEST_ASSERT_MSG_EQ((compression.replacedDirectedEdges >
                                   compression.membershipEntries + compression.targetEntries + 4),
                                  true,
                                  "two-level transitions must replace more adjacency");
            CheckCandidates(table, links, nodeCount, {0, 1, 2, 3, 4, 5, 6, 7, 8, 9}, {0, 1, 2});

            // Drop one owned leaf-upper link: the biclique is no longer complete,
            // so compression must fall back to the exact physical residual graph.
            auto almostLinks = links;
            almostLinks.pop_back();
            auto almostRule = rule;
            almostRule.physicalLinkIds.clear();
            for (uint32_t id = 0; id < almostLinks.size(); ++id)
            {
                almostRule.physicalLinkIds.push_back(id);
            }
            auto fallback = std::make_shared<UbRuleRoutingTable>();
            for (const auto& link : almostLinks)
            {
                fallback->AddTopologyLink(link);
            }
            fallback->AddTopologyRule(almostRule);
            fallback->PrepareForLookup();
            const auto fallbackCompression = fallback->CompressionSnapshot();
            NS_TEST_ASSERT_MSG_EQ(fallbackCompression.transitions,
                                  0u,
                                  "almost-match must not compress");
            CheckCandidates(fallback,
                            almostLinks,
                            nodeCount,
                            {0, 1, 2, 3, 4, 5, 6, 7, 8, 9},
                            {0, 1, 2});
        }
    }

    void CheckCandidates(const std::shared_ptr<UbRuleRoutingTable>& table,
                         const std::vector<UbTopologyLink>& links,
                         uint32_t nodeCount,
                         const std::vector<uint32_t>& destinations,
                         const std::vector<uint32_t>& hosts)
    {
        for (uint32_t current = 0; current < nodeCount; ++current)
        {
            for (uint32_t destination : destinations)
            {
                std::vector<uint16_t> shortest;
                std::vector<uint16_t> nonShortest;
                const bool handled = table->TryLookup(current,
                                                      destination,
                                                      UbRuleDestination::ANY_PORT,
                                                      shortest,
                                                      nonShortest);
                const auto expectedAny = BuildExpectedPhysicalNodeCandidates(links,
                                                                             nodeCount,
                                                                             current,
                                                                             destination,
                                                                             hosts);
                NS_TEST_ASSERT_MSG_EQ(handled,
                                      !expectedAny.empty(),
                                      "compressed ANY handled current=" << current
                                                                        << " dest=" << destination);
                NS_TEST_ASSERT_MSG_EQ(
                    (shortest == expectedAny),
                    true,
                    "compressed ANY candidates current=" << current << " dest=" << destination);
                NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(), true, "compressed ANY stays shortest");

                std::vector<uint16_t> ports;
                for (const auto& link : links)
                {
                    if (link.node1 == destination)
                    {
                        ports.push_back(link.port1);
                    }
                    else if (link.node2 == destination)
                    {
                        ports.push_back(link.port2);
                    }
                }
                std::sort(ports.begin(), ports.end());
                ports.erase(std::unique(ports.begin(), ports.end()), ports.end());
                for (uint16_t port : ports)
                {
                    shortest.clear();
                    nonShortest.clear();
                    const bool portHandled =
                        table->TryLookup(current, destination, port, shortest, nonShortest);
                    const auto expected = BuildExpectedPhysicalPortCandidates(links,
                                                                              nodeCount,
                                                                              current,
                                                                              destination,
                                                                              port,
                                                                              hosts);
                    NS_TEST_ASSERT_MSG_EQ(portHandled,
                                          !expected.empty(),
                                          "compressed port handled current=" << current << " dest="
                                                                             << destination
                                                                             << " port=" << port);
                    NS_TEST_ASSERT_MSG_EQ((shortest == expected),
                                          true,
                                          "compressed port candidates current="
                                              << current << " dest=" << destination
                                              << " port=" << port);
                    NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(),
                                          true,
                                          "compressed port stays shortest");
                }
            }
        }
    }
};

class UbRuleRoutingMixedCompressedTest : public TestCase
{
  public:
    UbRuleRoutingMixedCompressedTest()
        : TestCase("Mixed compressed regions preserve every physical candidate")
    {
    }

    void DoRun() override
    {
        constexpr uint32_t nodeCount = 40;
        std::vector<UbTopologyLink> links;
        std::vector<uint16_t> nextPort(nodeCount, 0);
        std::vector<std::vector<std::pair<uint32_t, uint16_t>>> adjacency(nodeCount);
        std::mt19937 random(7);
        uint32_t linkId = 0;
        auto edge = [&](uint32_t left, uint32_t right) {
            links.push_back({left, nextPort[left]++, right, nextPort[right]++, linkId++});
            adjacency[left].emplace_back(right, links.back().port1);
            adjacency[right].emplace_back(left, links.back().port2);
            return links.back().linkId;
        };
        std::vector<UbTopologyRule> rules;
        auto addClique = [&](uint32_t begin, uint32_t size, bool missing) {
            UbTopologyRule rule;
            rule.type = UbTopologyRuleType::DIMENSION;
            rule.shape = {size};
            rule.connections = {UbDimensionConnection::FULL_MESH};
            rule.hasPhysicalLinkOwnership = true;
            for (uint32_t index = 0; index < size; ++index)
            {
                rule.nodes.push_back(UbTopologyRuleNode{begin + index, true, {index}});
            }
            for (uint32_t left = 0; left < size; ++left)
            {
                for (uint32_t right = left + 1; right < size; ++right)
                {
                    if (!(missing && left == 0 && right == 1))
                    {
                        rule.physicalLinkIds.push_back(edge(begin + left, begin + right));
                    }
                }
            }
            rules.push_back(std::move(rule));
        };
        addClique(0, 6, false);
        addClique(5, 6, false); // shared node between two certified cliques
        addClique(11, 5, false);

        UbTopologyRule fabric;
        fabric.type = UbTopologyRuleType::DIRECT_SWITCH;
        fabric.hasPhysicalLinkOwnership = true;
        for (uint32_t host = 16; host < 22; ++host)
        {
            fabric.nodes.push_back(UbTopologyRuleNode{host, true, {0, host}});
        }
        for (uint32_t sw = 22; sw < 27; ++sw)
        {
            fabric.nodes.push_back(UbTopologyRuleNode{sw, false, {1, sw}});
        }
        for (uint32_t host = 16; host < 22; ++host)
        {
            for (uint32_t sw = 22; sw < 27; ++sw)
            {
                fabric.physicalLinkIds.push_back(edge(host, sw));
            }
        }
        rules.push_back(std::move(fabric));

        UbTopologyRule layered;
        layered.type = UbTopologyRuleType::TWO_LEVEL_SWITCH;
        layered.hasPhysicalLinkOwnership = true;
        layered.nodes.push_back(UbTopologyRuleNode{1, true, {0, 0, 0}});
        layered.physicalLinkIds.push_back(edge(1, 27));
        for (uint32_t leaf = 27; leaf < 31; ++leaf)
        {
            layered.nodes.push_back(UbTopologyRuleNode{leaf, false, {1, leaf - 27, 0}});
        }
        for (uint32_t upper = 31; upper < 36; ++upper)
        {
            layered.nodes.push_back(UbTopologyRuleNode{upper, false, {2, 0, upper}});
        }
        for (uint32_t leaf = 27; leaf < 31; ++leaf)
        {
            for (uint32_t upper = 31; upper < 36; ++upper)
            {
                layered.physicalLinkIds.push_back(edge(leaf, upper));
            }
        }
        rules.push_back(std::move(layered));

        edge(4, 36);
        edge(36, 37);
        edge(37, 16); // residual chain between regions
        edge(10, 13);
        edge(13, 34);
        edge(34, 6);  // leave and re-enter a region
        edge(38, 39); // disconnected component
        edge(0, 22);
        edge(0, 22); // parallel physical ports
        for (uint32_t index = 0; index < 12; ++index)
        {
            const uint32_t left = random() % 38;
            const uint32_t right = random() % 38;
            if (left != right)
            {
                edge(left, right);
            }
        }

        std::vector<uint32_t> hosts;
        std::vector<bool> covered(nodeCount, false);
        for (const auto& rule : rules)
        {
            for (const auto& node : rule.nodes)
            {
                covered[node.nodeId] = true;
                if (node.isHost)
                {
                    hosts.push_back(node.nodeId);
                }
            }
        }
        std::sort(hosts.begin(), hosts.end());
        hosts.erase(std::unique(hosts.begin(), hosts.end()), hosts.end());

        for (const auto& options : {UbRuleRoutingCacheOptions{},
                                    UbRuleRoutingCacheOptions{0, 0, 0, 0, 0},
                                    UbRuleRoutingCacheOptions{1, 160, 1, 160, 1}})
        {
            auto table = std::make_shared<UbRuleRoutingTable>(options);
            for (const auto& link : links)
            {
                table->AddTopologyLink(link);
            }
            for (const auto& rule : rules)
            {
                table->AddTopologyRule(rule);
            }
            table->PrepareForLookup();
            const auto compression = table->CompressionSnapshot();
            NS_TEST_ASSERT_MSG_EQ((compression.transitions >= 5),
                                  true,
                                  "mixed fixture must exercise compressed transitions");
            for (uint32_t current = 0; current < nodeCount; ++current)
            {
                for (uint32_t destination = 0; destination < nodeCount; ++destination)
                {
                    std::vector<uint16_t> ports;
                    for (const auto& link : links)
                    {
                        if (link.node1 == destination)
                        {
                            ports.push_back(link.port1);
                        }
                        else if (link.node2 == destination)
                        {
                            ports.push_back(link.port2);
                        }
                    }
                    std::sort(ports.begin(), ports.end());
                    ports.erase(std::unique(ports.begin(), ports.end()), ports.end());
                    for (uint16_t port : ports)
                    {
                        const auto expected = covered[destination]
                                                  ? BuildExpectedPhysicalPortCandidates(links,
                                                                                        nodeCount,
                                                                                        current,
                                                                                        destination,
                                                                                        port,
                                                                                        hosts)
                                                  : std::vector<uint16_t>{};
                        std::vector<uint16_t> shortest;
                        std::vector<uint16_t> nonShortest;
                        const bool handled =
                            table->TryLookup(current, destination, port, shortest, nonShortest);
                        NS_TEST_ASSERT_MSG_EQ(handled,
                                              !expected.empty(),
                                              "mixed port handled current=" << current << " dest="
                                                                            << destination
                                                                            << " port=" << port);
                        NS_TEST_ASSERT_MSG_EQ((shortest == expected),
                                              true,
                                              "mixed port candidates current="
                                                  << current << " dest=" << destination
                                                  << " port=" << port);
                        NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(),
                                              true,
                                              "mixed port shortest only");
                    }
                    const auto expectedAny = covered[destination]
                                                 ? BuildExpectedPhysicalNodeCandidates(links,
                                                                                       nodeCount,
                                                                                       current,
                                                                                       destination,
                                                                                       hosts)
                                                 : std::vector<uint16_t>{};
                    std::vector<uint16_t> shortest;
                    std::vector<uint16_t> nonShortest;
                    const bool handled = table->TryLookup(current,
                                                          destination,
                                                          UbRuleDestination::ANY_PORT,
                                                          shortest,
                                                          nonShortest);
                    NS_TEST_ASSERT_MSG_EQ(handled,
                                          !expectedAny.empty(),
                                          "mixed ANY handled current=" << current
                                                                       << " dest=" << destination);
                    NS_TEST_ASSERT_MSG_EQ(
                        (shortest == expectedAny),
                        true,
                        "mixed ANY candidates current=" << current << " dest=" << destination);
                    NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(), true, "mixed ANY shortest only");
                }
            }
        }
    }
};

class UbRuleRoutingRowCacheFailureTest : public TestCase
{
  public:
    UbRuleRoutingRowCacheFailureTest()
        : TestCase("Row cache propagates compute errors and rolls back failed insertion")
    {
    }

    void DoRun() override
    {
        {
            std::promise<void> ownerStarted;
            std::promise<void> waiterEntered;
            std::promise<void> releaseOwner;
            std::atomic<uint32_t> calls{0};
            std::exception_ptr ownerError;
            std::exception_ptr waiterError;
            UbRuleRoutingRowCache<uint32_t> cache(16, 4, 1 << 20, 8, [&waiterEntered]() {
                waiterEntered.set_value();
            });

            std::thread owner([&]() {
                try
                {
                    cache.GetOrCompute(7, [&]() -> std::vector<uint32_t> {
                        ++calls;
                        ownerStarted.set_value();
                        releaseOwner.get_future().wait();
                        throw std::runtime_error("deterministic cache compute failure");
                    });
                }
                catch (...)
                {
                    ownerError = std::current_exception();
                }
            });
            ownerStarted.get_future().wait();
            std::thread waiter([&]() {
                try
                {
                    cache.GetOrCompute(7, [&]() {
                        ++calls;
                        return std::vector<uint32_t>{123};
                    });
                }
                catch (...)
                {
                    waiterError = std::current_exception();
                }
            });
            waiterEntered.get_future().wait();
            releaseOwner.set_value();
            owner.join();
            waiter.join();

            NS_TEST_ASSERT_MSG_EQ((ownerError != nullptr),
                                  true,
                                  "owner must see the compute error");
            NS_TEST_ASSERT_MSG_EQ((waiterError != nullptr),
                                  true,
                                  "waiter must rethrow the same error");
            auto errorText = [](const std::exception_ptr& error) {
                try
                {
                    std::rethrow_exception(error);
                }
                catch (const std::exception& exception)
                {
                    return std::string(exception.what());
                }
                return std::string("non-standard exception");
            };
            NS_TEST_ASSERT_MSG_EQ(errorText(ownerError),
                                  errorText(waiterError),
                                  "owner and waiter must observe the same exception");
            NS_TEST_ASSERT_MSG_EQ(calls.load(),
                                  1u,
                                  "the waiter must not run a second failed compute");
            NS_TEST_ASSERT_MSG_EQ(cache.Snapshot().inFlight,
                                  0u,
                                  "failed call must leave in-flight");

            const auto retry = cache.GetOrCompute(7, [&]() {
                ++calls;
                return std::vector<uint32_t>{99};
            });
            NS_TEST_ASSERT_MSG_EQ((retry != nullptr), true, "retry row must not be null");
            NS_TEST_ASSERT_MSG_EQ((*retry == std::vector<uint32_t>{99}),
                                  true,
                                  "same-key retry must succeed after a failed owner");
            NS_TEST_ASSERT_MSG_EQ(calls.load(), 2u, "retry must run one new compute");
            NS_TEST_ASSERT_MSG_EQ(cache.Snapshot().entries, 1u, "retry row should be resident");
        }

        {
            std::atomic<uint32_t> insertCalls{0};
            UbRuleRoutingRowCache<uint32_t> cache(16, 4, 1 << 20, 8, {}, [&insertCalls]() {
                if (++insertCalls == 1)
                {
                    throw std::bad_alloc();
                }
            });
            const auto first = cache.GetOrCompute(11, []() { return std::vector<uint32_t>{42}; });
            NS_TEST_ASSERT_MSG_EQ((*first == std::vector<uint32_t>{42}),
                                  true,
                                  "failed cache insertion must still return the computed row");
            const auto afterFailure = cache.Snapshot();
            NS_TEST_ASSERT_MSG_EQ(afterFailure.entries,
                                  0u,
                                  "failed insertion must not leave an entry");
            NS_TEST_ASSERT_MSG_EQ(afterFailure.bytes, 0u, "failed insertion must not leave bytes");
            NS_TEST_ASSERT_MSG_EQ(afterFailure.inFlight,
                                  0u,
                                  "failed insertion must drain in-flight");
            NS_TEST_ASSERT_MSG_EQ(cache.ResidentEntriesForTest(),
                                  0u,
                                  "failed insertion must not create a resident entry");

            const auto retry = cache.GetOrCompute(11, []() { return std::vector<uint32_t>{7}; });
            NS_TEST_ASSERT_MSG_EQ((retry != nullptr), true, "insertion retry row must not be null");
            NS_TEST_ASSERT_MSG_EQ((*retry == std::vector<uint32_t>{7}),
                                  true,
                                  "insertion retry row");
            NS_TEST_ASSERT_MSG_EQ(cache.Snapshot().entries, 1u, "insertion retry should cache");
            NS_TEST_ASSERT_MSG_EQ(cache.ResidentEntriesForTest(),
                                  1u,
                                  "insertion retry should have one resident entry");
        }
    }
};

class UbRuleRoutingRowCacheHandleTest : public TestCase
{
  public:
    UbRuleRoutingRowCacheHandleTest()
        : TestCase("Row cache handles distinguish borrowed and private rows")
    {
    }

    void DoRun() override
    {
        using Cache = UbRuleRoutingRowCache<uint32_t>;
        Cache cache(16, 1, 1 << 20, 8);
        std::atomic<uint32_t> computes{0};
        auto borrowed = cache.Acquire(1, [&]() {
            ++computes;
            return std::vector<uint32_t>{11};
        });
        NS_TEST_ASSERT_MSG_EQ((borrowed.Get() != nullptr), true, "handle must return a row");
        const auto* first = borrowed.Get();

        auto again = cache.Acquire(1, [&]() {
            ++computes;
            return std::vector<uint32_t>{99};
        });
        NS_TEST_ASSERT_MSG_EQ(again.Get(), first, "hot handle must reuse the borrowed row");

        auto privateRow = cache.Acquire(2, []() { return std::vector<uint32_t>{22}; });
        NS_TEST_ASSERT_MSG_EQ((privateRow.Get() != nullptr), true, "budget-overflow row");
        NS_TEST_ASSERT_MSG_EQ((privateRow.Get()->at(0) == 22), true, "private row value");
        auto stillBorrowed = cache.Acquire(1, []() { return std::vector<uint32_t>{77}; });
        NS_TEST_ASSERT_MSG_EQ(stillBorrowed.Get(), first, "accepted row must not be evicted");
        NS_TEST_ASSERT_MSG_EQ((stillBorrowed.Get()->at(0) == 11), true, "accepted row value");
        NS_TEST_ASSERT_MSG_EQ(computes.load(), 1u, "hot handle must not recompute");

        Cache disabled(8, 0, 0, 8);
        for (uint32_t key = 1; key <= 4; ++key)
        {
            auto row = disabled.Acquire(key, [key]() { return std::vector<uint32_t>{key * 10}; });
            NS_TEST_ASSERT_MSG_EQ((row.Get() != nullptr), true, "disabled cache serves rows");
            NS_TEST_ASSERT_MSG_EQ((row.Get()->at(0) == key * 10), true, "disabled cache value");
            NS_TEST_ASSERT_MSG_EQ((disabled.Snapshot().entries == 0),
                                  true,
                                  "disabled cache admits nothing");
        }

        bool threw = false;
        try
        {
            cache.Acquire(3, []() -> std::vector<uint32_t> {
                throw std::runtime_error("handle compute failure");
            });
        }
        catch (const std::exception&)
        {
            threw = true;
        }
        NS_TEST_ASSERT_MSG_EQ(threw, true, "handle must propagate compute exceptions");
    }
};

class UbRuleRoutingRowCacheBudgetTest : public TestCase
{
  public:
    UbRuleRoutingRowCacheBudgetTest()
        : TestCase("Admission cache keeps resident payload bounded and releases owners")
    {
    }

    void DoRun() override
    {
        using Cache = UbRuleRoutingRowCache<uint32_t>;
        std::weak_ptr<const Cache::Row> admittedWeak;
        {
            Cache cache(256, 1, 32768, 8);
            auto admitted = cache.GetOrCompute(0, []() { return std::vector<uint32_t>(8192, 0); });
            admittedWeak = admitted;
            admitted.reset();

            for (uint32_t key = 1; key < 256; ++key)
            {
                auto privateRow =
                    cache.GetOrCompute(key, [key]() { return std::vector<uint32_t>(8192, key); });
                std::weak_ptr<const Cache::Row> weak = privateRow;
                NS_TEST_ASSERT_MSG_EQ((privateRow->at(0) == key), true, "private row value");
                const auto snapshot = cache.Snapshot();
                NS_TEST_ASSERT_MSG_EQ((snapshot.bytes <= 32768), true, "resident budget");
                NS_TEST_ASSERT_MSG_EQ((snapshot.entries <= 1), true, "resident entry budget");
                NS_TEST_ASSERT_MSG_EQ(snapshot.evictions, 0u, "admission cache never evicts");
                privateRow.reset();
                NS_TEST_ASSERT_MSG_EQ(weak.expired(), true, "private row must release after use");
            }
            NS_TEST_ASSERT_MSG_EQ(admittedWeak.expired(),
                                  false,
                                  "accepted row must remain resident until destruction");
            NS_TEST_ASSERT_MSG_EQ((cache.Snapshot().privateComputations >= 255),
                                  true,
                                  "all non-admitted rows must be private");
        }
        NS_TEST_ASSERT_MSG_EQ(admittedWeak.expired(),
                              true,
                              "cache destruction releases accepted rows");

        {
            Cache cache(16, 4, 1 << 20, 8);
            Cache other(16, 4, 1 << 20, 8);
            auto first = cache.GetOrCompute(7, []() { return std::vector<uint32_t>{1}; });
            auto second = other.GetOrCompute(7, []() { return std::vector<uint32_t>{2}; });
            NS_TEST_ASSERT_MSG_EQ((first.get() != second.get()),
                                  true,
                                  "instances must not share rows");
            NS_TEST_ASSERT_MSG_EQ((first->at(0) == 1 && second->at(0) == 2),
                                  true,
                                  "instance row values");
        }

        {
            Cache disabled(16, 0, 0, 8);
            auto row = disabled.GetOrCompute(5, []() { return std::vector<uint32_t>(8192, 5); });
            std::weak_ptr<const Cache::Row> weak = row;
            NS_TEST_ASSERT_MSG_EQ((disabled.Snapshot().bytes == 0), true, "disabled cache payload");
            row.reset();
            NS_TEST_ASSERT_MSG_EQ(weak.expired(), true, "disabled cache must not retain payload");
        }

        {
            Cache oversize(256, 1, 1024, 8);
            auto row = oversize.GetOrCompute(5, []() { return std::vector<uint32_t>(8192, 5); });
            std::weak_ptr<const Cache::Row> weak = row;
            NS_TEST_ASSERT_MSG_EQ((oversize.Snapshot().bytes == 0), true, "oversize cache payload");
            NS_TEST_ASSERT_MSG_EQ((oversize.Snapshot().privateComputations > 0),
                                  true,
                                  "oversize row must be served privately");
            row.reset();
            NS_TEST_ASSERT_MSG_EQ(weak.expired(), true, "oversize cache must not retain payload");
        }

        {
            Cache cache(32, 0, 0, 8);
            std::vector<Cache::RowHandle> handles;
            for (uint32_t key = 0; key < 20; ++key)
            {
                handles.push_back(
                    cache.Acquire(key, [key]() { return std::vector<uint32_t>(16, key); }));
                NS_TEST_ASSERT_MSG_EQ((handles.back().Get() != nullptr), true, "overflow row");
                NS_TEST_ASSERT_MSG_EQ((handles.back().Get()->at(0) == key), true, "overflow value");
            }
            NS_TEST_ASSERT_MSG_EQ((cache.Snapshot().entries == 0), true, "overflow does not admit");
        }

        {
            Cache cache(256, 1, 32768, 8);
            std::atomic<uint32_t> computes{0};
            auto accepted = cache.Acquire(1, [&]() {
                ++computes;
                return std::vector<uint32_t>(8192, 1);
            });
            const auto* acceptedPointer = accepted.Get();
            for (uint32_t key = 100; key < 110; ++key)
            {
                auto privateRow = cache.Acquire(key, [&]() {
                    ++computes;
                    return std::vector<uint32_t>(8192, key);
                });
                NS_TEST_ASSERT_MSG_EQ((privateRow.Get() != nullptr),
                                      true,
                                      "phase-shift private row");
            }
            auto acceptedAgain = cache.Acquire(1, [&]() {
                ++computes;
                return std::vector<uint32_t>(8192, 99);
            });
            NS_TEST_ASSERT_MSG_EQ(acceptedAgain.Get(), acceptedPointer, "accepted row stays hot");
            NS_TEST_ASSERT_MSG_EQ(computes.load(), 11u, "phase-shift recomputes private keys");
        }

        std::weak_ptr<const Cache::Row> threadWeak;
        std::thread worker([&threadWeak]() {
            Cache cache(256, 1, 32768, 8);
            auto row = cache.GetOrCompute(9, []() { return std::vector<uint32_t>(8192, 9); });
            threadWeak = row;
            row.reset();
        });
        worker.join();
        NS_TEST_ASSERT_MSG_EQ(threadWeak.expired(), true, "no thread-local strong cache");
    }
};

class UbRuleRoutingExactPrimaryFallbackTest : public TestCase
{
  public:
    UbRuleRoutingExactPrimaryFallbackTest()
        : TestCase("Exact-port primary fallback matches production selector semantics")
    {
    }

    void DoRun() override
    {
        UbTopologyRule rule;
        rule.type = UbTopologyRuleType::DIRECT_SWITCH;
        rule.hasPhysicalLinkOwnership = true;
        rule.nodes.push_back(UbTopologyRuleNode{0, true, {0, 0}});
        rule.nodes.push_back(UbTopologyRuleNode{1, true, {0, 1}});
        rule.nodes.push_back(UbTopologyRuleNode{2, false, {1, 0}});
        rule.physicalLinkIds = {0, 1};

        auto table = std::make_shared<UbRuleRoutingTable>();
        table->AddTopologyLink({0, 0, 2, 0, 0});
        table->AddTopologyLink({1, 0, 2, 1, 1});
        table->AddTopologyRule(rule);
        table->PrepareForLookup();

        std::vector<uint16_t> shortest;
        std::vector<uint16_t> nonShortest;

        const bool exactPort = table->TryLookupWithPrimaryFallback(1, 0, 0, shortest, nonShortest);
        NS_TEST_ASSERT_MSG_EQ(exactPort, true, "connected exact port must be handled");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{0}),
                              true,
                              "exact port candidates");
        NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(), true, "exact port shortest only");

        const bool missingPort =
            table->TryLookupWithPrimaryFallback(1, 0, 1, shortest, nonShortest);
        NS_TEST_ASSERT_MSG_EQ(missingPort, true, "invalid exact port must use primary fallback");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{0}),
                              true,
                              "missing exact port primary candidates");
        NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(), true, "missing exact port shortest only");

        const bool invalidPort =
            table->TryLookupWithPrimaryFallback(1, 0, 99, shortest, nonShortest);
        NS_TEST_ASSERT_MSG_EQ(invalidPort,
                              true,
                              "out-of-range exact port must use primary fallback");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{0}),
                              true,
                              "out-of-range primary candidates");

        const bool anyPort = table->TryLookupWithPrimaryFallback(1,
                                                                 0,
                                                                 UbRuleDestination::ANY_PORT,
                                                                 shortest,
                                                                 nonShortest);
        NS_TEST_ASSERT_MSG_EQ(anyPort, true, "ANY port must be handled");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{0}), true, "ANY candidates");

        shortest.clear();
        nonShortest.clear();
        const bool exactApi = table->TryLookup(1, 0, 1, shortest, nonShortest);
        NS_TEST_ASSERT_MSG_EQ(exactApi, false, "TryLookup must remain exact-only");
        NS_TEST_ASSERT_MSG_EQ(shortest.empty(), true, "exact-only miss has no candidates");

        auto routing = CreateObject<UbRoutingProcess>();
        routing->SetNodeId(1);
        routing->SetRuleRoutingTable(table);
        RoutingKey key;
        key.sip = utils::NodeIdToIp(1).Get();
        key.dip = utils::NodeIdToIp(0, 1).Get();
        key.sport = 0;
        key.dport = 0;
        key.priority = 7;
        key.routingType = RoutingType::PER_FLOW_SHORTEST_PATHS;
        bool selectedShortest = false;
        const int selected = routing->GetOutPort(key, selectedShortest);
        NS_TEST_ASSERT_MSG_EQ(selected, 0, "production exact-port miss must use primary fallback");
        NS_TEST_ASSERT_MSG_EQ(selectedShortest, true, "primary fallback must select shortest port");
        NS_TEST_ASSERT_MSG_EQ(routing->GetOutPort(key, selectedShortest, 0),
                              -1,
                              "ingress filtering must apply after exact-port primary fallback");
        key.dip = utils::NodeIdToIp(0).Get();
        NS_TEST_ASSERT_MSG_EQ(routing->GetOutPort(key, selectedShortest),
                              0,
                              "production ANY lookup must remain unchanged");

        // Compare the real selector objects for the full/index path and the
        // rule path on the same exact-port miss.
        UbNextHopIndexBuilder builder(3, 1);
        builder.AddRoute({1, 0, 0, {0}, {}});
        builder.AddPrimaryRoute(1, 0, {0}, {});
        auto indexedRouting = CreateObject<UbRoutingProcess>();
        indexedRouting->SetNodeId(1);
        indexedRouting->SetNextHopIndex(builder.Build());
        key.dip = utils::NodeIdToIp(0, 1).Get();
        key.routingType = RoutingType::PER_FLOW_SHORTEST_PATHS;
        bool indexedShortest = false;
        bool ruleShortest = false;
        NS_TEST_ASSERT_MSG_EQ(indexedRouting->GetOutPort(key, indexedShortest),
                              routing->GetOutPort(key, ruleShortest),
                              "full/index and rule exact-port selector must match");
        NS_TEST_ASSERT_MSG_EQ(indexedShortest, ruleShortest, "selector shortest flag must match");
        NS_TEST_ASSERT_MSG_EQ((indexedRouting->GetAllOutPorts(utils::NodeIdToIp(0, 1).Get()) ==
                               routing->GetAllOutPorts(utils::NodeIdToIp(0, 1).Get())),
                              true,
                              "raw exact GetAllOutPorts must remain empty on both paths");
        NS_TEST_ASSERT_MSG_EQ(indexedRouting->GetOutPort(key, indexedShortest, 0),
                              routing->GetOutPort(key, ruleShortest, 0),
                              "ingress-filtered selectors must match");
    }
};

class UbRuleRoutingHighDegreeTopologyTest : public TestCase
{
  public:
    UbRuleRoutingHighDegreeTopologyTest()
        : TestCase("High-degree destination keeps all direct-switch candidates")
    {
    }

    void DoRun() override
    {
        constexpr uint32_t hostCount = 12;
        constexpr uint32_t switchNode = hostCount;
        std::vector<UbTopologyLink> links;
        for (uint32_t host = 0; host < hostCount; ++host)
        {
            links.push_back({host, 0, switchNode, static_cast<uint16_t>(host), host});
        }

        UbTopologyRule rule;
        rule.type = UbTopologyRuleType::DIRECT_SWITCH;
        rule.hasPhysicalLinkOwnership = true;
        for (uint32_t host = 0; host < hostCount; ++host)
        {
            rule.nodes.push_back(UbTopologyRuleNode{host, true, {0, host}});
            rule.physicalLinkIds.push_back(host);
        }
        rule.nodes.push_back(UbTopologyRuleNode{switchNode, false, {1, 0}});

        UbRuleRoutingTable table;
        for (const auto& link : links)
        {
            table.AddTopologyLink(link);
        }
        table.AddTopologyRule(rule);
        table.PrepareForLookup();

        for (uint32_t current = 0; current < hostCount; ++current)
        {
            std::vector<uint16_t> shortest;
            std::vector<uint16_t> nonShortest;
            const bool handled = table.TryLookup(current,
                                                 switchNode,
                                                 UbRuleDestination::ANY_PORT,
                                                 shortest,
                                                 nonShortest);
            NS_TEST_ASSERT_MSG_EQ(handled, true, "high-degree destination handled");
            NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{0}),
                                  true,
                                  "high-degree destination uses the host uplink");
            NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(), true, "high-degree shortest only");
        }

        std::vector<uint16_t> shortest;
        std::vector<uint16_t> nonShortest;
        const bool handled = table.TryLookup(0,
                                             switchNode + 100,
                                             UbRuleDestination::ANY_PORT,
                                             shortest,
                                             nonShortest);
        NS_TEST_ASSERT_MSG_EQ(handled, false, "out-of-range destination must not compute a row");
        const bool sourceHandled = table.TryLookup(switchNode + 100,
                                                   0,
                                                   UbRuleDestination::ANY_PORT,
                                                   shortest,
                                                   nonShortest);
        NS_TEST_ASSERT_MSG_EQ(sourceHandled, false, "out-of-range source must not compute a row");
    }
};

class UbRuleRoutingPrimaryFastPathTest : public TestCase
{
  public:
    UbRuleRoutingPrimaryFastPathTest()
        : TestCase("Primary fallback fast path matches the physical baseline")
    {
    }

    void DoRun() override
    {
        constexpr uint32_t nodeCount = 14;
        constexpr uint32_t highDegreeDestination = 4;
        constexpr uint32_t hostDestination = 5;
        const std::vector<uint32_t> hosts = {1, 5, 6, 7, 8, 9, 10, 11, 12};
        std::vector<UbTopologyLink> links;
        std::vector<uint16_t> nextPort(nodeCount, 0);
        uint32_t linkId = 0;
        auto edge = [&](uint32_t left, uint32_t right) {
            links.push_back({left, nextPort[left]++, right, nextPort[right]++, linkId++});
        };

        edge(0, 1); // host behind the switch source
        edge(0, 2);
        edge(0, 2); // parallel physical links
        edge(0, 3);
        edge(2, highDegreeDestination);
        edge(3, highDegreeDestination);
        edge(2, 11); // multi-homed host used as a transit endpoint
        edge(3, 11);
        edge(2, 12);
        for (uint32_t leaf = 5; leaf <= 10; ++leaf)
        {
            edge(highDegreeDestination, leaf);
        }

        auto table = BuildLegacyPhysicalRuleTable(links, nodeCount, hosts);
        for (uint32_t destination : {highDegreeDestination, hostDestination})
        {
            const uint32_t destinationPorts = destination == highDegreeDestination ? 8 : 1;
            for (uint32_t current = 0; current < nodeCount; ++current)
            {
                const auto expectedAny = BuildExpectedPhysicalNodeCandidates(links,
                                                                             nodeCount,
                                                                             current,
                                                                             destination,
                                                                             hosts);
                for (uint32_t port = 0; port < destinationPorts; ++port)
                {
                    const auto expectedExact = BuildExpectedPhysicalPortCandidates(links,
                                                                                   nodeCount,
                                                                                   current,
                                                                                   destination,
                                                                                   port,
                                                                                   hosts);
                    const auto expectedFallback =
                        expectedExact.empty() ? expectedAny : expectedExact;
                    std::vector<uint16_t> shortest;
                    std::vector<uint16_t> nonShortest;
                    const bool handled = table->TryLookupWithPrimaryFallback(current,
                                                                             destination,
                                                                             port,
                                                                             shortest,
                                                                             nonShortest);
                    NS_TEST_ASSERT_MSG_EQ(handled,
                                          !expectedFallback.empty(),
                                          "fallback handled mismatch source "
                                              << current << " destination " << destination
                                              << " port " << port);
                    NS_TEST_ASSERT_MSG_EQ((shortest == expectedFallback),
                                          true,
                                          "fallback candidates mismatch source "
                                              << current << " destination " << destination
                                              << " port " << port);
                    NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(),
                                          true,
                                          "fallback must not invent non-shortest candidates");

                    const bool exactHandled =
                        table->TryLookup(current, destination, port, shortest, nonShortest);
                    NS_TEST_ASSERT_MSG_EQ(exactHandled,
                                          !expectedExact.empty(),
                                          "exact handled mismatch source "
                                              << current << " destination " << destination
                                              << " port " << port);
                    NS_TEST_ASSERT_MSG_EQ((shortest == expectedExact),
                                          true,
                                          "exact candidates mismatch source "
                                              << current << " destination " << destination
                                              << " port " << port);
                }

                // A missing physical port must fall back to the exact ANY union.
                std::vector<uint16_t> shortest;
                std::vector<uint16_t> nonShortest;
                const bool missingPort = table->TryLookupWithPrimaryFallback(current,
                                                                             destination,
                                                                             99,
                                                                             shortest,
                                                                             nonShortest);
                NS_TEST_ASSERT_MSG_EQ(missingPort,
                                      !expectedAny.empty(),
                                      "missing-port fallback mismatch source " << current);
                NS_TEST_ASSERT_MSG_EQ((shortest == expectedAny),
                                      true,
                                      "missing-port candidates mismatch source " << current);
                const bool anyHandled =
                    table->TryLookupWithPrimaryFallback(current,
                                                        destination,
                                                        UbRuleDestination::ANY_PORT,
                                                        shortest,
                                                        nonShortest);
                NS_TEST_ASSERT_MSG_EQ(anyHandled,
                                      !expectedAny.empty(),
                                      "ANY handled mismatch source " << current);
                NS_TEST_ASSERT_MSG_EQ((shortest == expectedAny),
                                      true,
                                      "ANY candidates mismatch source " << current);
            }
        }

        // The production process consumes the same fast fallback for a real
        // exact miss and still falls through to the full-route table when the
        // rule table has no candidates.
        auto routing = CreateObject<UbRoutingProcess>();
        routing->SetNodeId(0);
        routing->SetRuleRoutingTable(table);
        const auto expectedAny =
            BuildExpectedPhysicalNodeCandidates(links, nodeCount, 0, highDegreeDestination, hosts);
        NS_TEST_ASSERT_MSG_EQ((routing->GetAllOutPorts(
                                   utils::NodeIdToIp(highDegreeDestination).Get()) == expectedAny),
                              true,
                              "production ANY candidates must match the physical baseline");
        std::vector<uint16_t> shortest;
        std::vector<uint16_t> nonShortest;
        NS_TEST_ASSERT_MSG_EQ(routing->TryGetRuleCandidatesWithPrimaryFallback(
                                  utils::NodeIdToIp(highDegreeDestination, 6).Get(),
                                  UINT16_MAX,
                                  shortest,
                                  nonShortest),
                              true,
                              "production exact miss must be handled by the fast fallback");
        NS_TEST_ASSERT_MSG_EQ((shortest == expectedAny), true, "production exact-miss candidates");
        routing->AddShortestRoute(utils::NodeIdToIp(13).Get(), {9});
        NS_TEST_ASSERT_MSG_EQ(
            (routing->GetAllOutPorts(utils::NodeIdToIp(13).Get()) == std::vector<uint16_t>{9}),
            true,
            "uncovered destination must fall through to the full-route table");
    }
};

class UbRuleRoutingStaticPrimaryAggregationTest : public TestCase
{
  public:
    UbRuleRoutingStaticPrimaryAggregationTest()
        : TestCase("Static rules keep per-port primary aggregation priority")
    {
    }

    void DoRun() override
    {
        constexpr uint32_t nodeCount = 6;
        const std::vector<uint32_t> hosts = {1};
        std::vector<UbTopologyLink> links;
        std::vector<uint16_t> nextPort(nodeCount, 0);
        uint32_t linkId = 0;
        auto edge = [&](uint32_t left, uint32_t right) {
            links.push_back({left, nextPort[left]++, right, nextPort[right]++, linkId++});
        };
        edge(0, 1); // host behind source
        edge(2, 4); // destination port 0
        edge(3, 4); // destination port 1
        edge(0, 4); // destination port 2, topology candidate from source
        edge(4, 5); // destination port 3, not on the source shortest path

        auto table = BuildLegacyPhysicalRuleTable(links, nodeCount, hosts, false);
        table->AddPortGroup({0, 1, {7}});
        table->AddPortGroup({0, 2, {8}});
        table->AddPortGroup({0, 3, {9}});
        table->AddPortGroup({0, 4, {10}});
        table->AddRule({0, {4, 0}, {1}, {2}});
        table->AddRangeRule({0, 4, 4, 1, {3}, {4}});
        table->PrepareForLookup();

        std::vector<uint16_t> shortest;
        std::vector<uint16_t> nonShortest;
        const bool handled = table->TryLookupWithPrimaryFallback(0, 4, 99, shortest, nonShortest);
        NS_TEST_ASSERT_MSG_EQ(handled, true, "static exact miss must aggregate primary groups");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{1, 7, 9}),
                              true,
                              "exact and range rules must win over topology for their ports");
        NS_TEST_ASSERT_MSG_EQ((nonShortest == std::vector<uint16_t>{8, 10}),
                              true,
                              "static non-shortest groups must be preserved");

        // Wildcard rules cover every port; exact rules still win on their port.
        auto wildcardTable = BuildLegacyPhysicalRuleTable(links, nodeCount, hosts, false);
        wildcardTable->AddPortGroup({0, 1, {7}});
        wildcardTable->AddPortGroup({0, 2, {8}});
        wildcardTable->AddPortGroup({0, 3, {11}});
        wildcardTable->AddPortGroup({0, 4, {12}});
        wildcardTable->AddRule({0, {4, 0}, {1}, {2}});
        wildcardTable->AddRule({0, {4, UbRuleDestination::ANY_PORT}, {3}, {4}});
        wildcardTable->PrepareForLookup();

        NS_TEST_ASSERT_MSG_EQ(
            wildcardTable->TryLookupWithPrimaryFallback(0, 4, 0, shortest, nonShortest),
            true,
            "exact port rule must be handled");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{7}), true, "exact rule wins");
        NS_TEST_ASSERT_MSG_EQ((nonShortest == std::vector<uint16_t>{8}),
                              true,
                              "exact non-shortest wins");
        NS_TEST_ASSERT_MSG_EQ(
            wildcardTable->TryLookupWithPrimaryFallback(0, 4, 1, shortest, nonShortest),
            true,
            "wildcard rule must be handled");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{11}),
                              true,
                              "wildcard shortest group");
        NS_TEST_ASSERT_MSG_EQ((nonShortest == std::vector<uint16_t>{12}),
                              true,
                              "wildcard non-shortest group");
        NS_TEST_ASSERT_MSG_EQ(
            wildcardTable->TryLookupWithPrimaryFallback(0,
                                                        4,
                                                        UbRuleDestination::ANY_PORT,
                                                        shortest,
                                                        nonShortest),
            true,
            "ANY wildcard must be handled");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{11}), true, "ANY wildcard");
        NS_TEST_ASSERT_MSG_EQ((nonShortest == std::vector<uint16_t>{12}),
                              true,
                              "ANY wildcard non-shortest");

        // An existing exact rule with one empty group is completed from the
        // full-table primary groups, not treated as a complete result.
        auto partialTable = BuildLegacyPhysicalRuleTable(links, nodeCount, hosts, false);
        partialTable->AddPortGroup({0, 1, {7}});
        partialTable->AddPortGroup({0, 3, {9}});
        partialTable->AddPortGroup({0, 4, {10}});
        partialTable->AddRule({0, {4, 0}, {1}, {}});
        partialTable->AddRangeRule({0, 4, 4, 1, {3}, {4}});
        partialTable->PrepareForLookup();
        NS_TEST_ASSERT_MSG_EQ(
            partialTable->TryLookupWithPrimaryFallback(0, 4, 0, shortest, nonShortest),
            true,
            "partial exact rule must be completed from primary");
        NS_TEST_ASSERT_MSG_EQ((shortest == std::vector<uint16_t>{7}),
                              true,
                              "partial exact shortest group must keep rule precedence");
        NS_TEST_ASSERT_MSG_EQ((nonShortest == std::vector<uint16_t>{10}),
                              true,
                              "partial exact empty non-shortest must be filled from primary");
    }
};

class UbRuleRoutingBoundedCacheTest : public TestCase
{
  public:
    UbRuleRoutingBoundedCacheTest()
        : TestCase("Bounded rule-routing caches keep complete physical candidates")
    {
    }

    void DoRun() override
    {
        const auto fixture = BuildResidualShortestPathFixture();
        const uint32_t nodeCount = fixture.nodeTypes.size();
        const std::vector<UbRuleRoutingCacheOptions> budgets{
            UbRuleRoutingCacheOptions{0, 0, 0, 0, 0},
            UbRuleRoutingCacheOptions{1, 1, 1, 1, 1},
            UbRuleRoutingCacheOptions{},
            UbRuleRoutingCacheOptions{256, 1 << 24, 256, 1 << 24, 8},
        };

        for (const auto& budget : budgets)
        {
            const auto rules = BuildResidualRuleTable(budget);
            for (uint32_t current = 0; current < nodeCount; ++current)
            {
                for (uint32_t destination = 0; destination < nodeCount; ++destination)
                {
                    // Two eight-node regions cover nodes 0..15; nodes 16 and 17
                    // intentionally sit outside every topology rule.
                    const bool covered = destination < 16;
                    std::vector<uint16_t> shortest;
                    std::vector<uint16_t> nonShortest;
                    const bool handled = rules->TryLookup(current,
                                                          destination,
                                                          UbRuleDestination::ANY_PORT,
                                                          shortest,
                                                          nonShortest);
                    const auto expectedAny =
                        covered ? BuildExpectedPhysicalNodeCandidates(fixture.links,
                                                                      nodeCount,
                                                                      current,
                                                                      destination,
                                                                      fixture.ruleHosts)
                                : std::vector<uint16_t>{};
                    NS_TEST_ASSERT_MSG_EQ(handled,
                                          !expectedAny.empty(),
                                          "bounded ANY handled mismatch");
                    NS_TEST_ASSERT_MSG_EQ((shortest == expectedAny),
                                          true,
                                          "bounded ANY candidate mismatch for current "
                                              << current << " destination " << destination);
                    NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(),
                                          true,
                                          "topology candidates remain shortest-only");

                    std::vector<uint16_t> ports;
                    for (const auto& link : fixture.links)
                    {
                        if (link.node1 == destination)
                        {
                            ports.push_back(link.port1);
                        }
                        else if (link.node2 == destination)
                        {
                            ports.push_back(link.port2);
                        }
                    }
                    std::sort(ports.begin(), ports.end());
                    ports.erase(std::unique(ports.begin(), ports.end()), ports.end());
                    for (uint16_t port : ports)
                    {
                        shortest.clear();
                        nonShortest.clear();
                        const bool portHandled =
                            rules->TryLookup(current, destination, port, shortest, nonShortest);
                        const auto expected =
                            covered ? BuildExpectedPhysicalPortCandidates(fixture.links,
                                                                          nodeCount,
                                                                          current,
                                                                          destination,
                                                                          port,
                                                                          fixture.ruleHosts)
                                    : std::vector<uint16_t>{};
                        NS_TEST_ASSERT_MSG_EQ(portHandled,
                                              !expected.empty(),
                                              "bounded port handled mismatch");
                        NS_TEST_ASSERT_MSG_EQ((shortest == expected),
                                              true,
                                              "bounded port candidate mismatch for current "
                                                  << current << " destination " << destination
                                                  << " port " << port);
                        NS_TEST_ASSERT_MSG_EQ(nonShortest.empty(),
                                              true,
                                              "topology port candidates remain shortest-only");
                    }
                }
            }

            const auto distance = rules->DistanceCacheSnapshot();
            const auto upstream = rules->UpstreamCacheSnapshot();
            NS_TEST_ASSERT_MSG_EQ((distance.entries <= budget.distanceEntries),
                                  true,
                                  "distance resident entries exceed the configured budget");
            NS_TEST_ASSERT_MSG_EQ((distance.bytes <= budget.distanceBytes),
                                  true,
                                  "distance resident bytes exceed the configured budget");
            NS_TEST_ASSERT_MSG_EQ((upstream.entries <= budget.upstreamEntries),
                                  true,
                                  "upstream resident entries exceed the configured budget");
            NS_TEST_ASSERT_MSG_EQ((upstream.bytes <= budget.upstreamBytes),
                                  true,
                                  "upstream resident bytes exceed the configured budget");
        }

        const auto bounded =
            BuildResidualRuleTable(UbRuleRoutingCacheOptions{2, 1 << 20, 2, 1 << 20, 8});
        const auto reference =
            BuildResidualRuleTable(UbRuleRoutingCacheOptions{256, 1 << 24, 256, 1 << 24, 8});
        for (uint32_t cycle = 0; cycle < 3; ++cycle)
        {
            for (uint32_t destination : fixture.ruleHosts)
            {
                for (uint32_t current = 0; current < nodeCount; ++current)
                {
                    std::vector<uint16_t> boundedShortest;
                    std::vector<uint16_t> boundedNonShortest;
                    std::vector<uint16_t> referenceShortest;
                    std::vector<uint16_t> referenceNonShortest;
                    const bool boundedHandled = bounded->TryLookup(current,
                                                                   destination,
                                                                   UbRuleDestination::ANY_PORT,
                                                                   boundedShortest,
                                                                   boundedNonShortest);
                    const bool referenceHandled = reference->TryLookup(current,
                                                                       destination,
                                                                       UbRuleDestination::ANY_PORT,
                                                                       referenceShortest,
                                                                       referenceNonShortest);
                    NS_TEST_ASSERT_MSG_EQ(boundedHandled,
                                          referenceHandled,
                                          "cyclic bounded handled mismatch");
                    NS_TEST_ASSERT_MSG_EQ((boundedShortest == referenceShortest),
                                          true,
                                          "cyclic bounded candidate mismatch");
                    NS_TEST_ASSERT_MSG_EQ((boundedNonShortest == referenceNonShortest),
                                          true,
                                          "cyclic bounded non-shortest mismatch");
                }
            }
        }
        const auto distance = bounded->DistanceCacheSnapshot();
        const auto upstream = bounded->UpstreamCacheSnapshot();
        NS_TEST_ASSERT_MSG_EQ((distance.entries <= 2), true, "cyclic distance rows exceed two");
        NS_TEST_ASSERT_MSG_EQ((upstream.entries <= 2), true, "cyclic upstream rows exceed two");
        NS_TEST_ASSERT_MSG_EQ(distance.evictions, 0u, "admission cache must not evict");
        NS_TEST_ASSERT_MSG_EQ(upstream.evictions, 0u, "admission cache must not evict");
        NS_TEST_ASSERT_MSG_EQ((distance.entries > 0), true, "distance rows must be accepted");
        NS_TEST_ASSERT_MSG_EQ((upstream.entries > 0), true, "upstream rows must be accepted");
        NS_TEST_ASSERT_MSG_EQ((distance.privateComputations > 0),
                              true,
                              "budget overflow must serve private rows");
    }
};

class UbRuleRoutingSingleFlightTest : public TestCase
{
  public:
    UbRuleRoutingSingleFlightTest()
        : TestCase("Bounded single-flight coalesces concurrent same-row queries")
    {
    }

    void DoRun() override
    {
        constexpr uint32_t width = 256;
        constexpr uint32_t height = 256;
        constexpr uint32_t nodeCount = width * height;
        constexpr uint32_t threadCount = 16;
        auto rules = std::make_shared<UbRuleRoutingTable>(
            UbRuleRoutingCacheOptions{4, 1 << 20, 4, 1 << 20, threadCount});

        auto nodeId = [](uint32_t x, uint32_t y) { return y * width + x; };
        UbTopologyRule rule;
        rule.type = UbTopologyRuleType::DIMENSION;
        rule.shape = {width, height};
        rule.connections = {UbDimensionConnection::LINE, UbDimensionConnection::LINE};
        for (uint32_t y = 0; y < height; ++y)
        {
            for (uint32_t x = 0; x < width; ++x)
            {
                rule.nodes.push_back(UbTopologyRuleNode{nodeId(x, y), true, {x, y}});
            }
        }
        for (uint32_t y = 0; y < height; ++y)
        {
            for (uint32_t x = 0; x < width; ++x)
            {
                if (x + 1 < width)
                {
                    rules->AddTopologyLink(
                        {nodeId(x, y), 0, nodeId(x + 1, y), 1, UbTopologyLink::NO_LINK_ID});
                }
                if (y + 1 < height)
                {
                    rules->AddTopologyLink(
                        {nodeId(x, y), 2, nodeId(x, y + 1), 3, UbTopologyLink::NO_LINK_ID});
                }
            }
        }
        rules->AddTopologyRule(rule);
        rules->PrepareForLookup();

        std::barrier startBarrier(threadCount + 1);
        std::barrier distinctBarrier(threadCount + 1);
        std::vector<std::thread> workers;
        workers.reserve(threadCount);
        for (uint32_t thread = 0; thread < threadCount; ++thread)
        {
            workers.emplace_back([&, thread]() {
                std::vector<uint16_t> shortest;
                std::vector<uint16_t> nonShortest;
                startBarrier.arrive_and_wait();
                for (uint32_t repetition = 0; repetition < 8; ++repetition)
                {
                    shortest.clear();
                    nonShortest.clear();
                    rules->TryLookup(0,
                                     nodeCount - 1,
                                     UbRuleDestination::ANY_PORT,
                                     shortest,
                                     nonShortest);
                }
                // Distinct destination rows let the bounded in-flight registry
                // expose more than one concurrent cold computation.
                distinctBarrier.arrive_and_wait();
                for (uint32_t repetition = 0; repetition < 8; ++repetition)
                {
                    shortest.clear();
                    nonShortest.clear();
                    rules->TryLookup(0,
                                     nodeCount - 1 - thread,
                                     UbRuleDestination::ANY_PORT,
                                     shortest,
                                     nonShortest);
                }
            });
        }
        startBarrier.arrive_and_wait();
        distinctBarrier.arrive_and_wait();
        for (auto& worker : workers)
        {
            worker.join();
        }

        const auto distance = rules->DistanceCacheSnapshot();
        const auto upstream = rules->UpstreamCacheSnapshot();
        NS_TEST_ASSERT_MSG_EQ((distance.maxInFlight > 1),
                              true,
                              "distance cache must coalesce concurrent cold callers");
        NS_TEST_ASSERT_MSG_EQ((upstream.maxInFlight > 1),
                              true,
                              "upstream cache must coalesce concurrent cold callers");
        NS_TEST_ASSERT_MSG_EQ((distance.entries <= 4), true, "distance resident budget");
        NS_TEST_ASSERT_MSG_EQ((upstream.entries <= 4), true, "upstream resident budget");
        NS_TEST_ASSERT_MSG_EQ(distance.inFlight, 0u, "distance in-flight calls must drain");
        NS_TEST_ASSERT_MSG_EQ(upstream.inFlight, 0u, "upstream in-flight calls must drain");
    }
};

class UbSharedRuleTableConcurrentLookupTest : public TestCase
{
  public:
    UbSharedRuleTableConcurrentLookupTest()
        : TestCase("Shared structured table supports deterministic concurrent cold lookups")
    {
    }

    void DoRun() override
    {
        const auto fixture = BuildResidualShortestPathFixture();
        const uint32_t nodeCount = fixture.nodeTypes.size();
        std::stringstream payload(BuildResidualShortestPathPayload(fixture));
        const auto config = utils::UbUtils::ReadStructuredTopologyConfig(payload);
        auto rules = std::make_shared<UbRuleRoutingTable>(
            UbRuleRoutingCacheOptions{2, 1 << 20, 2, 1 << 20, 8});
        for (const auto& link : config.links)
        {
            rules->AddTopologyLink({link.node1,
                                    static_cast<uint16_t>(link.port1),
                                    link.node2,
                                    static_cast<uint16_t>(link.port2),
                                    link.linkId});
        }
        for (const auto& rule : config.topologyRules)
        {
            rules->AddTopologyRule(rule);
        }
        rules->PrepareForLookup();

        std::vector<Ptr<UbRoutingProcess>> processes(nodeCount);
        for (uint32_t nodeId = 0; nodeId < nodeCount; ++nodeId)
        {
            processes[nodeId] = CreateObject<UbRoutingProcess>();
            processes[nodeId]->SetNodeId(nodeId);
            processes[nodeId]->SetRuleRoutingTable(rules);
        }

        struct Query
        {
            uint32_t currentNodeId;
            uint32_t destinationNodeId;
            uint32_t destinationPortId;
            uint32_t destinationIp;
            bool expectedHandled;
            std::vector<uint16_t> expectedShortest;
        };

        struct Result
        {
            bool handled;
            std::vector<uint16_t> shortest;
            std::vector<uint16_t> nonShortest;
        };

        constexpr uint32_t threadCount = 8;
        const std::vector<uint32_t> sources{0, 1, 2, 3, 8, 9, 10, 11};
        std::vector<std::vector<Query>> queries(threadCount);
        for (uint32_t thread = 0; thread < threadCount; ++thread)
        {
            auto addQuery = [&](uint32_t current, uint32_t destination, uint32_t destinationPort) {
                std::vector<uint16_t> expected;
                if (std::find(fixture.ruleHosts.begin(), fixture.ruleHosts.end(), destination) !=
                    fixture.ruleHosts.end())
                {
                    expected = destinationPort == UbRuleDestination::ANY_PORT
                                   ? BuildExpectedPhysicalNodeCandidates(fixture.links,
                                                                         nodeCount,
                                                                         current,
                                                                         destination,
                                                                         fixture.ruleHosts)
                                   : BuildExpectedPhysicalPortCandidates(fixture.links,
                                                                         nodeCount,
                                                                         current,
                                                                         destination,
                                                                         destinationPort,
                                                                         fixture.ruleHosts);
                }
                const uint32_t destinationIp =
                    destinationPort == UbRuleDestination::ANY_PORT
                        ? utils::NodeIdToIp(destination).Get()
                        : utils::NodeIdToIp(destination, destinationPort).Get();
                queries[thread].push_back(Query{current,
                                                destination,
                                                destinationPort,
                                                destinationIp,
                                                !expected.empty(),
                                                std::move(expected)});
            };

            // All workers first hit the same destination distance/upstream rows. The second
            // query in each worker targets a different destination, with node and port lookups
            // interleaved so predecessor and destination rows are initialized together.
            addQuery(sources[thread],
                     3,
                     thread % 2 == 0 ? UbRuleDestination::ANY_PORT : thread % 3);
            const uint32_t differentDestination =
                fixture.ruleHosts[(thread + 4) % fixture.ruleHosts.size()];
            addQuery(sources[thread],
                     differentDestination,
                     thread % 3 == 0 ? UbRuleDestination::ANY_PORT : thread % 3);
            addQuery(sources[thread], 0, thread % 3);
        }
        // Invalid and uncovered lookups must stay clean misses on the same shared table.
        auto addInvalidQuery =
            [&](uint32_t thread, uint32_t current, uint32_t destination, uint32_t destinationPort) {
                const uint32_t destinationIp =
                    destinationPort == UbRuleDestination::ANY_PORT
                        ? utils::NodeIdToIp(destination).Get()
                        : utils::NodeIdToIp(destination, destinationPort).Get();
                queries[thread].push_back(
                    Query{current, destination, destinationPort, destinationIp, false, {}});
            };
        addInvalidQuery(0, nodeCount + 10, 3, UbRuleDestination::ANY_PORT);
        addInvalidQuery(1, 1, nodeCount + 10, UbRuleDestination::ANY_PORT);
        addInvalidQuery(2, 2, 3, 200);
        addInvalidQuery(3, 3, 16, UbRuleDestination::ANY_PORT);
        addInvalidQuery(4, 17, 0, UbRuleDestination::ANY_PORT);
        addInvalidQuery(5, 16, 0, UbRuleDestination::ANY_PORT);
        addInvalidQuery(6, 6, 17, UbRuleDestination::ANY_PORT);
        addInvalidQuery(7, 7, 3, 200);

        std::barrier startBarrier(threadCount + 1);
        std::barrier sameDestinationBarrier(threadCount);
        std::vector<std::vector<Result>> results(threadCount);
        std::vector<std::thread> workers;
        workers.reserve(threadCount);
        for (uint32_t thread = 0; thread < threadCount; ++thread)
        {
            workers.emplace_back([&, thread]() {
                auto runQuery = [&](const Query& query) {
                    Result result{false, {999}, {888}};
                    if (query.currentNodeId < processes.size())
                    {
                        result.handled = processes[query.currentNodeId]->TryGetRuleCandidates(
                            query.destinationIp,
                            result.shortest,
                            result.nonShortest);
                    }
                    else
                    {
                        result.handled = rules->TryLookup(query.currentNodeId,
                                                          query.destinationNodeId,
                                                          query.destinationPortId,
                                                          result.shortest,
                                                          result.nonShortest);
                    }
                    results[thread].push_back(std::move(result));
                };
                startBarrier.arrive_and_wait();
                // Repetition covers same-row warm reads without using test assertions in workers.
                runQuery(queries[thread][0]);
                runQuery(queries[thread][0]);
                sameDestinationBarrier.arrive_and_wait();
                for (std::size_t index = 1; index < queries[thread].size(); ++index)
                {
                    runQuery(queries[thread][index]);
                    runQuery(queries[thread][index]);
                }
            });
        }
        startBarrier.arrive_and_wait();
        for (auto& worker : workers)
        {
            worker.join();
        }

        for (uint32_t thread = 0; thread < threadCount; ++thread)
        {
            NS_TEST_ASSERT_MSG_EQ(results[thread].size(),
                                  queries[thread].size() * 2,
                                  "every concurrent query must return twice");
            for (std::size_t index = 0; index < queries[thread].size(); ++index)
            {
                for (uint32_t repetition = 0; repetition < 2; ++repetition)
                {
                    const auto& query = queries[thread][index];
                    const auto& result = results[thread][index * 2 + repetition];
                    NS_TEST_ASSERT_MSG_EQ(result.handled,
                                          query.expectedHandled,
                                          "concurrent handled mismatch for source "
                                              << query.currentNodeId << " destination "
                                              << query.destinationNodeId << " port "
                                              << query.destinationPortId);
                    NS_TEST_ASSERT_MSG_EQ((result.shortest == query.expectedShortest),
                                          true,
                                          "concurrent shortest candidates mismatch for source "
                                              << query.currentNodeId << " destination "
                                              << query.destinationNodeId << " port "
                                              << query.destinationPortId);
                    NS_TEST_ASSERT_MSG_EQ(result.nonShortest.empty(),
                                          true,
                                          "structured cold and warm queries remain shortest-only");
                }
            }
        }
        const auto distance = rules->DistanceCacheSnapshot();
        const auto upstream = rules->UpstreamCacheSnapshot();
        NS_TEST_ASSERT_MSG_EQ((distance.entries <= 2),
                              true,
                              "concurrent distance rows exceed the configured budget");
        NS_TEST_ASSERT_MSG_EQ((upstream.entries <= 2),
                              true,
                              "concurrent upstream rows exceed the configured budget");
        NS_TEST_ASSERT_MSG_EQ(distance.inFlight, 0u, "distance in-flight calls must drain");
        NS_TEST_ASSERT_MSG_EQ(upstream.inFlight, 0u, "upstream in-flight calls must drain");
        NS_TEST_ASSERT_MSG_EQ((distance.maxInFlight >= 1),
                              true,
                              "distance single-flight must observe a call");
        NS_TEST_ASSERT_MSG_EQ((upstream.maxInFlight >= 1),
                              true,
                              "upstream single-flight must observe a call");
    }
};

class UbTopologyLookupFallbackTest : public TestCase
{
  public:
    UbTopologyLookupFallbackTest()
        : TestCase("Unproven topology destinations fall back to exact routing")
    {
    }

    void DoRun() override
    {
        auto rules = std::make_shared<UbRuleRoutingTable>();
        rules->AddTopologyLink({0, 0, 1, 0});
        rules->AddTopologyLink({1, 1, 2, 0});
        rules->AddTopologyRule({UbTopologyRuleType::DIMENSION,
                                {2},
                                {UbDimensionConnection::LINE},
                                {{0, true, {0}}, {1, true, {1}}}});
        rules->PrepareForLookup();

        std::vector<uint16_t> shortest;
        std::vector<uint16_t> nonShortest;
        NS_TEST_ASSERT_MSG_EQ(
            rules->TryLookup(0, 2, UbRuleDestination::ANY_PORT, shortest, nonShortest),
            false,
            "a destination outside certified regions must remain unhandled");
        NS_TEST_ASSERT_MSG_EQ(shortest.empty(), true, "unproven topology lookup must clear output");

        auto routing = CreateObject<UbRoutingProcess>();
        routing->SetNodeId(0);
        routing->SetRuleRoutingTable(rules);
        routing->AddShortestRoute(utils::NodeIdToIp(2).Get(), {5});
        RoutingKey key{};
        key.sip = utils::NodeIdToIp(0).Get();
        key.dip = utils::NodeIdToIp(2).Get();
        key.routingType = RoutingType::PER_FLOW_SHORTEST_PATHS;
        bool selectedShortestPath = false;
        NS_TEST_ASSERT_MSG_EQ(routing->GetOutPort(key, selectedShortestPath),
                              5,
                              "topology miss must continue to the full-route table");
    }
};

class UbGeneratedCompressedTransitionsTest : public TestCase
{
  public:
    UbGeneratedCompressedTransitionsTest()
        : TestCase("Production Python artifacts activate exact compressed transitions")
    {
    }

    void DoRun() override
    {
        for (const char* variable : {"UB_STRUCTURED_TEST_TOPOLOGY",
                                     "UB_STRUCTURED_TEST_LAYERED_TOPOLOGY",
                                     "UB_STRUCTURED_TEST_COMPRESSION_TOPOLOGY"})
        {
            const char* path = std::getenv(variable);
            if (path == nullptr)
            {
                continue;
            }
            std::ifstream input(path);
            NS_TEST_ASSERT_MSG_EQ(input.is_open(), true, "compressed fixture must open");
            const auto config = utils::UbUtils::ReadStructuredTopologyConfig(input);
            if (config.topologyRules.empty())
            {
                continue;
            }
            auto rules = std::make_shared<UbRuleRoutingTable>();
            for (const auto& group : config.portGroups)
            {
                rules->AddPortGroup(group);
            }
            for (const auto& rule : config.routingRules)
            {
                rules->AddRule(rule);
            }
            for (const auto& range : config.routingRangeRules)
            {
                rules->AddRangeRule(range);
            }
            for (const auto& link : config.links)
            {
                rules->AddTopologyLink({link.node1,
                                        static_cast<uint16_t>(link.port1),
                                        link.node2,
                                        static_cast<uint16_t>(link.port2),
                                        link.linkId});
            }
            for (const auto& rule : config.topologyRules)
            {
                rules->AddTopologyRule(rule);
            }
            rules->PrepareForLookup();
            const auto compression = rules->CompressionSnapshot();
            if (std::string(variable) == "UB_STRUCTURED_TEST_COMPRESSION_TOPOLOGY")
            {
                NS_TEST_ASSERT_MSG_EQ((compression.transitions > 0),
                                      true,
                                      "compression fixture did not activate a transition");
            }
        }
    }
};

class UbStaticRuleQueryFixtureTest : public TestCase
{
  public:
    UbStaticRuleQueryFixtureTest()
        : TestCase("Production loader dispatches static rule query fixture")
    {
    }

    void DoRun() override
    {
        const char* topologyPath = std::getenv("UB_STRUCTURED_TEST_STATIC_TOPOLOGY");
        const char* queryPath = std::getenv("UB_STRUCTURED_TEST_STATIC_QUERY");
        if (topologyPath == nullptr || queryPath == nullptr)
        {
            return;
        }
        Config::Reset();
        std::ifstream topology(topologyPath);
        NS_TEST_ASSERT_MSG_EQ(topology.is_open(), true, "static-rule topology must open");
        const auto config = utils::UbUtils::ReadStructuredTopologyConfig(topology);
        utils::UbUtils::Get()->InstallStructuredTopology(config, Time(0), 1);

        auto rules = std::make_shared<UbRuleRoutingTable>();
        for (const auto& group : config.portGroups)
        {
            rules->AddPortGroup(group);
        }
        for (const auto& rule : config.routingRules)
        {
            rules->AddRule(rule);
        }
        for (const auto& range : config.routingRangeRules)
        {
            rules->AddRangeRule(range);
        }
        for (const auto& link : config.links)
        {
            rules->AddTopologyLink({link.node1,
                                    static_cast<uint16_t>(link.port1),
                                    link.node2,
                                    static_cast<uint16_t>(link.port2),
                                    link.linkId});
        }
        for (const auto& rule : config.topologyRules)
        {
            rules->AddTopologyRule(rule);
        }
        rules->PrepareForLookup();

        std::ifstream queries(queryPath);
        NS_TEST_ASSERT_MSG_EQ(queries.is_open(), true, "static-rule query fixture must open");
        std::string mode;
        uint32_t current = 0;
        uint32_t destination = 0;
        uint32_t destinationPort = 0;
        uint32_t expectedHandled = 0;
        while (queries >> mode >> current >> destination >> destinationPort >> expectedHandled)
        {
            uint32_t shortestCount = 0;
            uint32_t nonShortestCount = 0;
            std::vector<uint16_t> expectedShortest;
            std::vector<uint16_t> expectedNonShortest;
            queries >> shortestCount;
            for (uint32_t index = 0; index < shortestCount; ++index)
            {
                uint16_t port = 0;
                queries >> port;
                expectedShortest.push_back(port);
            }
            queries >> nonShortestCount;
            for (uint32_t index = 0; index < nonShortestCount; ++index)
            {
                uint16_t port = 0;
                queries >> port;
                expectedNonShortest.push_back(port);
            }
            std::vector<uint16_t> expectedUnion = expectedShortest;
            expectedUnion.insert(expectedUnion.end(),
                                 expectedNonShortest.begin(),
                                 expectedNonShortest.end());
            std::sort(expectedUnion.begin(), expectedUnion.end());
            expectedUnion.erase(std::unique(expectedUnion.begin(), expectedUnion.end()),
                                expectedUnion.end());

            std::vector<uint16_t> shortest;
            std::vector<uint16_t> nonShortest;
            bool handled = false;
            if (mode == "try")
            {
                handled =
                    rules->TryLookup(current, destination, destinationPort, shortest, nonShortest);
            }
            else if (mode == "exact")
            {
                handled = rules->TryLookupExact(current,
                                                destination,
                                                destinationPort,
                                                shortest,
                                                nonShortest);
            }
            else if (mode == "primary")
            {
                handled = rules->TryLookupWithPrimaryFallback(current,
                                                              destination,
                                                              destinationPort,
                                                              shortest,
                                                              nonShortest);
            }
            else if (mode == "get_all")
            {
                const uint32_t destinationIp =
                    destinationPort == UbRuleDestination::ANY_PORT
                        ? utils::NodeIdToIp(destination).Get()
                        : utils::NodeIdToIp(destination, static_cast<uint32_t>(destinationPort))
                              .Get();
                auto routing =
                    NodeList::GetNode(current)->GetObject<UbSwitch>()->GetRoutingProcess();
                const auto actual = routing->GetAllOutPorts(destinationIp);
                const bool expected = !expectedUnion.empty();
                NS_TEST_ASSERT_MSG_EQ(actual.empty(), !expected, "get_all handled mismatch");
                NS_TEST_ASSERT_MSG_EQ((actual == expectedUnion),
                                      true,
                                      "get_all candidate mismatch");
                continue;
            }
            else if (mode == "get_out")
            {
                const uint32_t destinationIp =
                    destinationPort == UbRuleDestination::ANY_PORT
                        ? utils::NodeIdToIp(destination).Get()
                        : utils::NodeIdToIp(destination, static_cast<uint32_t>(destinationPort))
                              .Get();
                RoutingKey key;
                key.sip = utils::NodeIdToIp(current).Get();
                key.dip = destinationIp;
                key.sport = 0;
                key.dport = 0;
                key.priority = 7;
                key.routingType = RoutingType::PER_FLOW_ALL_PATHS;
                bool selectedShortest = false;
                auto routing =
                    NodeList::GetNode(current)->GetObject<UbSwitch>()->GetRoutingProcess();
                const int selected = routing->GetOutPort(key, selectedShortest);
                if (expectedUnion.empty())
                {
                    NS_TEST_ASSERT_MSG_EQ(selected, -1, "get_out must miss");
                }
                else
                {
                    NS_TEST_ASSERT_MSG_EQ((selected >= 0), true, "get_out must select");
                    NS_TEST_ASSERT_MSG_EQ(
                        (std::find(expectedUnion.begin(), expectedUnion.end(), selected) !=
                         expectedUnion.end()),
                        true,
                        "get_out selected a port outside the expected candidate set");
                }
                continue;
            }
            else
            {
                NS_TEST_ASSERT_MSG_EQ(false, true, "unknown query fixture mode");
            }

            NS_TEST_ASSERT_MSG_EQ(handled, (expectedHandled != 0), "direct query handled mismatch");
            std::sort(shortest.begin(), shortest.end());
            std::sort(nonShortest.begin(), nonShortest.end());
            NS_TEST_ASSERT_MSG_EQ((shortest == expectedShortest),
                                  true,
                                  "direct query shortest mismatch");
            NS_TEST_ASSERT_MSG_EQ((nonShortest == expectedNonShortest),
                                  true,
                                  "direct query non-shortest mismatch");
        }
        Simulator::Destroy();
        Config::Reset();
    }
};

class UbGeneratedPartialCoverageFallbackTest : public TestCase
{
  public:
    UbGeneratedPartialCoverageFallbackTest()
        : TestCase("Production Python artifact installs partial-coverage fallback")
    {
    }

    void DoRun() override
    {
        const char* generatedTopology = std::getenv("UB_STRUCTURED_TEST_TOPOLOGY");
        if (generatedTopology == nullptr)
        {
            return;
        }
        Config::Reset();
        std::ifstream input(generatedTopology);
        NS_TEST_ASSERT_MSG_EQ(input.is_open(), true, "generated structured artifact must open");
        const auto config = utils::UbUtils::ReadStructuredTopologyConfig(input);
        NS_TEST_ASSERT_MSG_EQ((config.tableRouteCount > 0),
                              true,
                              "the production writer must emit uncovered destination fallback");
        if (config.tableRouteCount == 0)
        {
            return;
        }
        utils::UbUtils::Get()->InstallStructuredTopology(config, Time(0), 1);

        const uint32_t nodeCount = config.nodes.size();
        std::vector<UbTopologyLink> links;
        std::vector<uint32_t> hosts;
        for (const auto& link : config.links)
        {
            links.push_back({link.node1,
                             static_cast<uint16_t>(link.port1),
                             link.node2,
                             static_cast<uint16_t>(link.port2),
                             link.linkId});
        }
        for (const auto& node : config.nodes)
        {
            if (node.nodeType == "DEVICE")
            {
                hosts.push_back(node.nodeId);
            }
        }

        // Node 17 is reachable but outside every certified destination region. Check every
        // current node and every sibling physical destination port against the physical baseline.
        std::vector<uint16_t> destinationPorts;
        for (const auto& link : links)
        {
            if (link.node1 == 17)
            {
                destinationPorts.push_back(link.port1);
            }
            else if (link.node2 == 17)
            {
                destinationPorts.push_back(link.port2);
            }
        }
        std::sort(destinationPorts.begin(), destinationPorts.end());
        destinationPorts.erase(std::unique(destinationPorts.begin(), destinationPorts.end()),
                               destinationPorts.end());
        NS_TEST_ASSERT_MSG_EQ(destinationPorts.empty(), false, "unknown host 17 must be reachable");
        for (uint32_t current = 0; current < nodeCount; ++current)
        {
            auto routing = NodeList::GetNode(current)->GetObject<UbSwitch>()->GetRoutingProcess();
            for (uint16_t destinationPort : destinationPorts)
            {
                const auto expected = BuildExpectedPhysicalPortCandidates(links,
                                                                          nodeCount,
                                                                          current,
                                                                          17,
                                                                          destinationPort,
                                                                          hosts);
                const auto actual =
                    routing->GetAllOutPorts(utils::NodeIdToIp(17, destinationPort).Get());
                NS_TEST_ASSERT_MSG_EQ((actual == expected),
                                      true,
                                      "generated fallback mismatch for source "
                                          << current << " destination 17 port " << destinationPort);
            }
            const auto expectedPrimary =
                BuildExpectedPhysicalNodeCandidates(links, nodeCount, current, 17, hosts);
            const auto actualPrimary = routing->GetAllOutPorts(utils::NodeIdToIp(17).Get());
            NS_TEST_ASSERT_MSG_EQ((actualPrimary == expectedPrimary),
                                  true,
                                  "generated primary fallback mismatch for source " << current);
        }

        auto sourceZero = NodeList::GetNode(0)->GetObject<UbSwitch>()->GetRoutingProcess();
        std::vector<uint16_t> shortest;
        std::vector<uint16_t> nonShortest;
        NS_TEST_ASSERT_MSG_EQ(
            sourceZero->TryGetRuleCandidates(utils::NodeIdToIp(17).Get(), shortest, nonShortest),
            false,
            "an uncovered destination must miss rules before the installed index fallback");

        RoutingKey key{};
        key.sip = utils::NodeIdToIp(0).Get();
        key.dip = utils::NodeIdToIp(17).Get();
        key.routingType = RoutingType::PER_FLOW_SHORTEST_PATHS;
        bool selectedShortestPath = false;
        const int selected = sourceZero->GetOutPort(key, selectedShortestPath);
        const auto expected = BuildExpectedPhysicalNodeCandidates(links, nodeCount, 0, 17, hosts);
        NS_TEST_ASSERT_MSG_EQ(
            (selected >= 0 &&
             std::find(expected.begin(), expected.end(), selected) != expected.end()),
            true,
            "real GetOutPort must consume generated uncovered fallback");
        NS_TEST_ASSERT_MSG_EQ(selectedShortestPath,
                              true,
                              "generated fallback must preserve shortest-path selection");

        key.dip = utils::NodeIdToIp(17, destinationPorts.back()).Get();
        const int selectedPhysical = sourceZero->GetOutPort(key, selectedShortestPath);
        const auto expectedPhysical = BuildExpectedPhysicalPortCandidates(links,
                                                                          nodeCount,
                                                                          0,
                                                                          17,
                                                                          destinationPorts.back(),
                                                                          hosts);
        NS_TEST_ASSERT_MSG_EQ(
            (selectedPhysical >= 0 &&
             std::find(expectedPhysical.begin(), expectedPhysical.end(), selectedPhysical) !=
                 expectedPhysical.end()),
            true,
            "real GetOutPort must consume the selected physical-port fallback");

        // The same unknown host remains a valid source for a covered destination.
        auto sourceSeventeen = NodeList::GetNode(17)->GetObject<UbSwitch>()->GetRoutingProcess();
        const auto expectedCovered =
            BuildExpectedPhysicalNodeCandidates(links, nodeCount, 17, 0, hosts);
        shortest.clear();
        nonShortest.clear();
        NS_TEST_ASSERT_MSG_EQ(sourceSeventeen->TryGetRuleCandidates(utils::NodeIdToIp(0).Get(),
                                                                    shortest,
                                                                    nonShortest),
                              !expectedCovered.empty(),
                              "an unknown host as source must retain covered rule routing");
        NS_TEST_ASSERT_MSG_EQ((shortest == expectedCovered),
                              true,
                              "unknown-source covered candidates must match the physical graph");

        auto isolatedSource = NodeList::GetNode(0)->GetObject<UbSwitch>()->GetRoutingProcess();
        NS_TEST_ASSERT_MSG_EQ(isolatedSource->GetAllOutPorts(utils::NodeIdToIp(18).Get()).empty(),
                              true,
                              "an isolated generated destination must not fabricate candidates");
        key.dip = utils::NodeIdToIp(18).Get();
        NS_TEST_ASSERT_MSG_EQ(isolatedSource->GetOutPort(key, selectedShortestPath),
                              -1,
                              "real GetOutPort must keep an isolated destination unreachable");

        Simulator::Destroy();
        Config::Reset();
    }
};

class UbGeneratedLayeredCompositionTest : public TestCase
{
  public:
    UbGeneratedLayeredCompositionTest()
        : TestCase("Production Python artifact executes a multi-layer rule composition")
    {
    }

    void DoRun() override
    {
        const char* generatedTopology = std::getenv("UB_STRUCTURED_TEST_LAYERED_TOPOLOGY");
        if (generatedTopology == nullptr)
        {
            return;
        }
        Config::Reset();
        std::ifstream input(generatedTopology);
        NS_TEST_ASSERT_MSG_EQ(input.is_open(), true, "generated layered artifact must open");
        const auto config = utils::UbUtils::ReadStructuredTopologyConfig(input);
        NS_TEST_ASSERT_MSG_EQ((config.topologyRules.size() >= 4),
                              true,
                              "the four-layer fixture must compose at least four rules");
        NS_TEST_ASSERT_MSG_EQ(config.tableRouteCount,
                              0u,
                              "complete destination coverage must not need table fallback");
        utils::UbUtils::Get()->InstallStructuredTopology(config, Time(0), 1);

        const uint32_t nodeCount = config.nodes.size();
        std::vector<UbTopologyLink> links;
        std::vector<uint32_t> hosts;
        std::map<uint32_t, std::vector<uint16_t>> destinationPorts;
        for (const auto& link : config.links)
        {
            links.push_back({link.node1,
                             static_cast<uint16_t>(link.port1),
                             link.node2,
                             static_cast<uint16_t>(link.port2),
                             link.linkId});
        }
        for (const auto& node : config.nodes)
        {
            if (node.nodeType == "DEVICE")
            {
                hosts.push_back(node.nodeId);
            }
        }
        for (const auto& link : links)
        {
            destinationPorts[link.node1].push_back(link.port1);
            destinationPorts[link.node2].push_back(link.port2);
        }
        for (auto& [node, ports] : destinationPorts)
        {
            std::sort(ports.begin(), ports.end());
            ports.erase(std::unique(ports.begin(), ports.end()), ports.end());
        }

        for (uint32_t destination : hosts)
        {
            for (uint32_t current = 0; current < nodeCount; ++current)
            {
                auto routing =
                    NodeList::GetNode(current)->GetObject<UbSwitch>()->GetRoutingProcess();
                const auto expectedNode = BuildExpectedPhysicalNodeCandidates(links,
                                                                              nodeCount,
                                                                              current,
                                                                              destination,
                                                                              hosts);
                std::vector<uint16_t> shortest;
                std::vector<uint16_t> nonShortest;
                const bool handled =
                    routing->TryGetRuleCandidates(utils::NodeIdToIp(destination).Get(),
                                                  shortest,
                                                  nonShortest);
                NS_TEST_ASSERT_MSG_EQ(handled,
                                      !expectedNode.empty(),
                                      "layered primary rule reachability mismatch for source "
                                          << current << " destination " << destination);
                NS_TEST_ASSERT_MSG_EQ((shortest == expectedNode),
                                      true,
                                      "layered primary rule candidates mismatch for source "
                                          << current << " destination " << destination);
                for (uint16_t destinationPort : destinationPorts[destination])
                {
                    const auto expected = BuildExpectedPhysicalPortCandidates(links,
                                                                              nodeCount,
                                                                              current,
                                                                              destination,
                                                                              destinationPort,
                                                                              hosts);
                    const auto actual = routing->GetAllOutPorts(
                        utils::NodeIdToIp(destination, destinationPort).Get());
                    NS_TEST_ASSERT_MSG_EQ((actual == expected),
                                          true,
                                          "layered physical-port mismatch for source "
                                              << current << " destination " << destination
                                              << " port " << destinationPort);
                }
            }
        }

        auto source = NodeList::GetNode(0)->GetObject<UbSwitch>()->GetRoutingProcess();
        RoutingKey key{};
        key.sip = utils::NodeIdToIp(0).Get();
        key.dip = utils::NodeIdToIp(hosts.back()).Get();
        key.routingType = RoutingType::PER_FLOW_SHORTEST_PATHS;
        bool selectedShortestPath = false;
        const int selected = source->GetOutPort(key, selectedShortestPath);
        const auto expected =
            BuildExpectedPhysicalNodeCandidates(links, nodeCount, 0, hosts.back(), hosts);
        NS_TEST_ASSERT_MSG_EQ(
            (selected >= 0 &&
             std::find(expected.begin(), expected.end(), selected) != expected.end()),
            true,
            "real GetOutPort must use the generated multi-layer rules");
        NS_TEST_ASSERT_MSG_EQ(selectedShortestPath,
                              true,
                              "multi-layer selection must remain shortest-path");

        Simulator::Destroy();
        Config::Reset();
    }
};

class UbLegacyTopologyRuleOwnershipTest : public TestCase
{
  public:
    UbLegacyTopologyRuleOwnershipTest()
        : TestCase("Legacy direct topology rules without ownership keep physical routing")
    {
    }

    void DoRun() override
    {
        UbRuleRoutingTable rules;
        rules.AddTopologyLink({0, 0, 1, 0});
        rules.AddTopologyLink({1, 1, 2, 0});
        rules.AddTopologyRule({UbTopologyRuleType::DIMENSION,
                               {3},
                               {UbDimensionConnection::LINE},
                               {{0, true, {0}}, {1, true, {1}}, {2, true, {2}}}});

        std::vector<uint16_t> shortestPorts{99};
        std::vector<uint16_t> nonShortestPorts{88};
        NS_TEST_ASSERT_MSG_EQ(
            rules.TryLookup(0, 2, UbRuleDestination::ANY_PORT, shortestPorts, nonShortestPorts),
            false,
            "direct topology lookup before Prepare must remain a clean miss");
        NS_TEST_ASSERT_MSG_EQ(shortestPorts.empty() && nonShortestPorts.empty(),
                              true,
                              "an unprepared lookup must clear both candidate groups");

        rules.PrepareForLookup();

        shortestPorts.clear();
        nonShortestPorts.clear();
        NS_TEST_ASSERT_MSG_EQ(
            rules.TryLookup(0, 2, UbRuleDestination::ANY_PORT, shortestPorts, nonShortestPorts),
            true,
            "legacy rules without ownership should retain physical shortest-path routing");
        NS_TEST_ASSERT_MSG_EQ((shortestPorts == std::vector<uint16_t>{0}),
                              true,
                              "legacy line topology should use the physical first-hop port");
    }
};

#ifndef _WIN32
class UbStructuredTopologyRejectsInvalidInputTest : public TestCase
{
  public:
    UbStructuredTopologyRejectsInvalidInputTest()
        : TestCase("Prepared structured protocol rejects invalid input")
    {
    }

    void DoRun() override
    {
        std::stringstream legacyPayload;
        legacyPayload << "NS3_UB_STRUCTURED 4\n"
                      << "NODES 1\n"
                      << "0 DEVICE 1 1ns 0ns 0\n"
                      << "LINKS 0\n"
                      << "ROUTING_FINGERPRINT " << std::string(64, '0') << "\n"
                      << "TABLE 0\n"
                      << "PORT_GROUPS 0\n"
                      << "RULES 0\n"
                      << "RULE_RANGES 0\n"
                      << "TOPOLOGY_RULES 0\n"
                      << "END\n";
        const auto legacyConfig = utils::UbUtils::ReadStructuredTopologyConfig(legacyPayload);
        NS_TEST_ASSERT_MSG_EQ(legacyConfig.topologyRules.empty(),
                              true,
                              "version four table-only artifacts remain loadable");

        int status = RunStructuredTestInChild([]() {
            std::stringstream payload("NOT_STRUCTURED 1\n");
            (void)utils::UbUtils::ReadStructuredTopologyConfig(payload);
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "invalid header should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "invalid header should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream payload;
            payload << "NS3_UB_STRUCTURED 1\n"
                    << "NODES 2\n"
                    << "0 DEVICE 1 1ns 0ns 0\n"
                    << "1 DEVICE 1 1ns 0ns 0\n"
                    << "LINKS 1\n"
                    << "0 1 1 0 400Gbps 10ns\n"
                    << "TABLE 0\n"
                    << "PORT_GROUPS 0\n"
                    << "RULES 0\n"
                    << "END\n";
            const auto config = utils::UbUtils::ReadStructuredTopologyConfig(payload);
            utils::UbUtils::Get()->InstallStructuredTopology(config, Time(0), 1);
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "invalid physical port should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "invalid port should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream payload;
            payload << "NS3_UB_STRUCTURED 1\n"
                    << "NODES 2\n"
                    << "0 DEVICE 1 1ns 0ns 0\n"
                    << "0 DEVICE 1 1ns 0ns 0\n";
            (void)utils::UbUtils::ReadStructuredTopologyConfig(payload);
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "duplicate node IDs should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "duplicate IDs should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream input(BuildCompressedRoutingFixture(true));
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "bad binary checksum should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "bad binary checksum should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream input(BuildCompressedRoutingFixture(false, UINT32_MAX, 2));
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "oversized candidate count should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "oversized count should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream input(BuildCompressedRoutingFixture(false, 2, 3, 0, UINT16_MAX));
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "out-of-range candidate port should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "invalid port should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream input(BuildCompressedRoutingFixture(false, 2, 2, 1ULL << 32));
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "truncated declared payload should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "truncated payload should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream input(BuildCompressedRoutingFixture(false, 2, 2, 0, 5, 6));
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "disconnected candidate port should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "disconnected port should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream input(BuildCompressedRoutingFixture(false, 2, 2, 0, 2));
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "duplicate candidate port should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "duplicate port should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream input(BuildCompressedRoutingFixture(false, 2, 3, 0, 2));
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "unsorted candidate ports should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "unsorted ports should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream input(BuildCompressedRoutingFixture(false, 2, 2, 0, 3, 3));
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "overlapping candidate groups should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "overlapping groups should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            UbNextHopIndexBuilder builder(2, 1);
            builder.AddRoute({0, 1, 0, {0}, {1}});
            builder.AddPrimaryRoute(0, 1, {0}, {0, 1});
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status),
                              1,
                              "overlapping node-primary candidate groups should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status),
                              SIGABRT,
                              "overlapping node-primary groups should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::string artifact = BuildCompressedRoutingFixture();
            constexpr std::size_t headerSize = 88;
            constexpr std::size_t destinationMapping = headerSize + 44 * sizeof(uint32_t);
            ReplaceUint32(artifact, destinationMapping + 41 * sizeof(uint32_t), 0);
            RewriteFixtureCrc32(artifact);
            std::stringstream input(artifact);
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "duplicate destination mapping should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status),
                              SIGABRT,
                              "duplicate destination should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::string artifact = BuildCompressedRoutingFixture();
            constexpr std::size_t headerSize = 88;
            constexpr std::size_t destinationMapping = headerSize + 44 * sizeof(uint32_t);
            ReplaceUint32(artifact, destinationMapping + 42 * sizeof(uint32_t), UINT32_MAX);
            RewriteFixtureCrc32(artifact);
            std::stringstream input(artifact);
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "missing destination mapping should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "missing destination should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::string artifact = BuildCompressedRoutingFixture();
            constexpr std::size_t headerSize = 88;
            constexpr std::size_t endpointMapping = headerSize + 88 * sizeof(uint32_t);
            ReplaceUint32(artifact, endpointMapping + (42 * 256 + 3) * sizeof(uint32_t), 0);
            RewriteFixtureCrc32(artifact);
            std::stringstream input(artifact);
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "duplicate endpoint mapping should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "duplicate endpoint should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::string artifact = BuildCompressedRoutingFixture();
            constexpr std::size_t headerSize = 88;
            constexpr std::size_t endpointMapping = headerSize + 88 * sizeof(uint32_t);
            ReplaceUint32(artifact,
                          endpointMapping + (42 * 256 + 2) * sizeof(uint32_t),
                          UINT32_MAX);
            RewriteFixtureCrc32(artifact);
            std::stringstream input(artifact);
            (void)UbNextHopIndex::Read(input, BuildFixtureConnectedPorts(), std::string(64, '0'));
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "missing endpoint mapping should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "missing endpoint should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream payload;
            payload << "NS3_UB_STRUCTURED 4\n"
                    << "NODES 1\n"
                    << "0 DEVICE 1 1ns 0ns 0\n"
                    << "LINKS 0\n"
                    << "ROUTING_FINGERPRINT not-a-sha256\n";
            (void)utils::UbUtils::ReadStructuredTopologyConfig(payload);
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "invalid routing fingerprint should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "invalid fingerprint should use SIGABRT");

        auto runInstall = [](const std::string& payload) {
            return RunStructuredTestInChild([&payload]() {
                std::stringstream input(payload);
                const auto config = utils::UbUtils::ReadStructuredTopologyConfig(input);
                utils::UbUtils::Get()->InstallStructuredTopology(config, Time(0), 1);
            });
        };

        status = runInstall(
            BuildStructuredTopologyPayload(4,
                                           OWNERSHIP_NODE_LINES,
                                           7,
                                           OWNERSHIP_LINK_LINES,
                                           "TOPOLOGY_RULES 1\n"
                                           "dimension 2 2 2 2 fullMesh fullMesh 4 1 99\n" +
                                               OWNERSHIP_RULE_NODES));
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "unknown ownership link ID should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status),
                              SIGABRT,
                              "unknown ownership link ID should use SIGABRT");

        status = runInstall(BuildStructuredTopologyPayload(
            4,
            OWNERSHIP_NODE_LINES,
            7,
            OWNERSHIP_LINK_LINES,
            "TOPOLOGY_RULES 2\n"
            "dimension 2 2 2 2 fullMesh fullMesh 4 1 0\n" +
                OWNERSHIP_RULE_NODES + "dimension 2 2 2 2 fullMesh fullMesh 4 1 0\n" +
                OWNERSHIP_RULE_NODES));
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "duplicate link ownership should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status),
                              SIGABRT,
                              "duplicate link ownership should use SIGABRT");

        status = runInstall(BuildStructuredTopologyPayload(4,
                                                           OWNERSHIP_NODE_LINES,
                                                           7,
                                                           OWNERSHIP_LINK_LINES,
                                                           "TOPOLOGY_RULES 1\n"
                                                           "dimension 1 3 1 fullMesh 3 1 4\n"
                                                           "0 HOST 1 0\n"
                                                           "1 HOST 1 1\n"
                                                           "2 HOST 1 2\n"));
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status),
                              1,
                              "ownership endpoint outside the rule should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status),
                              SIGABRT,
                              "ownership endpoint outside the rule should use SIGABRT");

        status = runInstall(
            BuildStructuredTopologyPayload(4,
                                           OWNERSHIP_NODE_LINES,
                                           7,
                                           OWNERSHIP_LINK_LINES,
                                           "TOPOLOGY_RULES 1\n"
                                           "dimension 2 2 2 2 fullMesh fullMesh 4 1 5\n" +
                                               OWNERSHIP_RULE_NODES));
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "non-logical ownership edge should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status),
                              SIGABRT,
                              "non-logical ownership edge should use SIGABRT");

        status =
            runInstall(BuildStructuredTopologyPayload(4,
                                                      OWNERSHIP_NODE_LINES,
                                                      7,
                                                      OWNERSHIP_LINK_LINES,
                                                      "TOPOLOGY_RULES 1\n"
                                                      "dimension 2 2 2 2 fullMesh fullMesh 4 0\n" +
                                                          OWNERSHIP_RULE_NODES));
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status), 1, "empty ownership should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status), SIGABRT, "empty ownership should use SIGABRT");

        status = RunStructuredTestInChild([]() {
            std::stringstream payload;
            payload << "NS3_UB_STRUCTURED 4\n"
                    << "NODES 1\n"
                    << "0 DEVICE 1 1ns 0ns 0\n"
                    << "LINKS 0\n"
                    << "ROUTING_FINGERPRINT " << std::string(64, '0') << "\n"
                    << "TABLE 0\n"
                    << "PORT_GROUPS 0\n"
                    << "RULES 0\n"
                    << "RULE_RANGES 0\n"
                    << "TOPOLOGY_RULES 1\n"
                    << "dimension 1 2 1 fullMesh 1\n"
                    << "0 HOST 1 0\n"
                    << "END\n";
            (void)utils::UbUtils::ReadStructuredTopologyConfig(payload);
        });
        NS_TEST_ASSERT_MSG_EQ(WIFSIGNALED(status),
                              1,
                              "version four topology rules without ownership should abort");
        NS_TEST_ASSERT_MSG_EQ(WTERMSIG(status),
                              SIGABRT,
                              "version four topology rules should use SIGABRT");
    }
};
#endif

class UbStructuredRoutingTestSuite : public TestSuite
{
  public:
    UbStructuredRoutingTestSuite()
        : TestSuite("unified-bus-structured-routing", Type::UNIT)
    {
        AddTestCase(new UbRuleRoutingTableTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbComposableTopologyRoutingTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbNextHopIndexTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbCsvRoutingMetricAggregationTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbCompressedNextHopArtifactTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbStructuredTopologyInstallTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbStructuredTopologyOwnershipInstallTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbResidualShortestPathInstallTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbRuleRoutingCompressedDistanceTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbRuleRoutingMixedCompressedTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbRuleRoutingRowCacheFailureTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbRuleRoutingRowCacheHandleTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbRuleRoutingRowCacheBudgetTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbRuleRoutingExactPrimaryFallbackTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbRuleRoutingHighDegreeTopologyTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbRuleRoutingPrimaryFastPathTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbRuleRoutingStaticPrimaryAggregationTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbRuleRoutingBoundedCacheTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbRuleRoutingSingleFlightTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbSharedRuleTableConcurrentLookupTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbTopologyLookupFallbackTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbGeneratedCompressedTransitionsTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbStaticRuleQueryFixtureTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbGeneratedPartialCoverageFallbackTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbGeneratedLayeredCompositionTest(), TestCase::Duration::QUICK);
        AddTestCase(new UbLegacyTopologyRuleOwnershipTest(), TestCase::Duration::QUICK);
#ifndef _WIN32
        AddTestCase(new UbStructuredTopologyRejectsInvalidInputTest(), TestCase::Duration::QUICK);
#endif
    }
};

static UbStructuredRoutingTestSuite g_ubStructuredRoutingTestSuite;

} // namespace
