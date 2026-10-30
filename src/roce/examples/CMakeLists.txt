build_lib_example(
  NAME openusim-network-example
  SOURCE_FILES
    openusim-network-example.cc
    roce-case-runner.cc
    ../../unified-bus/examples/ub-case-runner.cc
  LIBRARIES_TO_LINK ${libunified-bus}
)
