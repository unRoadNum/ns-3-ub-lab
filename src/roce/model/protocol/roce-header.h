// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_HEADERS_H
#define ROCE_HEADERS_H

#include "ns3/header.h"

#include <cstdint>

namespace ns3
{

/** Base transport header for the RoCE RC operations and responses. */
class RoceBthHeader : public Header
{
  public:
    static constexpr uint8_t RC_SEND_FIRST = 0x00;
    static constexpr uint8_t RC_SEND_MIDDLE = 0x01;
    static constexpr uint8_t RC_SEND_LAST = 0x02;
    static constexpr uint8_t RC_SEND_ONLY = 0x04;
    static constexpr uint8_t RC_RDMA_WRITE_FIRST = 0x06;
    static constexpr uint8_t RC_RDMA_WRITE_MIDDLE = 0x07;
    static constexpr uint8_t RC_RDMA_WRITE_LAST = 0x08;
    static constexpr uint8_t RC_RDMA_WRITE_ONLY = 0x0a;
    static constexpr uint8_t RC_RDMA_READ_REQUEST = 0x0c;
    static constexpr uint8_t RC_RDMA_READ_RESPONSE_FIRST = 0x0d;
    static constexpr uint8_t RC_RDMA_READ_RESPONSE_MIDDLE = 0x0e;
    static constexpr uint8_t RC_RDMA_READ_RESPONSE_LAST = 0x0f;
    static constexpr uint8_t RC_RDMA_READ_RESPONSE_ONLY = 0x10;
    static constexpr uint8_t RC_ACK = 0x11;
    static constexpr uint8_t RC_ATOMIC_ACK = 0x12;
    static constexpr uint8_t RC_COMPARE_SWAP = 0x13;
    static constexpr uint8_t RC_FETCH_ADD = 0x14;
    static constexpr uint8_t CNP = 0x81;

    void SetPkey(uint16_t pkey)
    {
        m_pkey = pkey;
    }

    uint16_t GetPkey() const
    {
        return m_pkey;
    }

    void SetOpcode(uint8_t opcode)
    {
        m_opcode = opcode;
    }

    uint8_t GetOpcode() const
    {
        return m_opcode;
    }

    void SetDestinationQp(uint32_t qpn)
    {
        m_destinationQp = qpn & 0x00ffffff;
    }

    uint32_t GetDestinationQp() const
    {
        return m_destinationQp;
    }

    void SetPsn(uint32_t psn)
    {
        m_psn = psn & 0x00ffffff;
    }

    uint32_t GetPsn() const
    {
        return m_psn;
    }

    void SetPadCount(uint8_t count)
    {
        m_padCount = count & 3;
    }

    uint8_t GetPadCount() const
    {
        return m_padCount;
    }

    void SetAckRequest(bool value)
    {
        m_ackRequest = value;
    }

    bool GetAckRequest() const
    {
        return m_ackRequest;
    }

    /**
     * Get the BTH transport version decoded from the received header.
     * @return The four-bit transport version; RC supports version zero.
     */
    uint8_t GetTransportVersion() const
    {
        return m_transportVersion;
    }

    uint32_t GetSerializedSize() const override
    {
        return 12;
    }

    void Serialize(Buffer::Iterator start) const override;
    uint32_t Deserialize(Buffer::Iterator start) override;
    void Print(std::ostream& os) const override;
    static TypeId GetTypeId();
    TypeId GetInstanceTypeId() const override;

  private:
    uint16_t m_pkey{0xffff};
    uint8_t m_opcode{0};
    uint8_t m_padCount{0};
    uint8_t m_transportVersion{0};
    bool m_ackRequest{false};
    uint32_t m_destinationQp{0};
    uint32_t m_psn{0};
};

/** Remote Extended Transport Header carrying remote address, rkey placeholder and length. */
class RoceRethHeader : public Header
{
  public:
    void SetVirtualAddress(uint64_t address)
    {
        m_virtualAddress = address;
    }

    uint64_t GetVirtualAddress() const
    {
        return m_virtualAddress;
    }

    void SetRkey(uint32_t rkey)
    {
        m_rkey = rkey;
    }

    uint32_t GetRkey() const
    {
        return m_rkey;
    }

    void SetDmaLength(uint32_t length)
    {
        m_dmaLength = length;
    }

    uint32_t GetDmaLength() const
    {
        return m_dmaLength;
    }

    uint32_t GetSerializedSize() const override
    {
        return 16;
    }

    void Serialize(Buffer::Iterator start) const override;
    uint32_t Deserialize(Buffer::Iterator start) override;
    void Print(std::ostream& os) const override;
    static TypeId GetTypeId();
    TypeId GetInstanceTypeId() const override;

  private:
    uint64_t m_virtualAddress{0};
    uint32_t m_rkey{0};
    uint32_t m_dmaLength{0};
};

/** AtomicETH: 64-bit VA, R_Key, Swap/Add and Compare, in network byte order. */
class RoceAtomicEthHeader : public Header
{
  public:
    void SetVirtualAddress(uint64_t value)
    {
        m_address = value;
    }

    uint64_t GetVirtualAddress() const
    {
        return m_address;
    }

    void SetRkey(uint32_t value)
    {
        m_rkey = value;
    }

    uint32_t GetRkey() const
    {
        return m_rkey;
    }

    void SetSwapAdd(uint64_t value)
    {
        m_swapAdd = value;
    }

    uint64_t GetSwapAdd() const
    {
        return m_swapAdd;
    }

    void SetCompare(uint64_t value)
    {
        m_compare = value;
    }

    uint64_t GetCompare() const
    {
        return m_compare;
    }

    uint32_t GetSerializedSize() const override
    {
        return 28;
    }

    void Serialize(Buffer::Iterator start) const override;
    uint32_t Deserialize(Buffer::Iterator start) override;
    void Print(std::ostream& os) const override;
    static TypeId GetTypeId();
    TypeId GetInstanceTypeId() const override;

  private:
    uint64_t m_address{0};
    uint32_t m_rkey{0};
    uint64_t m_swapAdd{0};
    uint64_t m_compare{0};
};

/** AtomicAckETH carries the original remote 64-bit value, in network byte order. */
class RoceAtomicAckEthHeader : public Header
{
  public:
    void SetOriginalValue(uint64_t value)
    {
        m_originalValue = value;
    }

    uint64_t GetOriginalValue() const
    {
        return m_originalValue;
    }

    uint32_t GetSerializedSize() const override
    {
        return 8;
    }

    void Serialize(Buffer::Iterator start) const override;
    uint32_t Deserialize(Buffer::Iterator start) override;
    void Print(std::ostream& os) const override;
    static TypeId GetTypeId();
    TypeId GetInstanceTypeId() const override;

  private:
    uint64_t m_originalValue{0};
};

/** AETH-shaped ACK extension. Ticket 02 emits the RC ACK syndrome and MSN fields. */
class RoceAethHeader : public Header
{
  public:
    void SetSyndrome(uint8_t syndrome)
    {
        m_syndrome = syndrome;
    }

    uint8_t GetSyndrome() const
    {
        return m_syndrome;
    }

    void SetMsn(uint32_t msn)
    {
        m_msn = msn & 0xffffff;
    }

    uint32_t GetMsn() const
    {
        return m_msn;
    }

    uint32_t GetSerializedSize() const override
    {
        return 4;
    }

    void Serialize(Buffer::Iterator start) const override;
    uint32_t Deserialize(Buffer::Iterator start) override;
    void Print(std::ostream& os) const override;
    static TypeId GetTypeId();
    TypeId GetInstanceTypeId() const override;

  private:
    uint8_t m_syndrome{0x1f}; // ACK, credit field invalid
    uint32_t m_msn{0};
};

} // namespace ns3

#endif // ROCE_HEADERS_H
