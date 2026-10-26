// SPDX-License-Identifier: GPL-2.0-only
#include "roce-header.h"

#include "ns3/log.h"

namespace ns3
{
NS_LOG_COMPONENT_DEFINE("RoceHeaders");
NS_OBJECT_ENSURE_REGISTERED(RoceBthHeader);
NS_OBJECT_ENSURE_REGISTERED(RoceRethHeader);
NS_OBJECT_ENSURE_REGISTERED(RoceAethHeader);

TypeId
RoceBthHeader::GetTypeId()
{
    static TypeId tid = TypeId("ns3::RoceBthHeader")
                            .SetParent<Header>()
                            .SetGroupName("Roce")
                            .AddConstructor<RoceBthHeader>();
    return tid;
}

TypeId
RoceBthHeader::GetInstanceTypeId() const
{
    return GetTypeId();
}

void
RoceBthHeader::Serialize(Buffer::Iterator i) const
{
    i.WriteU8(m_opcode);
    i.WriteU8(m_padCount << 4); // SE=0, migration=0, transport version=0
    i.WriteHtonU16(0xffff);
    i.WriteHtonU32(m_destinationQp & 0x00ffffff); // FECN/BECN/reserved + 24-bit destination QPN
    i.WriteHtonU32((m_ackRequest ? 0x80000000u : 0) | m_psn); // ACK request/reserved + 24-bit PSN
}

uint32_t
RoceBthHeader::Deserialize(Buffer::Iterator i)
{
    m_opcode = i.ReadU8();
    m_padCount = (i.ReadU8() >> 4) & 3;
    i.ReadU16();
    m_destinationQp = i.ReadNtohU32() & 0x00ffffff;
    uint32_t psn = i.ReadNtohU32();
    m_ackRequest = (psn & 0x80000000u) != 0;
    m_psn = psn & 0x00ffffff;
    return GetSerializedSize();
}

void
RoceBthHeader::Print(std::ostream& os) const
{
    os << "opcode=" << +m_opcode << " destQp=" << m_destinationQp << " psn=" << m_psn;
}

TypeId
RoceRethHeader::GetTypeId()
{
    static TypeId tid = TypeId("ns3::RoceRethHeader")
                            .SetParent<Header>()
                            .SetGroupName("Roce")
                            .AddConstructor<RoceRethHeader>();
    return tid;
}

TypeId
RoceRethHeader::GetInstanceTypeId() const
{
    return GetTypeId();
}

void
RoceRethHeader::Serialize(Buffer::Iterator i) const
{
    i.WriteHtonU64(m_virtualAddress);
    i.WriteHtonU32(m_rkey);
    i.WriteHtonU32(m_dmaLength);
}

uint32_t
RoceRethHeader::Deserialize(Buffer::Iterator i)
{
    m_virtualAddress = i.ReadNtohU64();
    m_rkey = i.ReadNtohU32();
    m_dmaLength = i.ReadNtohU32();
    return GetSerializedSize();
}

void
RoceRethHeader::Print(std::ostream& os) const
{
    os << "va=" << m_virtualAddress << " rkey=" << m_rkey << " dmaLen=" << m_dmaLength;
}

TypeId
RoceAethHeader::GetTypeId()
{
    static TypeId tid = TypeId("ns3::RoceAethHeader")
                            .SetParent<Header>()
                            .SetGroupName("Roce")
                            .AddConstructor<RoceAethHeader>();
    return tid;
}

TypeId
RoceAethHeader::GetInstanceTypeId() const
{
    return GetTypeId();
}

void
RoceAethHeader::Serialize(Buffer::Iterator i) const
{
    i.WriteHtonU32((uint32_t(m_syndrome) << 24) | m_msn);
}

uint32_t
RoceAethHeader::Deserialize(Buffer::Iterator i)
{
    uint32_t value = i.ReadNtohU32();
    m_syndrome = value >> 24;
    m_msn = value & 0xffffff;
    return GetSerializedSize();
}

void
RoceAethHeader::Print(std::ostream& os) const
{
    os << "ack";
}
} // namespace ns3
