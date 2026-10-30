// SPDX-License-Identifier: GPL-2.0-only
#include "../../unified-bus/examples/ub-case-runner.h"
#include "roce-case-runner.h"

#include <iostream>
#include <string>
#include <vector>

int
main(int argc, char* argv[])
{
    // Select once, before any topology is installed. Existing UB runner/defaults remain active.
    std::string protocol = "UB";
    std::vector<char*> ubArgs{argv[0]};
    for (int i = 1; i < argc; ++i)
    {
        std::string argument(argv[i]);
        if (argument.rfind("--NetworkProtocol=", 0) == 0)
        {
            protocol = argument.substr(18);
        }
        else
        {
            ubArgs.push_back(argv[i]);
        }
    }
    if (protocol == "UB")
    {
        return ns3::RunUbCaseRunner(ubArgs.size(), ubArgs.data());
    }
    if (protocol != "ROCE_V2")
    {
        std::cerr << "NetworkProtocol must be UB or ROCE_V2\n";
        return 1;
    }
    return ns3::RunRoceCaseRunner(ubArgs.size(), ubArgs.data());
}
