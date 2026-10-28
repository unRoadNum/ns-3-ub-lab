// SPDX-License-Identifier: GPL-2.0-only
#ifndef DCQCN_RATE_H
#define DCQCN_RATE_H

#include "ns3/data-rate.h"
#include "ns3/nstime.h"

namespace ns3
{
/** Protocol-independent calculations from the UB DCQCN sender. Owners schedule events. */
struct DcqcnRateState
{
    double alpha{1.0};
    DataRate currentRate{100000000000ULL};
    DataRate targetRate{100000000000ULL};
    Time nextAvailableSendTime{0};
    uint64_t bytesSinceLastIncrease{0};
    uint32_t timeRecoveryEvents{0};
    uint32_t byteRecoveryEvents{0};

    static uint64_t ClampBitRate(uint64_t bitRate, DataRate lineRate);
    void Start(DataRate rate, Time now);
    void Recover(bool byteDriven,
                 DataRate lineRate,
                 uint32_t fastRecoveryLimit,
                 DataRate rateAi,
                 DataRate rateHai);
    void Congestion(DataRate lineRate, double gain, Time now);
    void DecayAlpha(double gain);
    void PacketSent(uint32_t bytes, Time now);
};

/** RED-ECN probability: zero through Kmin, linear to Pmax at Kmax, one above. */
double DcqcnMarkProbability(uint64_t occupancy, uint32_t kmin, uint32_t kmax, double pmax);
} // namespace ns3
#endif // DCQCN_RATE_H
