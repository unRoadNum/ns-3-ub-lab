// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_WIRE_EVIDENCE_H
#define UB_WIRE_EVIDENCE_H

#include "ns3/simulator.h"
#include "ns3/ub-port.h"

#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <vector>

namespace
{
// Optional characterization at the existing port transmit boundary. This sink copies bytes only
// into the evidence file; it neither decodes nor changes the packet or protocol state.
inline void
RecordUbWireEvidence(uint32_t node, uint32_t port, ns3::Ptr<ns3::Packet> packet, ns3::Time)
{
    const char* path = std::getenv("UB_WIRE_EVIDENCE");
    if (path == nullptr)
    {
        return;
    }
    std::ofstream output(path, std::ios::app);
    std::vector<uint8_t> bytes(packet->GetSize());
    packet->CopyData(bytes.data(), bytes.size());
    output << ns3::Simulator::Now().GetPicoSeconds() << ',' << node << ',' << port << ','
           << bytes.size() << ',';
    for (uint8_t byte : bytes)
    {
        output << std::hex << std::setw(2) << std::setfill('0') << unsigned(byte);
    }
    output << '\n';
}

inline void
ConnectUbWireEvidence(ns3::Ptr<ns3::UbPort> port)
{
    if (std::getenv("UB_WIRE_EVIDENCE") != nullptr)
    {
        port->TraceConnectWithoutContext(
            "TraComEventNotify",
            ns3::MakeBoundCallback(&RecordUbWireEvidence, port->GetNode()->GetId(),
                                  port->GetIfIndex()));
    }
}
} // namespace

#endif
