// SPDX-License-Identifier: GPL-2.0-only
#include "ub-trace-writer.h"

#include "ns3/global-value.h"
#include "ns3/uinteger.h"

#include <algorithm>
#include <cerrno>
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <string_view>
#include <unordered_map>
#include <vector>
#ifndef _WIN32
#include <sys/resource.h>
#endif

using namespace ns3;

namespace utils
{
namespace
{
std::size_t
BufferedCapacity(const std::string& bytes)
{
    return bytes.empty() ? 0 : bytes.capacity() + 1;
}
} // namespace

UbTraceWriter::TraceFileState&
UbTraceWriter::GetTraceFile(const std::string& fileName, bool binary)
{
    ConfigureTraceWriter();
    std::lock_guard<std::mutex> filesGuard(files_mutex);
    auto [it, inserted] = files.try_emplace(fileName);
    if (inserted)
    {
        it->second.fileName = fileName;
        it->second.binary = binary;
    }
    return it->second;
}

UbTraceWriter::TraceSinkHandle
UbTraceWriter::ResolveTraceSink(const std::string& fileName, bool binary)
{
    while (true)
    {
        const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
        TraceFileState* state = &GetTraceFile(fileName, binary);
        if (epoch == trace_writer_epoch.load(std::memory_order_acquire))
        {
            TraceSinkHandle handle;
            handle.state = state;
            handle.instance = instance_id;
            handle.epoch = epoch;
            return handle;
        }
    }
}

UbTraceWriter::TraceSinkHandle
UbTraceWriter::GetCachedTraceSink(const std::string& fileName)
{
    struct SinkCache
    {
        uint64_t instance{0};
        uint64_t epoch{0};
        std::unordered_map<std::string, TraceSinkHandle> sinks;
    };

    thread_local SinkCache cache;

    const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
    if (cache.instance != instance_id || cache.epoch != epoch)
    {
        cache.instance = instance_id;
        cache.epoch = epoch;
        cache.sinks.clear();
    }
    auto it = cache.sinks.find(fileName);
    if (it == cache.sinks.end())
    {
        it = cache.sinks.emplace(fileName, ResolveTraceSink(fileName)).first;
    }
    return it->second;
}

void
UbTraceWriter::ConfigureTraceWriter()
{
    std::lock_guard<std::mutex> guard(files_mutex);
    if (trace_writer_configured)
    {
        return;
    }

    UintegerValue chunkBytes;
    UintegerValue highWaterBytes;
    UintegerValue lowWaterBytes;
    UintegerValue maxOpenFiles;
    TraceRequire(GlobalValue::GetValueByNameFailSafe("UB_TRACE_CHUNK_BYTES", chunkBytes),
                 UbTraceCode::CONFIG,
                 "configure",
                 "",
                 "Missing UB_TRACE_CHUNK_BYTES");
    TraceRequire(
        GlobalValue::GetValueByNameFailSafe("UB_TRACE_OWNER_HIGH_WATER_BYTES", highWaterBytes),
        UbTraceCode::CONFIG,
        "configure",
        "",
        "Missing UB_TRACE_OWNER_HIGH_WATER_BYTES");
    TraceRequire(
        GlobalValue::GetValueByNameFailSafe("UB_TRACE_OWNER_LOW_WATER_BYTES", lowWaterBytes),
        UbTraceCode::CONFIG,
        "configure",
        "",
        "Missing UB_TRACE_OWNER_LOW_WATER_BYTES");
    TraceRequire(GlobalValue::GetValueByNameFailSafe("UB_TRACE_MAX_OPEN_FILES", maxOpenFiles),
                 UbTraceCode::CONFIG,
                 "configure",
                 "",
                 "Missing UB_TRACE_MAX_OPEN_FILES");

    trace_writer_config.chunkBytes = static_cast<std::size_t>(chunkBytes.Get());
    trace_writer_config.highWaterBytes = static_cast<std::size_t>(highWaterBytes.Get());
    trace_writer_config.lowWaterBytes = static_cast<std::size_t>(lowWaterBytes.Get());
    trace_writer_config.maxOpenFiles = static_cast<std::size_t>(maxOpenFiles.Get());
    ResolveDescriptorLimit();
    trace_writer_configured = true;
}

void
UbTraceWriter::ResolveDescriptorLimit()
{
    TraceRequire(trace_writer_config.lowWaterBytes <= trace_writer_config.highWaterBytes,
                 UbTraceCode::CONFIG,
                 "configure",
                 "",
                 "Trace low-water exceeds high-water");
    TraceRequire(trace_writer_config.chunkBytes > 0 &&
                     trace_writer_config.chunkBytes <= trace_writer_config.highWaterBytes &&
                     trace_writer_config.maxOpenFiles > 0,
                 UbTraceCode::CONFIG,
                 "configure",
                 "",
                 "Invalid trace buffer/descriptor budget");

    std::size_t platformLimit = 256;
#ifndef _WIN32
    constexpr std::size_t kReservedDescriptors = 128;
    struct rlimit limit;
    if (getrlimit(RLIMIT_NOFILE, &limit) == 0)
    {
        if (limit.rlim_cur == RLIM_INFINITY)
        {
            platformLimit = trace_writer_config.maxOpenFiles;
        }
        else if (limit.rlim_cur > kReservedDescriptors)
        {
            platformLimit = static_cast<std::size_t>(limit.rlim_cur) - kReservedDescriptors;
        }
        else
        {
            platformLimit = 1;
        }
    }
#endif
    trace_writer_config.effectiveMaxOpenFiles =
        std::max<std::size_t>(1, std::min(trace_writer_config.maxOpenFiles, platformLimit));
    trace_writer_configured = true;
}

UbTraceWriter::TraceOwnerState&
UbTraceWriter::GetTraceOwner(uint32_t ownerId)
{
    struct OwnerCache
    {
        uint64_t instance{0};
        uint64_t epoch{0};
        uint32_t ownerId{0};
        TraceOwnerState* owner{nullptr};
    };

    thread_local OwnerCache cache;

    const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
    if (cache.instance == instance_id && cache.epoch == epoch && cache.owner != nullptr &&
        cache.ownerId == ownerId)
    {
        return *cache.owner;
    }
    std::lock_guard<std::mutex> guard(files_mutex);
    auto [it, inserted] = trace_owners.try_emplace(ownerId);
    (void)inserted;
    cache = {instance_id, epoch, ownerId, &it->second};
    return *cache.owner;
}

UbTraceWriterStorageSnapshot
UbTraceWriter::GetTraceWriterStorageSnapshot()
{
    UbTraceWriterStorageSnapshot snapshot;
    std::vector<TraceOwnerState*> owners;
    {
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        snapshot.ownerCount = trace_owners.size();
        snapshot.fileCount = files.size();
        snapshot.openFileCount = trace_open_files;
        snapshot.openCount = trace_writer_stats.openCount;
        snapshot.writeCount = trace_writer_stats.writeCount;
        snapshot.flushCount = trace_writer_stats.flushCount;
        snapshot.closeCount = trace_writer_stats.closeCount;
        snapshot.lruCloseCount = trace_writer_stats.lruCloseCount;
        snapshot.pressureFlushCount = trace_writer_stats.pressureFlushCount;
        snapshot.peakOpenFiles = trace_writer_stats.peakOpenFiles;
        snapshot.peakBufferedBytes = trace_writer_stats.peakBufferedBytes;
        owners.reserve(trace_owners.size());
        for (auto& [ownerId, owner] : trace_owners)
        {
            (void)ownerId;
            owners.push_back(&owner);
        }
    }
    for (TraceOwnerState* owner : owners)
    {
        std::lock_guard<std::mutex> ownerGuard(owner->mutex);
        const auto budget = owner->bufferedBytes + owner->temporaryReserve;
        snapshot.currentBufferedBytes += budget;
        snapshot.reservedTemporaryBytes += owner->temporaryReserve;
        snapshot.maxOwnerBufferedBytes = std::max<uint64_t>(snapshot.maxOwnerBufferedBytes, budget);
    }
    return snapshot;
}

void
UbTraceWriter::CloseTraceFile(TraceFileState& fileState, bool lruClose)
{
    if (!fileState.open)
    {
        return;
    }
    TraceRequire(fileState.activeWrites == 0,
                 UbTraceCode::STATE,
                 "close",
                 fileState.fileName,
                 "Cannot close active trace file");
    fileState.stream.close();
    TraceRequire(!fileState.stream.fail(),
                 UbTraceCode::IO,
                 "close",
                 fileState.fileName,
                 "Failed to close trace file");
    fileState.open = false;
    trace_open_sinks.erase(fileState.fileName);
    --trace_open_files;
    ++trace_writer_stats.closeCount;
    if (lruClose)
    {
        ++trace_writer_stats.lruCloseCount;
    }
}

void
UbTraceWriter::CommitTraceChunk(TraceFileState& fileState, std::string& chunk)
{
    if (chunk.empty())
    {
        return;
    }

    std::string header;
    {
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        if (!fileState.open)
        {
            while (trace_open_files >= trace_writer_config.effectiveMaxOpenFiles)
            {
                TraceFileState* candidate = nullptr;
                for (auto& [name, openState] : trace_open_sinks)
                {
                    (void)name;
                    TraceFileState& state = *openState;
                    if (state.open && state.activeWrites == 0 && &state != &fileState &&
                        (candidate == nullptr || state.lastUse < candidate->lastUse))
                    {
                        candidate = &state;
                    }
                }
                TraceRequire(candidate != nullptr,
                             UbTraceCode::IO,
                             "open",
                             fileState.fileName,
                             "Trace descriptor limit reached with no closable sink");
                CloseTraceFile(*candidate, true);
            }

            namespace fs = std::filesystem;
            std::error_code ec;
            const fs::path parent = fs::path(fileState.fileName).parent_path();
            if (!parent.empty())
            {
                fs::create_directories(parent, ec);
                if (ec)
                {
                    TraceRequire(false, UbTraceCode::IO, "mkdir", parent.string(), ec.message());
                }
            }
            fileState.stream.clear();
            // The first commit of a run owns the file: run-scoped CSV artifacts must not append to
            // a previous run's header and rows. Later commits (LRU reopen) append normally.
            const std::ios::openmode mode =
                fileState.headerCommitted || fileState.headerBytes.empty()
                    ? (std::ios::out | std::ios::app)
                    : (std::ios::out | std::ios::trunc);
            fileState.stream.open(fileState.fileName.c_str(),
                                  mode |
                                      (fileState.binary ? std::ios::binary : std::ios::openmode{}));
            TraceRequire(fileState.stream.is_open(),
                         UbTraceCode::IO,
                         "open",
                         fileState.fileName,
                         "Cannot open trace file");
            fileState.open = true;
            trace_open_sinks.emplace(fileState.fileName, &fileState);
            ++trace_open_files;
            ++trace_writer_stats.openCount;
            trace_writer_stats.peakOpenFiles =
                std::max(trace_writer_stats.peakOpenFiles, trace_open_files);
        }
        if (!fileState.headerCommitted && !fileState.headerBytes.empty())
        {
            fileState.headerCommitted = true;
            header = fileState.headerBytes;
        }
        ++fileState.activeWrites;
        fileState.lastUse = ++trace_lru_clock;
    }

    {
        std::lock_guard<std::mutex> fileGuard(fileState.mutex);
        if (!header.empty())
        {
            fileState.stream.write(header.data(), static_cast<std::streamsize>(header.size()));
        }
        fileState.stream.write(chunk.data(), static_cast<std::streamsize>(chunk.size()));
        TraceRequire(!fileState.stream.fail(),
                     UbTraceCode::IO,
                     "write",
                     fileState.fileName,
                     "Failed to write trace file");
        fileState.stream.flush();
        TraceRequire(!fileState.stream.fail(),
                     UbTraceCode::IO,
                     "flush",
                     fileState.fileName,
                     "Failed to flush trace file");
    }

    {
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        --fileState.activeWrites;
        fileState.lastUse = ++trace_lru_clock;
        ++trace_writer_stats.writeCount;
        ++trace_writer_stats.flushCount;
    }
    std::string empty;
    chunk.swap(empty);
}

void
UbTraceWriter::AppendBytesImpl(const TraceSinkHandle& sink, std::string line, uint32_t ownerId)
{
    const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
    TraceRequire(sink.IsValid() && sink.instance == instance_id && sink.epoch == epoch,
                 UbTraceCode::HANDLE,
                 "append",
                 "",
                 "Stale or invalid trace sink handle");
    auto& fileState = *static_cast<TraceFileState*>(sink.state);
    TraceOwnerState& owner = GetTraceOwner(ownerId);
    std::lock_guard<std::mutex> ownerGuard(owner.mutex);

    AppendOwned(fileState, owner, std::move(line));
}

void
UbTraceWriter::AccountDeferred(TraceOwnerState& owner,
                               std::size_t before,
                               std::size_t after,
                               std::size_t peak)
{
    TraceRequire(before <= owner.bufferedBytes,
                 UbTraceCode::ENCODING,
                 "budget",
                 "",
                 "Deferred buffer accounting underflow");
    const auto others = owner.bufferedBytes - before;
    owner.bufferedBytes = others + after;
    std::lock_guard<std::mutex> filesGuard(files_mutex);
    trace_writer_stats.peakBufferedBytes =
        std::max(trace_writer_stats.peakBufferedBytes, others + std::max(after, peak));
}

void
UbTraceWriter::ReserveDeferred(TraceOwnerState& owner, UbTraceDeferredBuffer& buffer)
{
    const auto retained = buffer.RetainedBytes();
    const auto peak = buffer.FlushBound();
    owner.temporaryReserve =
        std::max(owner.temporaryReserve, peak > retained ? peak - retained : 0);
    std::lock_guard<std::mutex> guard(files_mutex);
    trace_writer_stats.peakBufferedBytes = std::max(trace_writer_stats.peakBufferedBytes,
                                                    owner.bufferedBytes + owner.temporaryReserve);
}

void
UbTraceWriter::RefreshDeferredReserve(TraceOwnerState& owner)
{
    owner.temporaryReserve = 0;
    for (const auto& [buffer, file] : owner.deferred)
    {
        (void)file;
        const auto retained = buffer->RetainedBytes();
        const auto peak = buffer->FlushBound();
        owner.temporaryReserve =
            std::max(owner.temporaryReserve, peak > retained ? peak - retained : 0);
    }
}

void
UbTraceWriter::FlushDeferredOwned(TraceFileState& fileState,
                                  TraceOwnerState& owner,
                                  UbTraceDeferredBuffer& buffer)
{
    auto it = owner.chunks.find(&fileState);
    if (it != owner.chunks.end() && !it->second.empty())
    {
        const auto bytes = BufferedCapacity(it->second);
        CommitTraceChunk(fileState, it->second);
        owner.bufferedBytes -= bytes;
    }
    const auto before = buffer.RetainedBytes();
    const auto bound = buffer.FlushBound();
    std::string bytes;
    try
    {
        bytes = buffer.Flush();
    }
    catch (...)
    {
        AccountDeferred(owner, before, buffer.RetainedBytes(), buffer.OperationPeakBytes());
        throw;
    }
    AccountDeferred(owner, before, buffer.RetainedBytes(), buffer.OperationPeakBytes());
    TraceRequire(buffer.OperationPeakBytes() <= bound,
                 UbTraceCode::ENCODING,
                 "budget",
                 fileState.fileName,
                 "Deferred flush exceeded its declared allocation bound");
    TraceRequire(buffer.RetainedBytes() == 0,
                 UbTraceCode::ENCODING,
                 "flush",
                 fileState.fileName,
                 "Deferred flush retained unregistered payload memory");
    if (!bytes.empty())
    {
        CommitTraceChunk(fileState, bytes);
    }
}

void
UbTraceWriter::PressureFlush(TraceOwnerState& owner,
                             std::size_t incomingBytes,
                             bool includeDeferred)
{
    struct Pending
    {
        TraceFileState* file;
        std::string* chunk;
        UbTraceDeferredBuffer* buffer;
        std::size_t bytes;
    };

    std::vector<Pending> pending;
    pending.reserve(owner.chunks.size() + (includeDeferred ? owner.deferred.size() : 0));
    for (auto& [file, chunk] : owner.chunks)
    {
        if (!chunk.empty())
        {
            pending.push_back({file, &chunk, nullptr, BufferedCapacity(chunk)});
        }
    }
    if (includeDeferred)
    {
        for (auto& [buffer, file] : owner.deferred)
        {
            const auto bytes = buffer->RetainedBytes();
            if (bytes)
            {
                pending.push_back({file, nullptr, buffer, bytes});
            }
        }
    }
    std::sort(pending.begin(), pending.end(), [](const auto& a, const auto& b) {
        return a.bytes > b.bytes;
    });
    const auto target = trace_writer_config.lowWaterBytes > incomingBytes
                            ? trace_writer_config.lowWaterBytes - incomingBytes
                            : 0;
    for (const auto& item : pending)
    {
        if (owner.bufferedBytes + owner.temporaryReserve <= target)
        {
            break;
        }
        if (item.buffer)
        {
            FlushDeferredOwned(*item.file, owner, *item.buffer);
        }
        else if (!item.chunk->empty())
        {
            const auto bytes = BufferedCapacity(*item.chunk);
            CommitTraceChunk(*item.file, *item.chunk);
            owner.bufferedBytes -= bytes;
        }
    }
    RefreshDeferredReserve(owner);
    std::lock_guard<std::mutex> filesGuard(files_mutex);
    ++trace_writer_stats.pressureFlushCount;
}

void
UbTraceWriter::AppendOwned(TraceFileState& fileState,
                           TraceOwnerState& owner,
                           std::string line,
                           bool includeDeferred)
{
    // The caller may hand us a heavily overallocated string. Charge the capacity
    // retained by our chunk, rather than that unrelated input capacity.
    std::size_t incoming = line.empty() ? 0 : std::max(line.size(), std::string{}.capacity()) + 1;
    const auto prior = owner.chunks.find(&fileState);
    if (prior != owner.chunks.end() && !prior->second.empty() &&
        prior->second.size() + line.size() <= trace_writer_config.chunkBytes)
    {
        const auto& old = prior->second;
        const auto needed = old.size() + line.size();
        incoming = needed <= old.capacity()
                       ? 0
                       : std::max(needed, 2 * old.capacity()) + 1 - BufferedCapacity(old);
    }
    if (owner.bufferedBytes + owner.temporaryReserve + incoming >=
        trace_writer_config.highWaterBytes)
    {
        PressureFlush(owner, incoming, includeDeferred);
    }
    std::string& chunk = owner.chunks[&fileState];
    if (!chunk.empty() && chunk.size() + line.size() > trace_writer_config.chunkBytes)
    {
        const auto bytes = BufferedCapacity(chunk);
        CommitTraceChunk(fileState, chunk);
        owner.bufferedBytes -= bytes;
    }
    if (line.size() >= trace_writer_config.chunkBytes)
    {
        if (!owner.deferred.empty())
        {
            std::lock_guard<std::mutex> guard(files_mutex);
            trace_writer_stats.peakBufferedBytes =
                std::max(trace_writer_stats.peakBufferedBytes,
                         owner.bufferedBytes + BufferedCapacity(line));
        }
        CommitTraceChunk(fileState, line);
        return;
    }
    const auto before = BufferedCapacity(chunk);
    chunk += line;
    owner.bufferedBytes += BufferedCapacity(chunk) - before;
    {
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        trace_writer_stats.peakBufferedBytes = std::max(
            trace_writer_stats.peakBufferedBytes,
            owner.bufferedBytes + (owner.deferred.empty() ? 0 : before + BufferedCapacity(line)));
    }
    if (chunk.size() >= trace_writer_config.chunkBytes)
    {
        const auto bytes = BufferedCapacity(chunk);
        CommitTraceChunk(fileState, chunk);
        owner.bufferedBytes -= bytes;
    }
    if (includeDeferred &&
        owner.bufferedBytes + owner.temporaryReserve >= trace_writer_config.highWaterBytes)
    {
        PressureFlush(owner, 0, true);
    }
}

UbTraceStatus
UbTraceWriter::AppendDeferred(const TraceSinkHandle& sink,
                              UbTraceDeferredBuffer& buffer,
                              const void* record,
                              uint32_t ownerId)
{
    if (auto status = Status(); !status)
    {
        return status;
    }
    try
    {
        TraceRequire(record != nullptr,
                     UbTraceCode::HANDLE,
                     "append",
                     "",
                     "Null deferred trace record");
        TraceRequire(sink.IsValid() && sink.instance == instance_id &&
                         sink.epoch == trace_writer_epoch.load(std::memory_order_acquire),
                     UbTraceCode::HANDLE,
                     "append",
                     "",
                     "Stale deferred trace sink");
        auto& file = *static_cast<TraceFileState*>(sink.state);
        auto& owner = GetTraceOwner(ownerId);
        std::lock_guard<std::mutex> lock(owner.mutex);
        auto [it, inserted] = owner.deferred.emplace(&buffer, &file);
        TraceRequire(inserted || it->second == &file,
                     UbTraceCode::HANDLE,
                     "append",
                     file.fileName,
                     "Deferred buffer changed trace sink");
        const auto bound = buffer.AppendBound(record);
        const auto budget = owner.bufferedBytes + owner.temporaryReserve;
        if (budget >= trace_writer_config.highWaterBytes ||
            bound >= trace_writer_config.highWaterBytes - budget)
        {
            PressureFlush(owner, bound, true);
        }
        const auto before = buffer.RetainedBytes();
        std::string bytes;
        try
        {
            bytes = buffer.Append(record);
        }
        catch (...)
        {
            AccountDeferred(owner, before, buffer.RetainedBytes(), buffer.OperationPeakBytes());
            throw;
        }
        AccountDeferred(owner, before, buffer.RetainedBytes(), buffer.OperationPeakBytes());
        TraceRequire(buffer.OperationPeakBytes() <= bound,
                     UbTraceCode::ENCODING,
                     "budget",
                     file.fileName,
                     "Deferred append exceeded its declared allocation bound");
        ReserveDeferred(owner, buffer);
        // Commit older returned frames before pressure can end the newly begun block.
        if (!bytes.empty())
        {
            AppendOwned(file, owner, std::move(bytes), false);
        }
        if (owner.bufferedBytes + owner.temporaryReserve >= trace_writer_config.highWaterBytes)
        {
            PressureFlush(owner, 0, true);
        }
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

UbTraceStatus
UbTraceWriter::FlushDeferred(UbTraceDeferredBuffer& buffer, uint32_t ownerId)
{
    if (auto status = Status(); !status)
    {
        return status;
    }
    try
    {
        auto& owner = GetTraceOwner(ownerId);
        std::lock_guard<std::mutex> lock(owner.mutex);
        const auto it = owner.deferred.find(&buffer);
        if (it != owner.deferred.end())
        {
            FlushDeferredOwned(*it->second, owner, buffer);
            owner.deferred.erase(it);
            RefreshDeferredReserve(owner);
        }
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

void
UbTraceWriter::FlushTraceFile(TraceFileState& fileState)
{
    std::vector<TraceOwnerState*> owners;
    {
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        owners.reserve(trace_owners.size());
        for (auto& [ownerId, owner] : trace_owners)
        {
            (void)ownerId;
            owners.push_back(&owner);
        }
    }
    for (TraceOwnerState* owner : owners)
    {
        std::lock_guard<std::mutex> ownerGuard(owner->mutex);
        auto it = owner->chunks.find(&fileState);
        if (it != owner->chunks.end() && !it->second.empty())
        {
            const std::size_t bytes = BufferedCapacity(it->second);
            CommitTraceChunk(fileState, it->second);
            owner->bufferedBytes -= bytes;
        }
    }
}

void
UbTraceWriter::FlushTraceOwner(TraceOwnerState& owner)
{
    std::lock_guard<std::mutex> ownerGuard(owner.mutex);
    for (auto& [buffer, file] : owner.deferred)
    {
        FlushDeferredOwned(*file, owner, *buffer);
    }
    for (auto& [fileState, chunk] : owner.chunks)
    {
        if (!chunk.empty())
        {
            CommitTraceChunk(*fileState, chunk);
        }
    }
    owner.bufferedBytes = 0;
    owner.temporaryReserve = 0;
}

void
UbTraceWriter::SetHeaderImpl(const TraceSinkHandle& sink,
                             std::string_view header,
                             std::string_view suffix)
{
    const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
    TraceRequire(sink.IsValid() && sink.instance == instance_id && sink.epoch == epoch,
                 UbTraceCode::HANDLE,
                 "append",
                 "",
                 "Stale or invalid trace sink handle");
    std::lock_guard<std::mutex> filesGuard(files_mutex);
    auto& state = *static_cast<TraceFileState*>(sink.state);
    if (!state.headerWritten)
    {
        state.headerWritten = true;
        state.headerBytes = header;
        state.headerBytes += suffix;
    }
}

UbTraceStatus
UbTraceWriter::SaveFailure(const UbTraceStatus& status)
{
    if (status.code != UbTraceCode::IO && status.code != UbTraceCode::ENCODING)
    {
        return status;
    }
    std::lock_guard<std::mutex> lock(failure_mutex);
    if (!failed.load(std::memory_order_relaxed))
    {
        failure = status;
        failed.store(true, std::memory_order_release);
    }
    return failure;
}

UbTraceStatus
UbTraceWriter::Status() const
{
    if (!failed.load(std::memory_order_acquire))
    {
        return {};
    }
    std::lock_guard<std::mutex> lock(failure_mutex);
    return failure;
}

UbTraceStatus
UbTraceWriter::Configure(const UbTraceWriterConfig& config)
{
    try
    {
        std::lock_guard<std::mutex> lock(files_mutex);
        if (trace_writer_configured && trace_writer_config.chunkBytes == config.chunkBytes &&
            trace_writer_config.highWaterBytes == config.highWaterBytes &&
            trace_writer_config.lowWaterBytes == config.lowWaterBytes &&
            trace_writer_config.maxOpenFiles == config.maxOpenFiles)
        {
            return Status(); // Typed and legacy producers share this writer and its budget.
        }
        TraceRequire(files.empty() && trace_owners.empty(),
                     UbTraceCode::STATE,
                     "configure",
                     "",
                     "Cannot reconfigure an active writer");
        trace_writer_config = config;
        ResolveDescriptorLimit();
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

UbTraceStatus
UbTraceWriter::AppendBytes(const TraceSinkHandle& sink, std::string bytes, uint32_t ownerId)
{
    if (auto status = Status(); !status)
    {
        return status;
    }
    try
    {
        AppendBytesImpl(sink, std::move(bytes), ownerId);
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

UbTraceStatus
UbTraceWriter::FlushBytes(const TraceSinkHandle& sink)
{
    if (auto status = Status(); !status)
    {
        return status;
    }
    try
    {
        const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
        TraceRequire(sink.IsValid() && sink.instance == instance_id && sink.epoch == epoch,
                     UbTraceCode::HANDLE,
                     "flush",
                     "",
                     "Stale or invalid trace sink handle");
        FlushTraceFile(*static_cast<TraceFileState*>(sink.state));
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

UbTraceStatus
UbTraceWriter::SetHeader(const TraceSinkHandle& sink,
                         std::string_view header,
                         std::string_view suffix)
{
    if (auto status = Status(); !status)
    {
        return status;
    }
    try
    {
        SetHeaderImpl(sink, header, suffix);
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

UbTraceStatus
UbTraceWriter::FlushAll()
{
    if (auto status = Status(); !status)
    {
        return status;
    }
    try
    {
        for (auto& [ownerId, owner] : trace_owners)
        {
            (void)ownerId;
            FlushTraceOwner(owner);
        }
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

UbTraceStatus
UbTraceWriter::CloseAll()
{
    if (auto status = Status(); !status)
    {
        return status;
    }
    try
    {
        std::lock_guard<std::mutex> lock(files_mutex);
        for (auto& [name, file] : files)
        {
            (void)name;
            CloseTraceFile(file, false);
        }
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

void
UbTraceWriter::Discard()
{
    // Producers must have stopped. Never drain application chunks on this path.
    std::lock_guard<std::mutex> lock(files_mutex);
    trace_owners.clear();
    files.clear(); // Standard stream destruction may flush its own internal buffer.
    trace_open_sinks.clear();
    trace_open_files = 0;
    trace_lru_clock = 0;
    trace_writer_stats = {};
    trace_writer_config = {};
    trace_writer_configured = false;
    trace_writer_epoch.fetch_add(1, std::memory_order_release);
    std::lock_guard<std::mutex> errorLock(failure_mutex);
    failure = {};
    failed.store(false, std::memory_order_release);
}

UbTraceStatus
UbTraceWriter::Reset()
{
    auto status = FlushAll();
    if (status)
    {
        status = CloseAll();
    }
    const char* report = std::getenv("UB_TRACE_WRITER_REPORT");
    if (report != nullptr && std::string_view(report) == "1")
    {
        std::cerr << "TRACE_WRITER_METRICS"
                  << " chunkBytes=" << trace_writer_config.chunkBytes
                  << " highWaterBytes=" << trace_writer_config.highWaterBytes
                  << " lowWaterBytes=" << trace_writer_config.lowWaterBytes
                  << " effectiveMaxOpenFiles=" << trace_writer_config.effectiveMaxOpenFiles
                  << " opens=" << trace_writer_stats.openCount
                  << " writes=" << trace_writer_stats.writeCount
                  << " flushes=" << trace_writer_stats.flushCount
                  << " closes=" << trace_writer_stats.closeCount
                  << " lruCloses=" << trace_writer_stats.lruCloseCount
                  << " pressureFlushes=" << trace_writer_stats.pressureFlushCount
                  << " peakOpenFiles=" << trace_writer_stats.peakOpenFiles
                  << " peakBufferedBytes=" << trace_writer_stats.peakBufferedBytes << '\n';
    }
    Discard();
    return status;
}
} // namespace utils
