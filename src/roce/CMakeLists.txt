set(roce_system_tests)
if(NS3_EXAMPLES)
  list(APPEND roce_system_tests test/roce-network-example-test.cc)
endif()

build_lib(
  LIBNAME roce
  SOURCE_FILES
    model/protocol/roce-pfc-header.cc
    model/protocol/roce-header.cc
    model/roce-queue-pair.cc
    model/roce-net-device.cc
    model/roce-switch.cc
    model/protocol/roce-transport.cc
    helper/roce-network-helper.cc
  HEADER_FILES
    model/protocol/roce-pfc-header.h
    model/protocol/roce-header.h
    model/roce-queue-pair.h
    model/roce-net-device.h
    model/roce-switch.h
    model/protocol/roce-transport.h
    helper/roce-network-helper.h
  LIBRARIES_TO_LINK ${libunified-bus} ${libinternet} ${libpoint-to-point}
  TEST_SOURCES
    ${roce_system_tests}
    test/roce-pfc-test.cc
    test/roce-dcqcn-test.cc
    test/roce-atomic-replay-test.cc
    test/roce-switch-fabric-test.cc
    test/roce-single-write-test.cc
    test/roce-write-recovery-test.cc
    test/roce-read-recovery-test.cc
    test/roce-conformance-test.cc
    test/roce-send-receive-test.cc
)

if(NS3_TESTS AND NS3_EXAMPLES)
  target_compile_definitions(
    roce-test PRIVATE ROCE_EXAMPLE_PATH="$<TARGET_FILE:openusim-network-example>"
  )
  add_dependencies(roce-test openusim-network-example)
endif()
