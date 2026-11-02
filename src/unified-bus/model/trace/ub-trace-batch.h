// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_TRACE_BATCH_H
#define UB_TRACE_BATCH_H

#include "ub-trace-writer.h"

#include <memory>

namespace utils
{
// Collection-side encoder only. No file decoding or offline processing API.
class UbTraceBatchEncoder : public UbTraceDeferredBuffer
{
  public:
    explicit UbTraceBatchEncoder(UbTraceKind kind);
    ~UbTraceBatchEncoder() override;
    std::string Append(const void* record) override;
    std::string Flush() override;
    std::size_t RetainedBytes() const override;
    std::size_t FlushBound() const override;
    std::size_t AppendBound(const void* record) const override;
    std::size_t OperationPeakBytes() const override;
    uint64_t PayloadBytes() const;
    static bool Supports(UbTraceKind kind);

  private:
    struct Impl;
    std::unique_ptr<Impl> m_impl;
    UbTraceKind m_kind;
    uint64_t m_payload{0};
    std::size_t m_peak{0};
    std::string Frame(std::string body, unsigned representation, uint32_t count);
    std::string Raw(std::string originalFrame);
};
} // namespace utils
#endif
