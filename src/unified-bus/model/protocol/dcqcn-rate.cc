// SPDX-License-Identifier: GPL-2.0-only
#include "dcqcn-rate.h"

#include <algorithm>

namespace ns3
{
uint64_t
DcqcnRateState::ClampBitRate(uint64_t bitRate, DataRate lineRate)
{
    return std::max<uint64_t>(1u, std::min<uint64_t>(bitRate, lineRate.GetBitRate()));
}

void
DcqcnRateState::Start(DataRate rate, Time now)
{
    currentRate = rate;
    targetRate = rate;
    nextAvailableSendTime = now;
}

void
DcqcnRateState::Recover(bool byteDriven,
                        DataRate lineRate,
                        uint32_t fastRecoveryLimit,
                        DataRate rateAi,
                        DataRate rateHai)
{
    if (byteDriven)
    {
        ++byteRecoveryEvents;
    }
    else
    {
        ++timeRecoveryEvents;
    }
    if (std::max(timeRecoveryEvents, byteRecoveryEvents) >= fastRecoveryLimit)
    {
        const auto step =
            std::min(timeRecoveryEvents, byteRecoveryEvents) > fastRecoveryLimit ? rateHai : rateAi;
        targetRate = DataRate(ClampBitRate(targetRate.GetBitRate() + step.GetBitRate(), lineRate));
    }
    currentRate =
        DataRate(ClampBitRate((currentRate.GetBitRate() + targetRate.GetBitRate()) / 2, lineRate));
}

void
DcqcnRateState::Congestion(DataRate lineRate, double gain, Time now)
{
    targetRate = currentRate;
    const uint64_t previousBitRate = currentRate.GetBitRate();
    const double cutBitRate = static_cast<double>(previousBitRate) * (1.0 - alpha / 2.0);
    const uint64_t nextBitRate = ClampBitRate(static_cast<uint64_t>(cutBitRate), lineRate);
    currentRate = DataRate(nextBitRate);
    if (previousBitRate > 0 && nextAvailableSendTime > now && nextBitRate > 0)
    {
        const Time outstandingDebt = nextAvailableSendTime - now;
        const double rescale =
            static_cast<double>(previousBitRate) / static_cast<double>(nextBitRate);
        nextAvailableSendTime = now + Seconds(outstandingDebt.GetSeconds() * rescale);
    }
    alpha = (1.0 - gain) * alpha + gain;
}

void
DcqcnRateState::DecayAlpha(double gain)
{
    alpha = (1.0 - gain) * alpha;
}

void
DcqcnRateState::PacketSent(uint32_t bytes, Time now)
{
    if (nextAvailableSendTime < now)
    {
        nextAvailableSendTime = now;
    }
    const uint64_t bits = static_cast<uint64_t>(bytes) * 8u;
    const double seconds =
        static_cast<double>(bits) / static_cast<double>(currentRate.GetBitRate());
    nextAvailableSendTime += Seconds(seconds);
    bytesSinceLastIncrease += bytes;
}

double
DcqcnMarkProbability(uint64_t occupancy, uint32_t kmin, uint32_t kmax, double pmax)
{
    if (occupancy <= kmin)
    {
        return 0.0;
    }
    double probability = 1.0;
    if (kmax > kmin && occupancy <= kmax)
    {
        const double span = static_cast<double>(kmax - kmin);
        probability = pmax * (static_cast<double>(occupancy - kmin) / span);
    }
    return probability;
}
} // namespace ns3
