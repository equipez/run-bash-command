"""Time a Bash script and report the result to GitHub Actions."""

import math
import os
import re
import signal
import subprocess
import sys
import tempfile
import time


def duration(value):
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]*)?|\.[0-9]+)([smhd]?)", value)
    if not match:
        raise ValueError(f"Invalid duration: {value!r}")
    units = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
    seconds = float(match[1]) * units[match[2]]
    if not math.isfinite(seconds):
        raise ValueError(f"Invalid duration: {value!r}")
    return seconds


def parse_signal(value):
    name = value.upper()
    if not name.startswith("SIG"):
        name = "SIG" + name
    try:
        return signal.Signals(int(value)) if value.isdecimal() else signal.Signals[name]
    except (KeyError, ValueError):
        raise ValueError(f"Invalid signal: {value!r}") from None


def stop_group(process, sig, grace):
    # Bash can exit before its children. Check the entire group during the grace period.
    try:
        os.killpg(process.pid, sig)
        if grace and sig != signal.SIGKILL:
            deadline = time.monotonic() + grace
            while True:
                process.poll()  # Reap the group leader if it has exited.
                os.killpg(process.pid, 0)  # Raises ProcessLookupError once the group is gone.
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    os.killpg(process.pid, signal.SIGKILL)
                    break
                time.sleep(min(0.1, remaining))
    except ProcessLookupError:
        pass
    process.wait()


def cancel(signum, _frame):
    # A job cancellation must never be mistaken for the action's own timeout.
    raise SystemExit(128 + signum)


def run_posix(script, limit, sig, grace):
    # The command and its children share a process group separate from the runner.
    process = subprocess.Popen(["bash", script], start_new_session=True)
    try:
        try:
            code = process.wait(timeout=limit or None)
            return (128 - code if code < 0 else code), False
        except subprocess.TimeoutExpired:
            stop_group(process, sig, grace)
            return 124, True
    except SystemExit:
        stop_group(process, signal.SIGKILL, 0)
        raise


def main():
    limit = duration(os.environ["INPUT_TIMELIMIT"])
    grace = duration(os.environ.get("INPUT_KILL_AFTER") or "30s")
    signal_name = os.environ.get("INPUT_SIGNAL") or "TERM"
    if os.name == "nt":
        # Isolated Python (-I) omits the action directory from the import path.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import windows_job

        sig = windows_job.parse_signal(signal_name)
        run = windows_job.run
        signal.signal(signal.SIGBREAK, cancel)
    else:
        sig = parse_signal(signal_name)
        run = run_posix
    quiet = os.environ.get("INPUT_QUIET", "").lower() in ("true", "1")
    if not quiet:
        print(f"run-bash-command: limit={limit:g}s, signal={sig.name}, kill-after={grace:g}s",
              file=sys.stderr)

    signal.signal(signal.SIGTERM, cancel)
    signal.signal(signal.SIGINT, cancel)
    # Preserve multiline Bash syntax and keep the command text off the command line.
    # Close the script before launching Bash. Windows locks open temporary files.
    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP") or None) as directory:
        script = os.path.join(directory, "command.sh")
        with open(script, "w", encoding="utf-8", newline="\n") as stream:
            stream.write("set -Eeuo pipefail\n")
            stream.write(os.environ["INPUT_COMMAND"].replace("\r\n", "\n") + "\n")
        code, timed_out = run(script, limit, sig, grace)

    if timed_out and not quiet:
        print("run-bash-command: time limit reached, treating as success", file=sys.stderr)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"timed_out={str(timed_out).lower()}", file=output)
            print(f"exit_code={code}", file=output)
    return 0 if timed_out else code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as error:
        sys.exit(str(error))
