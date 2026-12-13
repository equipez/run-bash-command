#!/usr/bin/env bash
set -Eeuo pipefail

: "${INPUT_TIMELIMIT:?Missing input: timelimit}"
: "${INPUT_COMMAND:?Missing input: command}"

action_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ -n "${INPUT_WORKING_DIRECTORY:-}" ]]; then
    cd -- "$INPUT_WORKING_DIRECTORY"
fi

# Keep the timer in the foreground so runner cancellation reaches it directly.
exec python3 -I "$action_dir/timeout.py"
