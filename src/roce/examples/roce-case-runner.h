// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_CASE_RUNNER_H
#define ROCE_CASE_RUNNER_H

namespace ns3
{
/**
 * Run a configured RoCE-only network case through the shared example driver.
 * @param argc Number of command-line arguments.
 * @param argv Command-line arguments, including --case-path.
 * @return Zero when all operations succeed and all configured QPs drain.
 */
int RunRoceCaseRunner(int argc, char* argv[]);
} // namespace ns3

#endif
