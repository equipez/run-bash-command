#!/usr/bin/env bash
set -Eeuo pipefail

: "${INPUT_TIMELIMIT:?Missing input: timelimit}"
: "${INPUT_COMMAND:?Missing input: command}"

unset CDPATH
action_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ -n "${INPUT_WORKING_DIRECTORY:-}" ]]; then
    if [[ "${RUNNER_OS:-}" == Windows ]]; then
        INPUT_WORKING_DIRECTORY="$(cygpath -au -- "$INPUT_WORKING_DIRECTORY")"
    fi
    cd -- "$INPUT_WORKING_DIRECTORY"
fi

# Keep the timer in the foreground so runner cancellation reaches it directly.
if [[ "${RUNNER_OS:-}" == Windows ]]; then
    # Use this Git Bash executable, even when Windows' WSL shim is earlier on PATH.
    bash_exe="$(cygpath -am "$BASH")"
    export RBC_BASH="${bash_exe%.exe}.exe"
    export MSYS2_ENV_CONV_EXCL="INPUT_COMMAND;${MSYS2_ENV_CONV_EXCL:-}"
    exec python -I -B "$(cygpath -am "$action_dir/timeout.py")"
fi
exec python3 -I "$action_dir/timeout.py"
