#!/usr/bin/env bash

# Serial UB runner for the 256-rank matrix. The default profile is MTP=8;
# run_ub_100_mtp1.sh invokes this runner with a single-thread profile.
# The configurable watchdog covers the UB run marker through the UB run-finished
# marker; the authoritative UB run metric is the internal summary's `run` field.
# Trace parsing continues after the runner sees [run] Simulation finished.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd -P)"
PACKAGE_NAME="$(basename "$SCRIPT_DIR")"
MATRIX="$SCRIPT_DIR/matrix.yaml"
MANIFEST="$SCRIPT_DIR/command-manifest.yaml"
SELECTION="${UB_SELECTION_PATH:-$SCRIPT_DIR/execution-selection.yaml}"
CASE_ROOT="$SCRIPT_DIR/cases"
RESULT_ROOT_SUFFIX="${UB_RESULT_ROOT_SUFFIX:-mtp8}"
RESULT_ROOT="$SCRIPT_DIR/simulation/ub-run-results-${RESULT_ROOT_SUFFIX}"
THREADS="${UB_MTP_THREADS:-8}"
DEPENDENCY_VISIBILITY_DELAY="${UB_DEPENDENCY_VISIBILITY_DELAY:-10ns}"
REQUIRE_MTP="${UB_REQUIRE_MTP:-1}"
SIM_TIMEOUT_SECONDS="${UB_SIM_TIMEOUT_SECONDS:-3600}"
MODE="run"
ONE_CASE=""
AFTER_CASE=""
RERUN=0
ACTIVE_PID=""
STDOUT_FILTER_PID=""
STDOUT_FIFO=""
STDOUT_FIFO_DIR=""

# These high-risk ring cases are deliberately kept in the tail of the queue.
# The matrix and command manifest remain in their scientific matrix order;
# this is only an execution-order policy for the serial runner.  The MTP=1
# wrapper reuses this runner, so the same tail applies to both UB profiles.
DEFERRED_CASE_IDS=(
    "ring256__ar_fullmesh__64KB"
    "ring256__ar_fullmesh__256KB"
    "ring256__ar_fullmesh__4MB"
    "ring256__ar_fullmesh__16MB"
    "ring256__ar_rhd__64KB"
    "ring256__ar_rhd__256KB"
    "ring256__ar_rhd__4MB"
    "ring256__ar_rhd__16MB"
)

if [[ ! "$SIM_TIMEOUT_SECONDS" =~ ^[1-9][0-9]*$ ]]; then
    echo 'UB_SIM_TIMEOUT_SECONDS must be a positive integer number of seconds' >&2
    exit 2
fi

usage() {
    printf '%s\n' \
        'Usage: bash ./run_ub_100_mtp8.sh --dry-run' \
        '       bash ./run_ub_100_mtp8.sh' \
        '       bash ./run_ub_100_mtp8.sh --run-one CASE_ID' \
        '       bash ./run_ub_100_mtp8.sh --after-case CASE_ID' \
        '       bash ./run_ub_100_mtp8.sh --rerun'
}

while (($# > 0)); do
    case "$1" in
        --dry-run) MODE="dry-run"; shift ;;
        --run-one)
            [[ $# -ge 2 ]] || { echo '--run-one requires a case ID' >&2; exit 2; }
            ONE_CASE="$2"
            shift 2
            ;;
        --after-case)
            [[ $# -ge 2 ]] || { echo '--after-case requires a case ID' >&2; exit 2; }
            AFTER_CASE="$2"
            shift 2
            ;;
        --rerun) RERUN=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
done

command -v python3.12 >/dev/null || { echo 'python3.12 is required in WSL' >&2; exit 1; }
command -v grep >/dev/null || { echo 'grep is required' >&2; exit 1; }
command -v setsid >/dev/null || { echo 'setsid is required in WSL' >&2; exit 1; }
command -v ps >/dev/null || { echo 'ps is required' >&2; exit 1; }
command -v awk >/dev/null || { echo 'awk is required' >&2; exit 1; }
command -v mkfifo >/dev/null || { echo 'mkfifo is required' >&2; exit 1; }
command -v mktemp >/dev/null || { echo 'mktemp is required' >&2; exit 1; }
command -v tr >/dev/null || { echo 'tr is required' >&2; exit 1; }
[[ -f "$REPO_ROOT/ns3" ]] || { echo "missing ns3 launcher: $REPO_ROOT/ns3" >&2; exit 1; }
[[ -f "$MATRIX" && -f "$MANIFEST" && -f "$SELECTION" ]] || {
    echo 'matrix.yaml, command-manifest.yaml, and execution-selection.yaml are required' >&2
    exit 1
}

PREFLIGHT_FILE="$(mktemp)"
cleanup_preflight() { rm -f "$PREFLIGHT_FILE"; }
trap cleanup_preflight EXIT

if ! python3.12 - "$MATRIX" "$MANIFEST" "$SELECTION" "$PACKAGE_NAME" "$CASE_ROOT" \
    "$DEPENDENCY_VISIBILITY_DELAY" "$THREADS" > "$PREFLIGHT_FILE" <<'PY'
import hashlib
import shlex
import sys
from pathlib import Path

try:
    import yaml
except ImportError as error:
    raise SystemExit(f"PyYAML is required: {error}")

matrix_path = Path(sys.argv[1])
manifest_path = Path(sys.argv[2])
selection_path = Path(sys.argv[3])
package_name = sys.argv[4]
case_root = Path(sys.argv[5])
expected_dependency_visibility_delay = sys.argv[6]
expected_mtp_threads = int(sys.argv[7])

matrix = yaml.safe_load(matrix_path.read_text(encoding="utf-8"))
manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
selection = yaml.safe_load(selection_path.read_text(encoding="utf-8"))
rows = matrix.get("cases", [])
commands = manifest.get("commands", [])
matrix_ids = [str(row["case_id"]) for row in rows]
manifest_ids = [str(row["case_id"]) for row in commands]
if len(matrix_ids) != 100 or len(set(matrix_ids)) != 100:
    raise SystemExit(f"matrix must contain 100 unique cases, found {len(matrix_ids)}")
if manifest_ids != matrix_ids:
    raise SystemExit("command manifest order/IDs do not exactly match matrix.yaml")

run_ids = [str(value) for value in selection.get("run_case_ids", [])]
skip_ids = [str(value) for value in selection.get("skip_case_ids", [])]
if len(set(run_ids)) != len(run_ids) or len(set(skip_ids)) != len(skip_ids):
    raise SystemExit("execution selection contains duplicate case IDs")
if set(run_ids) & set(skip_ids):
    raise SystemExit("run_case_ids and skip_case_ids overlap")
if set(run_ids) | set(skip_ids) != set(matrix_ids) or len(run_ids) + len(skip_ids) != 100:
    raise SystemExit("execution selection does not partition all 100 matrix cases")
if run_ids != [case_id for case_id in matrix_ids if case_id in set(run_ids)]:
    raise SystemExit("run_case_ids must preserve matrix order")

expected_trace = {
    "UB_TRACE_ENABLE": "true",
    "UB_TASK_TRACE_ENABLE": "true",
    "UB_PACKET_TRACE_ENABLE": "false",
    "UB_PORT_TRACE_ENABLE": "false",
    "UB_QUEUE_TRACE_ENABLE": "false",
    "UB_PARSE_TRACE_ENABLE": "true",
    "UB_RECORD_PKT_TRACE": "false",
}
if str(selection.get("mtp_dependency_visibility_delay", "")) != expected_dependency_visibility_delay:
    raise SystemExit(
        "execution-selection.yaml must record "
        f"mtp_dependency_visibility_delay: {expected_dependency_visibility_delay}"
    )

def check_task_trace_only(case_id: str, case_dir: Path) -> None:
    path = case_dir / "network_attribute.txt"
    if not path.is_file():
        raise SystemExit(f"{case_id}: missing network_attribute.txt")
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "global" and parts[1] in expected_trace:
            values[parts[1]] = parts[2].strip('"')
    if values != expected_trace:
        raise SystemExit(f"{case_id}: trace settings are not TaskTrace-only: {values}")

by_id = {str(command["case_id"]): command for command in commands}
print(f"AUTH\t{str(bool(selection.get('ub_simulation_authorized', False))).lower()}\t{len(run_ids)}\t{len(skip_ids)}")
for case_id in matrix_ids:
    if case_id not in run_ids:
        continue
    command_entry = by_id[case_id]
    case_dir_rel = str(command_entry["case_dir"])
    case_dir = case_root / case_dir_rel.removeprefix("cases/")
    check_task_trace_only(case_id, case_dir)
    command = str(command_entry.get("simulation_command", ""))
    tokens = shlex.split(command)
    if len(tokens) != 5 or tokens[:4] != ["python3.12", "./ns3", "run", "--no-build"]:
        raise SystemExit(f"{case_id}: unsupported simulation command shape: {command}")
    nested_tokens = shlex.split(tokens[4])
    expected_path = f"--case-path={case_dir_rel}"
    if expected_path not in nested_tokens:
        raise SystemExit(f"{case_id}: manifest command does not point to its case directory")
    if "--RngRun=10" not in nested_tokens:
        raise SystemExit(f"{case_id}: manifest command is missing --RngRun=10")
    manifest_delay_indices = [
        index for index, token in enumerate(nested_tokens)
        if token.startswith("--dependency-visibility-delay=")
    ]
    if len(manifest_delay_indices) != 1:
        raise SystemExit(f"{case_id}: manifest command must contain one dependency visibility delay")
    manifest_delay = nested_tokens[manifest_delay_indices[0]].split("=", 1)[1]
    if manifest_delay != "10ns":
        raise SystemExit(
            f"{case_id}: command-manifest canonical delay must remain 10ns, found {manifest_delay}"
        )
    nested_tokens[manifest_delay_indices[0]] = (
        f"--dependency-visibility-delay={expected_dependency_visibility_delay}"
    )
    resolved_path = f"--case-path=scratch/{package_name}/{case_dir_rel}"
    nested_tokens[nested_tokens.index(expected_path)] = resolved_path
    nested_tokens.append(f"--mtp-threads={expected_mtp_threads}")
    tokens[4] = shlex.join(nested_tokens)
    print(f"CASE\t{case_id}\t{case_dir_rel}\t{shlex.join(tokens)}")
PY
then
    echo 'preflight failed; no simulation was started' >&2
    exit 1
fi

mapfile -t PREFLIGHT_LINES < "$PREFLIGHT_FILE"
AUTH_LINE="${PREFLIGHT_LINES[0]:-}"
IFS=$'\t' read -r AUTHORIZED SELECTED_COUNT SKIPPED_COUNT <<< "${AUTH_LINE#AUTH$'\t'}"
if [[ -z "$AUTHORIZED" ]]; then
    echo 'invalid preflight authorization record' >&2
    exit 1
fi

CASE_RECORDS=()
for line in "${PREFLIGHT_LINES[@]:1}"; do
    [[ "$line" == CASE$'\t'* ]] || continue
    CASE_RECORDS+=("$line")
done

is_deferred_case() {
    local candidate="$1"
    local deferred_id
    for deferred_id in "${DEFERRED_CASE_IDS[@]}"; do
        if [[ "$candidate" == "$deferred_id" ]]; then
            return 0
        fi
    done
    return 1
}

# Keep the approved selection and matrix untouched, but execute the selected
# records as: all ordinary cases in matrix order, then the deferred tail in
# the explicit order above.  This also works for a subset selection: skipped
# deferred cases simply do not appear in CASE_RECORDS.
NORMAL_CASE_RECORDS=()
DEFERRED_CASE_RECORDS=()
for line in "${CASE_RECORDS[@]}"; do
    IFS=$'\t' read -r tag case_id case_dir command_text <<< "$line"
    if is_deferred_case "$case_id"; then
        DEFERRED_CASE_RECORDS+=("$line")
    else
        NORMAL_CASE_RECORDS+=("$line")
    fi
done

ORDERED_CASE_RECORDS=()
ORDERED_CASE_RECORDS+=("${NORMAL_CASE_RECORDS[@]}")
for deferred_id in "${DEFERRED_CASE_IDS[@]}"; do
    for line in "${DEFERRED_CASE_RECORDS[@]}"; do
        IFS=$'\t' read -r tag case_id case_dir command_text <<< "$line"
        if [[ "$case_id" == "$deferred_id" ]]; then
            ORDERED_CASE_RECORDS+=("$line")
            break
        fi
    done
done
CASE_RECORDS=("${ORDERED_CASE_RECORDS[@]}")
DEFERRED_CASE_COUNT="${#DEFERRED_CASE_RECORDS[@]}"

if [[ -n "$ONE_CASE" ]]; then
    [[ -z "$AFTER_CASE" ]] || { echo '--run-one and --after-case are mutually exclusive' >&2; exit 2; }
    FOUND=0
    FILTERED=()
    for line in "${CASE_RECORDS[@]}"; do
        IFS=$'\t' read -r tag case_id case_dir command_text <<< "$line"
        if [[ "$case_id" == "$ONE_CASE" ]]; then
            FILTERED+=("$line")
            FOUND=1
        fi
    done
    [[ "$FOUND" -eq 1 ]] || { echo "case is not in run_case_ids: $ONE_CASE" >&2; exit 2; }
    CASE_RECORDS=("${FILTERED[@]}")
fi

if [[ -n "$AFTER_CASE" ]]; then
    FOUND=0
    FILTERED=()
    for line in "${CASE_RECORDS[@]}"; do
        IFS=$'\t' read -r tag case_id case_dir command_text <<< "$line"
        if [[ "$FOUND" -eq 1 ]]; then
            FILTERED+=("$line")
        elif [[ "$case_id" == "$AFTER_CASE" ]]; then
            FOUND=1
        fi
    done
    [[ "$FOUND" -eq 1 ]] || { echo "case is not in run_case_ids: $AFTER_CASE" >&2; exit 2; }
    CASE_RECORDS=("${FILTERED[@]}")
fi

CONFIG_OUTPUT="$(python3.12 "$REPO_ROOT/ns3" show config 2>/dev/null || true)"
if grep -q 'Multithreaded Simulation.*ON' <<< "$CONFIG_OUTPUT"; then
    MTP_STATUS='ON'
else
    MTP_STATUS='OFF'
fi

if [[ "$MODE" == 'dry-run' ]]; then
    echo "repo_root=$REPO_ROOT"
    echo "package_root=$SCRIPT_DIR"
    echo "mtp_status=$MTP_STATUS"
    echo "mtp_threads=$THREADS"
    echo "dependency_visibility_delay=$DEPENDENCY_VISIBILITY_DELAY"
    echo "result_root=$RESULT_ROOT"
    echo "simulation_wallclock_timeout_seconds=$SIM_TIMEOUT_SECONDS"
    echo "selection_authorized=$AUTHORIZED"
    echo "selected_case_count=$SELECTED_COUNT"
    echo "skipped_case_count=$SKIPPED_COUNT"
    echo "dry_run_case_count=${#CASE_RECORDS[@]}"
    echo "deferred_tail_case_count=$DEFERRED_CASE_COUNT"
    for deferred_id in "${DEFERRED_CASE_IDS[@]}"; do
        for line in "${DEFERRED_CASE_RECORDS[@]}"; do
            IFS=$'\t' read -r tag case_id case_dir command_text <<< "$line"
            if [[ "$case_id" == "$deferred_id" ]]; then
                echo "deferred_tail_case_id=$case_id"
                break
            fi
        done
    done
    for line in "${CASE_RECORDS[@]}"; do
        IFS=$'\t' read -r tag case_id case_dir command_text <<< "$line"
        echo "$command_text"
    done
    exit 0
fi

echo "[order] deferred_tail_case_count=$DEFERRED_CASE_COUNT"

if [[ "$AUTHORIZED" != 'true' ]]; then
    echo 'execution-selection.yaml has ub_simulation_authorized: false; no simulation started' >&2
    echo 'Obtain explicit execution approval and update only the selection authorization record.' >&2
    exit 1
fi
if [[ "$REQUIRE_MTP" == '1' && "$MTP_STATUS" != 'ON' ]]; then
    echo 'MTP is not enabled in the current ns-3 build; no simulation started' >&2
    exit 1
fi
if [[ "${#CASE_RECORDS[@]}" -eq 0 ]]; then
    echo 'no selected cases to run' >&2
    exit 1
fi

mkdir -p "$RESULT_ROOT"
cd "$REPO_ROOT"

terminate_active() {
    if group_exists; then
        kill -TERM -- "-$ACTIVE_PID" 2>/dev/null || kill -TERM "$ACTIVE_PID" 2>/dev/null || true
        sleep 2
        kill -KILL -- "-$ACTIVE_PID" 2>/dev/null || kill -KILL "$ACTIVE_PID" 2>/dev/null || true
    fi
}
terminate_output_filter() {
    if [[ -n "$STDOUT_FILTER_PID" ]] && kill -0 "$STDOUT_FILTER_PID" 2>/dev/null; then
        kill -TERM "$STDOUT_FILTER_PID" 2>/dev/null || true
    fi
}
cleanup_on_signal() {
    terminate_active
    terminate_output_filter
    if [[ -n "$STDOUT_FIFO" ]]; then
        rm -f "$STDOUT_FIFO"
    fi
    if [[ -n "$STDOUT_FIFO_DIR" ]]; then
        rmdir "$STDOUT_FIFO_DIR" 2>/dev/null || true
    fi
    STDOUT_FIFO=""
    STDOUT_FIFO_DIR=""
    cleanup_preflight
}
trap cleanup_on_signal INT TERM

extract_run_seconds() {
    local log_path="$1"
    local line value unit
    line="$(grep -E '\[summary\][[:space:]]+run[[:space:]]*:' "$log_path" | tail -n 1 || true)"
    if [[ "$line" =~ :[[:space:]]*([0-9]+(\.[0-9]+)?)[[:space:]]+(us|ms|s) ]]; then
        value="${BASH_REMATCH[1]}"
        unit="${BASH_REMATCH[3]}"
        case "$unit" in
            us) awk "BEGIN { printf \"%.9f\", $value / 1000000 }" ;;
            ms) awk "BEGIN { printf \"%.9f\", $value / 1000 }" ;;
            s)  printf '%s' "$value" ;;
        esac
    else
        printf ''
    fi
}

clean_non_task_traces() {
    local case_dir="$1"
    if [[ -d "$case_dir/runlog" ]]; then
        find "$case_dir/runlog" -type f ! -name 'TaskTrace*' -delete
    fi
}

# Drop the high-frequency progress line while preserving normal output and a
# single warning sample. Marker files let the watchdog monitor new events
# without rescanning an ever-growing multi-gigabyte log.
filter_runtime_output() {
    local log_path="$1"
    local started_marker="$2"
    local finished_marker="$3"
    local warning_log="$4"
    tr '\r' '\n' | awk \
        -v started_marker="$started_marker" \
        -v finished_marker="$finished_marker" \
        -v warning_log="$warning_log" '
        function mark(path) {
            if (!(path in marked)) {
                printf "%s", "" > path
                close(path)
                marked[path] = 1
            }
        }
        index($0, "[case] Run case:") { mark(started_marker) }
        index($0, "[run] Simulation finished.") { mark(finished_marker) }
        index($0, "Simulation time progress:") {
            if (index($0, "WARNING") && !warning_seen) {
                print $0 > warning_log
                close(warning_log)
                warning_seen = 1
            }
            next
        }
        { print }
    ' > "$log_path"
}

group_exists() {
    [[ -n "$ACTIVE_PID" ]] && kill -0 -- "-$ACTIVE_PID" 2>/dev/null
}

active_exists() {
    [[ -n "$ACTIVE_PID" ]] && kill -0 "$ACTIVE_PID" 2>/dev/null
}

wait_for_group_exit() {
    local grace_seconds="$1"
    local grace_start now
    grace_start="$(date +%s)"
    while group_exists; do
        now="$(date +%s)"
        if (( now - grace_start >= grace_seconds )); then
            kill -KILL -- "-$ACTIVE_PID" 2>/dev/null || kill -KILL "$ACTIVE_PID" 2>/dev/null || true
            break
        fi
        sleep 1
    done
}

wait_for_active_exit() {
    local grace_seconds="$1"
    local grace_start now
    grace_start="$(date +%s)"
    while active_exists; do
        now="$(date +%s)"
        if (( now - grace_start >= grace_seconds )); then
            kill -KILL "$ACTIVE_PID" 2>/dev/null || true
            kill -KILL -- "-$ACTIVE_PID" 2>/dev/null || true
            break
        fi
        sleep 1
    done
}

for line in "${CASE_RECORDS[@]}"; do
    IFS=$'\t' read -r tag case_id case_dir_rel command_text <<< "$line"
    case_dir="$SCRIPT_DIR/$case_dir_rel"
    result_dir="$RESULT_ROOT/$case_id"
    status_file="$result_dir/status.json"
    mkdir -p "$result_dir"
    if [[ -f "$status_file" && "$RERUN" -eq 0 ]]; then
        existing_status="$(python3.12 - "$status_file" <<'PY'
import json
import sys
from pathlib import Path

try:
    print(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")).get("status", ""))
except (OSError, ValueError):
    print("")
PY
)"
        if [[ "$existing_status" == "success" ]]; then
            echo "[skip] $case_id (success already recorded)"
            continue
        fi
        echo "[retry] $case_id (previous status=${existing_status:-unknown})"
    fi
    if [[ -f "$case_dir/output/task_statistics.csv" && "$RERUN" -eq 0 ]]; then
        echo "[error] existing task_statistics.csv without --rerun: $case_id" >&2
        exit 1
    fi

    launch_start_ns="$(date +%s%N)"
    start_iso="$(date --iso-8601=seconds)"
    printf '%s\n' "$command_text" > "$result_dir/command.txt"
    console_log="$result_dir/console.log"
    stderr_log="$result_dir/stderr.log"
    started_marker="$result_dir/.simulation_started"
    finished_marker="$result_dir/.simulation_finished"
    warning_log="$result_dir/progress-warning-sample.log"
    # The case directory is on /mnt/d, whose Windows-backed filesystem does
    # not support FIFOs. Keep only this transient pipe in the WSL filesystem;
    # durable logs and results remain under the experiment package.
    STDOUT_FIFO_DIR="$(mktemp -d "${TMPDIR:-/tmp}/openusim-ub-${case_id}.XXXXXX")"
    STDOUT_FIFO="$STDOUT_FIFO_DIR/stdout.fifo"
    if [[ -f "$console_log" ]]; then
        archive_stamp="$(date +%Y%m%d-%H%M%S)"
        mv "$console_log" "$result_dir/console.previous-$archive_stamp.log"
    fi
    rm -f "$started_marker" "$finished_marker" "$warning_log"
    if ! mkfifo "$STDOUT_FIFO"; then
        echo "[failed] $case_id cannot create WSL FIFO at $STDOUT_FIFO" >&2
        rmdir "$STDOUT_FIFO_DIR" 2>/dev/null || true
        STDOUT_FIFO=""
        STDOUT_FIFO_DIR=""
        printf '{\n  "case_id": "%s",\n  "status": "failed",\n  "return_code": null,\n  "mtp_threads": %s,\n  "dependency_visibility_delay": "%s",\n  "simulation_timeout_seconds": %s,\n  "ub_run_wallclock_seconds": null,\n  "case_total_wallclock_seconds": null,\n  "failure_reason": "cannot create WSL FIFO for streaming stdout filter"\n}\n' \
            "$case_id" "$THREADS" "$DEPENDENCY_VISIBILITY_DELAY" "$SIM_TIMEOUT_SECONDS" > "$status_file"
        continue
    fi
    : > "$stderr_log"
    echo "[start] $case_id mtp_threads=$THREADS dependency_visibility_delay=$DEPENDENCY_VISIBILITY_DELAY simulation_timeout=${SIM_TIMEOUT_SECONDS}s"

    set +e
    filter_runtime_output "$console_log" "$started_marker" "$finished_marker" "$warning_log" < "$STDOUT_FIFO" &
    STDOUT_FILTER_PID=$!
    setsid bash -c "$command_text" \
        > "$STDOUT_FIFO" 2> "$stderr_log" &
    ACTIVE_PID=$!
    simulation_started=0
    simulation_finished=0
    watchdog_start_ns="$launch_start_ns"
    timed_out=0
    while active_exists; do
        if [[ "$simulation_started" -eq 0 && -f "$started_marker" ]]; then
            simulation_started=1
            watchdog_start_ns="$(date +%s%N)"
            echo "[simulation-started] $case_id; ${SIM_TIMEOUT_SECONDS}s watchdog begins"
        fi
        if [[ "$simulation_finished" -eq 0 && -f "$finished_marker" ]]; then
            simulation_finished=1
            echo "[simulation-finished] $case_id; trace parsing is outside the one-hour simulation budget"
        fi
        now_ns="$(date +%s%N)"
        elapsed_ns=$((now_ns - watchdog_start_ns))
        if [[ "$simulation_finished" -eq 0 && "$elapsed_ns" -ge $((SIM_TIMEOUT_SECONDS * 1000000000)) ]]; then
            timed_out=1
            echo "[timeout] $case_id exceeded ${SIM_TIMEOUT_SECONDS}s before [run] Simulation finished" >&2
            kill -TERM -- "-$ACTIVE_PID" 2>/dev/null || kill -TERM "$ACTIVE_PID" 2>/dev/null || true
            wait_for_group_exit 30
            wait_for_active_exit 30
            break
        fi
        sleep 1
    done
    if active_exists; then
        wait_for_active_exit 30
    fi
    wait "$ACTIVE_PID"
    return_code=$?
    wait "$STDOUT_FILTER_PID"
    filter_return_code=$?
    ACTIVE_PID=""
    STDOUT_FILTER_PID=""
    rm -f "$STDOUT_FIFO"
    rmdir "$STDOUT_FIFO_DIR" 2>/dev/null || true
    STDOUT_FIFO=""
    STDOUT_FIFO_DIR=""
    end_ns="$(date +%s%N)"
    end_iso="$(date --iso-8601=seconds)"
    total_wallclock_seconds="$(awk "BEGIN { printf \"%.3f\", ($end_ns - $launch_start_ns) / 1000000000 }")"
    run_wallclock_seconds="$(extract_run_seconds "$console_log")"
    status='success'
    if [[ "$timed_out" -eq 1 ]]; then
        status='timeout'
    elif [[ "$return_code" -ne 0 || -z "$run_wallclock_seconds" ]]; then
        status='failed'
    elif [[ ! -f "$case_dir/output/task_statistics.csv" ]]; then
        status='incomplete'
    fi
    clean_non_task_traces "$case_dir"
    printf '{\n  "case_id": "%s",\n  "status": "%s",\n  "return_code": %s,\n  "mtp_threads": %s,\n  "dependency_visibility_delay": "%s",\n  "simulation_timeout_seconds": %s,\n  "ub_run_wallclock_seconds": %s,\n  "case_total_wallclock_seconds": %s,\n  "start_time": "%s",\n  "end_time": "%s"\n}\n' \
        "$case_id" "$status" "$return_code" "$THREADS" "$DEPENDENCY_VISIBILITY_DELAY" "$SIM_TIMEOUT_SECONDS" \
        "${run_wallclock_seconds:-null}" "$total_wallclock_seconds" "$start_iso" "$end_iso" > "$status_file"
    echo "[$status] $case_id ub_run_wallclock=${run_wallclock_seconds:-unknown}s case_total_wallclock=${total_wallclock_seconds}s return_code=$return_code"
done

echo "UB matrix run finished. Results: $RESULT_ROOT"
