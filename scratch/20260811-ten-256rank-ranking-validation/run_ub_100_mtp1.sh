#!/usr/bin/env bash

# Single-thread UB profile. Case inputs remain shared with the matrix, while
# runner logs and status records are written to the MTP=1 result root.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
export UB_MTP_THREADS=1
export UB_DEPENDENCY_VISIBILITY_DELAY=0ns
export UB_RESULT_ROOT_SUFFIX=mtp1
export UB_REQUIRE_MTP=0
export UB_SELECTION_PATH="$SCRIPT_DIR/execution-selection-mtp1.yaml"

exec bash "$SCRIPT_DIR/run_ub_100_mtp8.sh" "$@"
