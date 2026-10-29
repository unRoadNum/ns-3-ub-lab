// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_PFC_HEADER_H
#define ROCE_PFC_HEADER_H

#include "ns3/header.h"

#include <array>

namespace ns3
{
/** IEEE 802.3-2012 Annex 31D MAC Control opcode and PFC parameters. */
class RocePfcHeader : public Header
{
  public:
    static constexpr uint16_t ETHER_TYPE = 0x8808;
    static constexpr uint16_t OPCODE = 0x0101;
    static TypeId GetTypeId();
    TypeId GetInstanceTypeId() const override;

    uint32_t GetSerializedSize() const override
    {
        return 20;
    }

    void Serialize(Buffer::Iterator start) const override;
    uint32_t Deserialize(Buffer::Iterator start) override;
    void Print(std::ostream& os) const override;

    uint8_t enable{0};
    std::array<uint16_t, 8> quanta{};

    bool IsPfc() const
    {
        return m_opcode == OPCODE;
    }

  private:
    uint16_t m_opcode{OPCODE};
};
} // namespace ns3
#endif // ROCE_PFC_HEADER_H
