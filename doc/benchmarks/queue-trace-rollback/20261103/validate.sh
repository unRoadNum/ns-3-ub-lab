#!/bin/bash
set -euo pipefail
out="$PWD/.scratch/queue-rollback-integration-20261103"
export PYTHONDONTWRITEBYTECODE=1
for suite in unified-bus-trace-writer unified-bus-protobuf-trace unified-bus-lifecycle-trace; do
  ./build/utils/ns3.44-test-runner --test-name="$suite" --verbose > "$out/$suite.log" 2>&1
  tail -1 "$out/$suite.log"
done
mpicxx -std=c++20 -shared -fPIC tests/protobuf_trace/io_fault_preload.cc -ldl -o "$out/io-fault.so"
g++ -std=c++20 -O3 -Wall -Wextra -Werror -isystem build/include tests/protobuf_trace/typed_record_replay.cc -Lbuild/lib -Wl,-rpath,"$PWD/build/lib" -lns3.44-unified-bus -lns3.44-core -o "$out/typed-record-replay"
export UB_TRACE_FAULT_LIBRARY="$out/io-fault.so"
export UB_TRACE_PARALLEL_FIXTURES="$out/parallel"
export PYTHONPATH="$PWD/tests/protobuf_trace:$PWD/scratch/ns-3-ub-tools"
python3.12 -m unittest -v test_batch_parallel test_paths test_parallel test_parallel_failures > "$out/python-integration.log" 2>&1
export BATCH_REPLAY_HELPER="$out/typed-record-replay"
python3.12 -m unittest -v trace_analysis.test_batch_trace trace_analysis.test_queue_batch_experiment > "$out/python-boundaries.log" 2>&1
python3.12 -m unittest discover -s tests/openusim_skills -p test_skill_docs.py -v > "$out/skill-docs.log" 2>&1
tail -4 "$out/python-integration.log"
tail -4 "$out/python-boundaries.log"
tail -4 "$out/skill-docs.log"
