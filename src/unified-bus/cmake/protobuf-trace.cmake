# Included only when explicitly enabled. Never downloads dependencies.
find_package(Protobuf CONFIG QUIET)
if(NOT Protobuf_FOUND)
  find_package(Protobuf REQUIRED MODULE)
endif()
if(NOT TARGET protobuf::libprotobuf-lite OR NOT TARGET protobuf::protoc)
  message(FATAL_ERROR "Protobuf trace requires the installed protoc and libprotobuf-lite targets")
endif()
get_target_property(ub_trace_protoc protobuf::protoc IMPORTED_LOCATION)
if(NOT ub_trace_protoc)
  get_target_property(ub_trace_protoc protobuf::protoc IMPORTED_LOCATION_RELEASE)
endif()
if(NOT ub_trace_protoc)
  message(FATAL_ERROR "Cannot resolve the selected protoc executable; set Protobuf_PROTOC_EXECUTABLE")
endif()
set(ub_trace_proto "${CMAKE_CURRENT_SOURCE_DIR}/proto/ub-trace.proto")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${ub_trace_proto}")
set(ub_trace_probe "${CMAKE_CURRENT_BINARY_DIR}/trace-compat")
file(MAKE_DIRECTORY "${ub_trace_probe}")
execute_process(COMMAND "${ub_trace_protoc}" --version
                OUTPUT_VARIABLE ub_trace_protoc_version OUTPUT_STRIP_TRAILING_WHITESPACE
                RESULT_VARIABLE ub_trace_protoc_result)
if(NOT ub_trace_protoc_result EQUAL 0)
  message(FATAL_ERROR "Selected protoc cannot execute: ${ub_trace_protoc}")
endif()
execute_process(
  COMMAND "${ub_trace_protoc}" "--proto_path=${CMAKE_CURRENT_SOURCE_DIR}/proto"
          "--cpp_out=${ub_trace_probe}" "${ub_trace_proto}"
  RESULT_VARIABLE ub_trace_generate_result ERROR_VARIABLE ub_trace_generate_error)
if(NOT ub_trace_generate_result EQUAL 0)
  message(FATAL_ERROR "Selected protoc cannot generate the trace schema: ${ub_trace_generate_error}")
endif()
file(WRITE "${ub_trace_probe}/check.cc" "#include \"ub-trace.pb.h\"\n#include <google/protobuf/stubs/common.h>\n#include <iostream>\n#include <type_traits>\nint main() {\n  GOOGLE_PROTOBUF_VERIFY_VERSION;\n  static_assert(std::is_base_of<google::protobuf::MessageLite, openusim::trace::PortRecord>::value, \"Lite required\");\n  openusim::trace::PortRecord a,b; a.set_time_ps(1001); a.set_event(openusim::trace::PORT_TX);\n  std::string bytes; if (!a.SerializeToString(&bytes) || !b.ParseFromString(bytes) || b.time_ps()!=1001) return 1;\n  std::cout << GOOGLE_PROTOBUF_VERSION;\n}\n")
if(CMAKE_CROSSCOMPILING)
  message(FATAL_ERROR "Protobuf trace requires a native toolchain compatibility probe in this release")
endif()
unset(ub_trace_probe_compiles CACHE)
unset(ub_trace_probe_runs CACHE)
try_run(ub_trace_probe_runs ub_trace_probe_compiles "${ub_trace_probe}/build"
        SOURCES "${ub_trace_probe}/check.cc" "${ub_trace_probe}/ub-trace.pb.cc"
        LINK_LIBRARIES protobuf::libprotobuf-lite
        COMPILE_OUTPUT_VARIABLE ub_trace_probe_build_log
        RUN_OUTPUT_VARIABLE ub_trace_probe_output)
if(NOT ub_trace_probe_compiles OR NOT ub_trace_probe_runs EQUAL 0)
  message(FATAL_ERROR "Protobuf compiler/header/Lite runtime compatibility check failed:\n${ub_trace_probe_build_log}\n${ub_trace_probe_output}")
endif()
# A successful ABI probe alone can accept an unsupported mixed release. Older
# protoc uses the C++ three-part version; newer protoc omits the C++ major.
# Keep this release check in addition to, not instead of, generation/link/run.
if(NOT ub_trace_protoc_version MATCHES "^libprotoc ([0-9]+)\\.([0-9]+)(\\.([0-9]+))?$")
  message(FATAL_ERROR "Cannot identify selected protoc release: ${ub_trace_protoc_version}")
endif()
set(ub_trace_compiler_first "${CMAKE_MATCH_1}")
set(ub_trace_compiler_second "${CMAKE_MATCH_2}")
set(ub_trace_compiler_third "${CMAKE_MATCH_4}")
math(EXPR ub_trace_header_major "${ub_trace_probe_output} / 1000000")
math(EXPR ub_trace_header_minor "(${ub_trace_probe_output} / 1000) % 1000")
math(EXPR ub_trace_header_patch "${ub_trace_probe_output} % 1000")
if(ub_trace_compiler_third STREQUAL "")
  set(ub_trace_expected_minor "${ub_trace_compiler_first}")
  set(ub_trace_expected_patch "${ub_trace_compiler_second}")
else()
  if(NOT ub_trace_compiler_first EQUAL ub_trace_header_major)
    message(FATAL_ERROR "Protoc and C++ headers come from different releases")
  endif()
  set(ub_trace_expected_minor "${ub_trace_compiler_second}")
  set(ub_trace_expected_patch "${ub_trace_compiler_third}")
endif()
if(NOT ub_trace_expected_minor EQUAL ub_trace_header_minor OR
   NOT ub_trace_expected_patch EQUAL ub_trace_header_patch)
  message(FATAL_ERROR "Protoc and C++ headers come from different releases: ${ub_trace_protoc_version}; C++ ${ub_trace_probe_output}")
endif()
get_target_property(ub_trace_lite_location protobuf::libprotobuf-lite IMPORTED_LOCATION)
get_target_property(ub_trace_lite_includes protobuf::libprotobuf-lite INTERFACE_INCLUDE_DIRECTORIES)
message(STATUS "UB trace protoc: ${ub_trace_protoc} (${ub_trace_protoc_version})")
message(STATUS "UB trace Lite: ${ub_trace_lite_location}; headers: ${ub_trace_lite_includes}; header version: ${ub_trace_probe_output}")
set(ub_trace_generated "${CMAKE_CURRENT_BINARY_DIR}/trace-generated")
file(MAKE_DIRECTORY "${ub_trace_generated}")
add_custom_command(
  OUTPUT "${ub_trace_generated}/ub-trace.pb.cc" "${ub_trace_generated}/ub-trace.pb.h"
         "${ub_trace_generated}/schema.pb" "${ub_trace_generated}/ub-trace-schema.cc"
  COMMAND "${ub_trace_protoc}" "--proto_path=${CMAKE_CURRENT_SOURCE_DIR}/proto"
          "--cpp_out=${ub_trace_generated}" "--descriptor_set_out=${ub_trace_generated}/schema.pb"
          --include_imports "${ub_trace_proto}"
  COMMAND "${CMAKE_COMMAND}" "-DINPUT=${ub_trace_generated}/schema.pb"
          "-DOUTPUT=${ub_trace_generated}/ub-trace-schema.cc"
          -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/embed-trace-schema.cmake"
  DEPENDS "${ub_trace_proto}" "${ub_trace_protoc}"
          "${CMAKE_CURRENT_SOURCE_DIR}/cmake/embed-trace-schema.cmake"
  VERBATIM)
set(ub_trace_protobuf_sources "${ub_trace_generated}/ub-trace.pb.cc"
                              "${ub_trace_generated}/ub-trace-schema.cc")
set(ub_trace_batch_proto "${CMAKE_CURRENT_SOURCE_DIR}/proto/ub-trace-batch.proto")
set(ub_trace_queue_proto "${CMAKE_CURRENT_SOURCE_DIR}/proto/ub-trace-queue-experiment.proto")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
             "${ub_trace_batch_proto}" "${ub_trace_queue_proto}")
add_custom_command(
  OUTPUT "${ub_trace_generated}/ub-trace-batch.pb.cc" "${ub_trace_generated}/ub-trace-batch.pb.h"
         "${ub_trace_generated}/ub-trace-queue-experiment.pb.cc"
         "${ub_trace_generated}/ub-trace-queue-experiment.pb.h"
         "${ub_trace_generated}/schema-batch.pb" "${ub_trace_generated}/ub-trace-batch-schema.cc"
  COMMAND "${ub_trace_protoc}" "--proto_path=${CMAKE_CURRENT_SOURCE_DIR}/proto"
          "--cpp_out=${ub_trace_generated}"
          "--descriptor_set_out=${ub_trace_generated}/schema-batch.pb" --include_imports
          "${ub_trace_queue_proto}" "${ub_trace_batch_proto}"
  COMMAND "${CMAKE_COMMAND}" "-DINPUT=${ub_trace_generated}/schema-batch.pb"
          "-DOUTPUT=${ub_trace_generated}/ub-trace-batch-schema.cc" -DPREFIX=ubTraceBatchSchema
          -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/embed-trace-schema.cmake"
  DEPENDS "${ub_trace_proto}" "${ub_trace_queue_proto}" "${ub_trace_batch_proto}"
          "${ub_trace_protoc}" "${CMAKE_CURRENT_SOURCE_DIR}/cmake/embed-trace-schema.cmake"
  VERBATIM)
list(APPEND ub_trace_protobuf_sources "${ub_trace_generated}/ub-trace-batch.pb.cc"
     "${ub_trace_generated}/ub-trace-queue-experiment.pb.cc"
     "${ub_trace_generated}/ub-trace-batch-schema.cc")
set(ub_trace_protobuf_libraries protobuf::libprotobuf-lite)
