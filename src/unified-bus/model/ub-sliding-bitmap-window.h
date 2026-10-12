// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_SLIDING_BITMAP_WINDOW_H
#define UB_SLIDING_BITMAP_WINDOW_H

#include <algorithm>
#include <cstdint>
#include <vector>

namespace ns3 {

class UbSlidingBitmapWindow
{
  public:
    explicit UbSlidingBitmapWindow(uint32_t windowSize = 0)
    {
        Resize(windowSize);
    }

    void Resize(uint32_t windowSize)
    {
        m_windowSize = windowSize;
        m_words.assign((static_cast<uint64_t>(windowSize) + kWordBits - 1) / kWordBits,
                       uint64_t{0});
    }

    void Reset(uint64_t baseSequence = 0)
    {
        m_baseSequence = baseSequence;
        std::fill(m_words.begin(), m_words.end(), uint64_t{0});
    }

    [[nodiscard]] uint32_t GetWindowSize() const
    {
        return m_windowSize;
    }

    [[nodiscard]] uint64_t GetBase() const
    {
        return m_baseSequence;
    }

    [[nodiscard]] bool Mark(uint64_t sequence)
    {
        if (!IsInWindow(sequence) || m_windowSize == 0) {
            return false;
        }
        const uint32_t slot = GetSlotIndex(sequence);
        m_words[slot / kWordBits] |= uint64_t{1} << (slot % kWordBits);
        return true;
    }

    [[nodiscard]] bool Contains(uint64_t sequence) const
    {
        if (!IsInWindow(sequence) || m_windowSize == 0) {
            return false;
        }
        const uint32_t slot = GetSlotIndex(sequence);
        return (m_words[slot / kWordBits] & (uint64_t{1} << (slot % kWordBits))) != 0;
    }

    uint32_t AdvanceContiguous()
    {
        if (m_windowSize == 0) {
            return 0;
        }

        uint32_t advanced = 0;
        while (Contains(m_baseSequence)) {
            const uint32_t slot = GetSlotIndex(m_baseSequence);
            m_words[slot / kWordBits] &= ~(uint64_t{1} << (slot % kWordBits));
            ++m_baseSequence;
            ++advanced;
        }
        return advanced;
    }

    [[nodiscard]] std::vector<uint64_t> GetMarkedSequences() const
    {
        std::vector<uint64_t> sequences;
        for (uint64_t slot = 0; slot < m_windowSize; ++slot)
        {
            if ((m_words[slot / kWordBits] & (uint64_t{1} << (slot % kWordBits))) != 0)
            {
                const uint64_t offset =
                    (slot + m_windowSize - m_baseSequence % m_windowSize) % m_windowSize;
                sequences.push_back(m_baseSequence + offset);
            }
        }
        std::sort(sequences.begin(), sequences.end());
        return sequences;
    }

  private:
    static constexpr uint32_t kWordBits = 64;

    // Sequences in a window have distinct circular slots. Advancing clears each
    // consumed slot before it can represent a later sequence, so one bit suffices.
    [[nodiscard]] bool IsInWindow(uint64_t sequence) const
    {
        return sequence >= m_baseSequence && sequence < m_baseSequence + m_windowSize;
    }

    [[nodiscard]] uint32_t GetSlotIndex(uint64_t sequence) const
    {
        return static_cast<uint32_t>(sequence % m_windowSize);
    }

    uint64_t m_baseSequence{0};
    uint32_t m_windowSize{0};
    std::vector<uint64_t> m_words;
};

} // namespace ns3

#endif /* UB_SLIDING_BITMAP_WINDOW_H */
