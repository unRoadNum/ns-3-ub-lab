build_lib(
  LIBNAME roce
  SOURCE_FILES
    model/protocol/roce-header.cc
    model/roce-queue-pair.cc
    model/roce-net-device.cc
    model/roce-switch.cc
    model/protocol/roce-transport.cc
    helper/roce-network-helper.cc
  HEADER_FILES
    model/protocol/roce-header.h
    model/roce-queue-pair.h
    model/roce-net-device.h
    model/roce-switch.h
    model/protocol/roce-transport.h
    helper/roce-network-helper.h
  LIBRARIES_TO_LINK ${libunified-bus} ${libinternet} ${libpoint-to-point}
  TEST_SOURCES
    test/roce-dcqcn-test.cc
    test/roce-atomic-replay-test.cc
    test/roce-switch-fabric-test.cc
    test/roce-single-write-test.cc
    test/roce-write-recovery-test.cc
    test/roce-read-recovery-test.cc
    test/roce-send-receive-test.cc
)
