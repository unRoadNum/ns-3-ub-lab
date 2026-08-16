#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
TIMEOUT_SECONDS="${UB_TIMEOUT_SECONDS:-7200}"

cd "$SCRIPT_DIR"
exec python3.12 -B "$SCRIPT_DIR/run_ub_serial.py" \
    --timeout-seconds "$TIMEOUT_SECONDS" \
    > "$SCRIPT_DIR/ub_runner.stdout.log" \
    2> "$SCRIPT_DIR/ub_runner.stderr.log"
