#!/usr/bin/env bash

set -euo pipefail

PACKAGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PACKAGE_ROOT="$(cd "$PACKAGE_DIR/../.." && pwd)"
NS3_ROOT="${NS3_ROOT:-$PACKAGE_ROOT}"
PYTHON_BIN="${PYTHON_BIN:-python3.12}"

usage() {
    printf 'Usage: %s CASE_ID\n' "${BASH_SOURCE[0]}"
    printf '       %s --verbose CASE_ID\n' "${BASH_SOURCE[0]}"
    printf '       %s --list\n' "${BASH_SOURCE[0]}"
    printf '       %s --check\n' "${BASH_SOURCE[0]}"
    printf '\n'
    printf 'Set NS3_ROOT when the simulator checkout is separate from this package.\n'
}

run_command() {
    printf 'Running:'
    printf ' %q' "$@"
    printf '\n'
    exec "$@"
}

if [[ "${1:-}" == "--list" ]]; then
    find "$PACKAGE_DIR/cases" -type f -name experiment-spec.md \
        -exec sh -c 'basename "$(dirname "$1")"' sh {} \; | sort
    exit 0
fi

if [[ "${1:-}" == "--check" ]]; then
    exec "$PYTHON_BIN" "$PACKAGE_DIR/verify_package.py"
fi

verbose=false
case_id=""
for argument in "$@"; do
    if [[ "$argument" == "--verbose" ]]; then
        verbose=true
    elif [[ -z "$case_id" ]]; then
        case_id="$argument"
    else
        usage >&2
        exit 2
    fi
done
if [[ -z "$case_id" ]]; then
    usage >&2
    exit 2
fi

case_file=""
while IFS= read -r candidate; do
    case_file="$candidate"
    break
done < <(find "$PACKAGE_DIR/cases" -type f -name experiment-spec.md \
    -path "*/$case_id/experiment-spec.md" -print)

if [[ -z "$case_file" ]]; then
    printf 'Unknown case id: %s\n' "$case_id" >&2
    printf 'Use --list to show available cases.\n' >&2
    exit 2
fi

case_dir="$(dirname "$case_file")"
if [[ ! -x "$NS3_ROOT/ns3" ]]; then
    printf 'ns-3 checkout not found: %s\n' "$NS3_ROOT" >&2
    printf 'Set NS3_ROOT to a checkout containing ns3 and a built ub-quick-example.\n' >&2
    exit 2
fi

# Use the package runner when this package lives inside the simulator checkout.
# It removes only this case's transient output before rerunning and refreshes
# parsed evidence, so repeated demo commands stay deterministic.
if [[ "$NS3_ROOT" == "$PACKAGE_ROOT" && -x "$PACKAGE_ROOT/.venv/bin/python" ]]; then
    runner_command=(
        "$PACKAGE_ROOT/.venv/bin/python" "$PACKAGE_DIR/generate_cases.py"
        --case-id "$case_id" --skip-generation --run
    )
    if [[ "$verbose" == true ]]; then
        runner_command+=(--verbose)
    fi
    run_command "${runner_command[@]}"
fi

case_path="$case_dir"
if [[ "$case_dir" == "$NS3_ROOT/"* ]]; then
    case_path="${case_dir#"$NS3_ROOT/"}"
fi

run_command "$PYTHON_BIN" "$NS3_ROOT/ns3" run --no-build \
    "scratch/ub-quick-example --case-path=$case_path"
