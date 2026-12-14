// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_RULE_ROUTING_ROW_CACHE_H
#define UB_RULE_ROUTING_ROW_CACHE_H

#include "ub-rule-routing.h"

#include <algorithm>
#include <atomic>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <functional>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <unordered_map>
#include <utility>
#include <vector>

namespace ns3
{

// Private implementation detail for UbRuleRoutingTable.  The optional hooks
// exist only so the unit test can force waiter and allocation-failure paths;
// production constructs it with default empty hooks.
//
// Admission-only policy: a row is accepted until the configured entry/byte
// limit is reached and then stays resident until the cache is destroyed.  New
// keys beyond the budget are served privately for the requesting query; this
// cache never evicts an accepted row.
template <typename T>
class UbRuleRoutingRowCache
{
  public:
    using Row = std::vector<T>;
    using RowPtr = std::shared_ptr<const Row>;

    // A hot row is borrowed from the table-owned resident map and carries no
    // strong reference.  A row that was not admitted (or was computed while
    // the admission budget was full) carries a private strong owner until the
    // handle goes out of scope.
    class RowHandle
    {
      public:
        RowHandle() = default;

        const Row* Get() const
        {
            return m_borrowed != nullptr ? m_borrowed : m_owned.get();
        }

        explicit operator bool() const
        {
            return Get() != nullptr;
        }

      private:
        friend class UbRuleRoutingRowCache;

        RowHandle(const Row* borrowed, RowPtr owned)
            : m_borrowed(borrowed),
              m_owned(std::move(owned))
        {
        }

        const Row* m_borrowed{nullptr};
        RowPtr m_owned;
    };

    explicit UbRuleRoutingRowCache(std::size_t keyCount,
                                   std::size_t entryLimit,
                                   std::size_t byteLimit,
                                   std::size_t inFlightLimit,
                                   std::function<void()> waiterHook = {},
                                   std::function<void()> entryInsertionHook = {})
        : m_entryLimit(entryLimit),
          m_byteLimit(byteLimit),
          m_inFlightLimit(inFlightLimit),
          m_waiterHook(std::move(waiterHook)),
          m_entryInsertionHook(std::move(entryInsertionHook))
    {
        m_hotSlotCount = keyCount;
        if (keyCount != 0)
        {
            m_hotSlots = std::make_unique<std::atomic<const Row*>[]>(keyCount);
            for (std::size_t index = 0; index < keyCount; ++index)
            {
                m_hotSlots[index].store(nullptr, std::memory_order_relaxed);
            }
        }
    }

    // Production query path: a hot row is one acquire load and no refcount.
    template <typename Compute>
    RowHandle Acquire(uint32_t key, Compute&& compute)
    {
        if (m_hotSlotCount != 0 && key >= m_hotSlotCount)
        {
            return RowHandle{};
        }
        if (m_hotSlotCount != 0)
        {
            const Row* hot = m_hotSlots[key].load(std::memory_order_acquire);
            if (hot != nullptr)
            {
                return RowHandle(hot, nullptr);
            }
        }

        ColdResult cold = AcquireCold(key, std::forward<Compute>(compute));
        if (cold.row == nullptr)
        {
            return RowHandle{};
        }
        if (cold.admitted)
        {
            return RowHandle(cold.row, nullptr);
        }
        return RowHandle(nullptr, std::move(cold.owner));
    }

    // Compatibility helper for cold-path tests and callers that need a strong
    // owner directly.  Production hot lookups use Acquire().
    template <typename Compute>
    RowPtr GetOrCompute(uint32_t key, Compute&& compute)
    {
        ColdResult cold = AcquireCold(key, std::forward<Compute>(compute));
        return cold.owner;
    }

    std::size_t ResidentEntriesForTest() const
    {
        std::lock_guard<std::mutex> lock(m_mutex);
        return m_entries.size();
    }

    UbRuleRoutingCacheSnapshot Snapshot() const
    {
        std::lock_guard<std::mutex> lock(m_mutex);
        UbRuleRoutingCacheSnapshot snapshot;
        snapshot.entries = m_entries.size();
        snapshot.bytes = m_bytes;
        snapshot.hits = m_hits.load(std::memory_order_relaxed);
        snapshot.misses = m_misses;
        snapshot.evictions = 0;
        snapshot.inFlight = m_inFlight.size();
        snapshot.maxInFlight = m_maxInFlight;
        snapshot.privateComputations = m_privateComputations;
        snapshot.hotSlots = m_hotSlotCount;
        snapshot.hotSlotBytes = m_hotSlotCount * sizeof(std::atomic<const Row*>);
        return snapshot;
    }

  private:
    struct ColdResult
    {
        const Row* row{nullptr};
        RowPtr owner;
        bool admitted{false};
    };

    struct Call
    {
        bool done{false};
        bool cached{false};
        RowPtr row;
        std::exception_ptr error;
        std::condition_variable cv;
    };

    bool CanAdmit(std::size_t bytes) const
    {
        if (bytes == 0 || m_entryLimit == 0 || m_byteLimit == 0 || bytes > m_byteLimit)
        {
            return false;
        }
        return m_entries.size() < m_entryLimit && m_bytes + bytes <= m_byteLimit;
    }

    void PublishHot(uint32_t key, const Row* row)
    {
        if (m_hotSlotCount != 0 && key < m_hotSlotCount)
        {
            m_hotSlots[key].store(row, std::memory_order_release);
        }
    }

    bool TryAdmitLocked(uint32_t key, const RowPtr& row)
    {
        const std::size_t bytes = row->size() * sizeof(T);
        if (!CanAdmit(bytes))
        {
            return false;
        }
        try
        {
            if (m_entryInsertionHook)
            {
                m_entryInsertionHook();
            }
            const auto [position, inserted] = m_entries.emplace(key, row);
            (void)position;
            if (!inserted)
            {
                return false;
            }
        }
        catch (...)
        {
            return false;
        }
        m_bytes += bytes;
        PublishHot(key, row.get());
        return true;
    }

    template <typename Compute>
    ColdResult AcquireCold(uint32_t key, Compute&& compute)
    {
        if (m_hotSlotCount != 0 && key >= m_hotSlotCount)
        {
            return {};
        }

        std::shared_ptr<Call> call;
        bool owner = false;
        {
            std::unique_lock<std::mutex> lock(m_mutex);
            auto resident = m_entries.find(key);
            if (resident != m_entries.end())
            {
                ++m_hits;
                return ColdResult{resident->second.get(), resident->second, true};
            }

            ++m_misses;
            auto inFlight = m_inFlight.find(key);
            if (inFlight != m_inFlight.end())
            {
                call = inFlight->second;
            }
            else if (m_inFlight.size() < m_inFlightLimit)
            {
                call = std::make_shared<Call>();
                m_inFlight.emplace(key, call);
                m_maxInFlight = std::max(m_maxInFlight, m_inFlight.size());
                owner = true;
            }
            else
            {
                // The in-flight registry is deliberately bounded.  A burst
                // beyond it computes a private row for its own reader.
                lock.unlock();
                auto row = std::make_shared<Row>(compute());
                lock.lock();
                auto existing = m_entries.find(key);
                if (existing != m_entries.end())
                {
                    ++m_hits;
                    PublishHot(key, existing->second.get());
                    return ColdResult{existing->second.get(), existing->second, true};
                }
                if (TryAdmitLocked(key, row))
                {
                    return ColdResult{row.get(), row, true};
                }
                ++m_privateComputations;
                return ColdResult{row.get(), row, false};
            }
        }

        if (!owner)
        {
            if (m_waiterHook)
            {
                m_waiterHook();
            }
            std::unique_lock<std::mutex> lock(m_mutex);
            call->cv.wait(lock, [&call]() { return call->done; });
            if (call->error != nullptr)
            {
                std::rethrow_exception(call->error);
            }
            return ColdResult{call->row.get(), call->row, call->cached};
        }

        RowPtr row;
        try
        {
            row = std::make_shared<Row>(compute());
        }
        catch (...)
        {
            Finish(key, call, nullptr, std::current_exception());
            throw;
        }
        Finish(key, call, row);
        return ColdResult{call->row.get(), call->row, call->cached};
    }

    void Finish(uint32_t key,
                const std::shared_ptr<Call>& call,
                RowPtr row,
                std::exception_ptr error = {})
    {
        RowPtr published = row;
        {
            std::lock_guard<std::mutex> lock(m_mutex);
            if (published != nullptr)
            {
                auto existing = m_entries.find(key);
                if (existing != m_entries.end())
                {
                    published = existing->second;
                    call->cached = true;
                }
                else
                {
                    // Admission is best effort.  The computed row must still
                    // be published to owner and waiters.
                    call->cached = TryAdmitLocked(key, published);
                }
            }
            if (!call->cached && published != nullptr)
            {
                ++m_privateComputations;
            }
            call->row = published;
            call->error = error;
            call->done = true;
            m_inFlight.erase(key);
        }
        call->cv.notify_all();
    }

    const std::size_t m_entryLimit;
    const std::size_t m_byteLimit;
    const std::size_t m_inFlightLimit;
    const std::function<void()> m_waiterHook;
    const std::function<void()> m_entryInsertionHook;
    mutable std::mutex m_mutex;
    std::unordered_map<uint32_t, RowPtr> m_entries;
    std::unordered_map<uint32_t, std::shared_ptr<Call>> m_inFlight;
    std::size_t m_bytes{0};
    std::atomic<std::size_t> m_hits{0};
    std::size_t m_misses{0};
    std::size_t m_maxInFlight{0};
    std::size_t m_privateComputations{0};
    std::size_t m_hotSlotCount{0};
    std::unique_ptr<std::atomic<const Row*>[]> m_hotSlots;
};

} // namespace ns3

#endif // UB_RULE_ROUTING_ROW_CACHE_H
