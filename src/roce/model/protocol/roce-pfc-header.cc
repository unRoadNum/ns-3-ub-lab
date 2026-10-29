// SPDX-License-Identifier: GPL-2.0-only
#include "roce-pfc-header.h"

namespace ns3
{
NS_OBJECT_ENSURE_REGISTERED(RocePfcHeader);

TypeId
RocePfcHeader::GetTypeId()
{
    static TypeId tid = TypeId("ns3::RocePfcHeader")
                            .SetParent<Header>()
                            .SetGroupName("Roce")
                            .AddConstructor<RocePfcHeader>();
    return tid;
}

TypeId
RocePfcHeader::GetInstanceTypeId() const
{
    return GetTypeId();
}

void
RocePfcHeader::Serialize(Buffer::Iterator i) const
{
    i.WriteHtonU16(m_opcode);
    i.WriteHtonU16(enable); // Reserved high octet is transmitted zero.
    for (auto value : quanta)
    {
        i.WriteHtonU16(value);
    }
}

uint32_t
RocePfcHeader::Deserialize(Buffer::Iterator i)
{
    m_opcode = i.ReadNtohU16();
    enable = i.ReadNtohU16() & 0xff; // Reserved bits are ignored on reception.
    for (auto& value : quanta)
    {
        value = i.ReadNtohU16();
    }
    return GetSerializedSize();
}

void
RocePfcHeader::Print(std::ostream& os) const
{
    os << "enable=" << +enable;
    for (auto value : quanta)
    {
        os << " quanta=" << value;
    }
}
} // namespace ns3
