// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/test.h"

#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <sstream>

using namespace ns3;

namespace
{
class RoceNetworkExampleTest : public TestCase
{
  public:
    explicit RoceNetworkExampleTest(std::string mode)
        : TestCase("formal mixed operations, faults and owner cleanup in " + mode),
          m_mode(std::move(mode))
    {
    }

  private:
    void DoRun() override
    {
        const std::filesystem::path root = PROJECT_SOURCE_PATH;
        const auto outputPath = CreateTempDirFilename("roce-network-example-" + m_mode + ".log");
        const std::string python =
            std::system("command -v python3.12 >/dev/null 2>&1") == 0 ? "python3.12" : "python3";
        const std::string command = python + " \"" +
                                    (root / "src/roce/test/test-network-example.py").string() +
                                    "\" --binary \"" ROCE_EXAMPLE_PATH "\" --execution=" + m_mode +
                                    " > \"" + outputPath + "\" 2>&1";
        const int status = std::system(command.c_str());
        std::ifstream input(outputPath);
        std::ostringstream output;
        output << input.rdbuf();
        NS_TEST_ASSERT_MSG_EQ(status, 0, output.str());
        NS_TEST_ASSERT_MSG_NE(output.str().find("PASS formal mixed/control matrix"),
                              std::string::npos,
                              output.str());
    }

    std::string m_mode;
};

class RoceNetworkExampleSuite : public TestSuite
{
  public:
    RoceNetworkExampleSuite()
        : TestSuite("roce-network-example", Type::SYSTEM)
    {
        AddTestCase(new RoceNetworkExampleTest("SERIAL"), TestCase::Duration::QUICK);
#ifdef NS3_MTP
        AddTestCase(new RoceNetworkExampleTest("MTP"), TestCase::Duration::QUICK);
#endif
#ifdef NS3_MPI
        AddTestCase(new RoceNetworkExampleTest("MPI"), TestCase::Duration::QUICK);
#ifdef NS3_MTP
        AddTestCase(new RoceNetworkExampleTest("HYBRID"), TestCase::Duration::QUICK);
#endif
#endif
    }
} g_roceNetworkExampleSuite;
} // namespace
