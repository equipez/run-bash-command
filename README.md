# equipez/run-bash-command

Run Bash commands on Linux or macOS. For stress tests, reaching the specified
time limit counts as success. A command that fails before the deadline still
fails the step, including one that exits with code `124`.

## Usage

```yaml
- name: Run a stress test
  id: stress
  uses: equipez/run-bash-command@v3
  with:
    timelimit: 30m
    working-directory: tests
    command: |
      echo "Starting in $PWD"
      ./stress-test --big

- name: Report the result
  if: always()
  env:
    TIMED_OUT: ${{ steps.stress.outputs.timed_out }}
    EXIT_CODE: ${{ steps.stress.outputs.exit_code }}
  run: echo "timed_out=$TIMED_OUT exit_code=$EXIT_CODE"
```

## Upgrading from v2

Version 3 requires Bash and Python 3.8 or later. The timer uses only the Python
standard library. It works without `timeout`, `gtimeout`, Homebrew or a coreutils
download. Remove the deprecated `install-coreutils` input from your workflows.

Version 3 tracks whether the deadline elapsed separately from the command's exit
status. It also recognizes a timeout when stopping the command requires `SIGKILL`.

| What happened | Step result | `timed_out` | `exit_code` |
|---|---|---|---|
| Command completed successfully | Success | `false` | `0` |
| Command failed before the deadline | Failure | `false` | Command's exit status |
| Command exited on its own with code 124 | Failure | `false` | `124` |
| Action reached its time limit | Success | `true` | `124` |

## Inputs

| Name | Default | Description |
|---|---|---|
| `command` | Required | One or more lines of Bash, run with `set -Eeuo pipefail`. |
| `timelimit` | Required | Duration before sending the initial signal. Zero disables the timer. |
| `working-directory` | Workspace | Directory in which to run the script. It must already exist. |
| `signal` | `TERM` | Initial signal, given by name or number, for example `INT` or `15`. |
| `kill-after` | `30s` | Grace period before sending `SIGKILL` to remaining group members. Zero disables escalation. |
| `quiet` | `false` | Suppress timer messages. Command output still appears in the log. |
| `install-coreutils` | Ignored | Deprecated compatibility input. |

Durations accept decimal numbers in seconds or a suffix of `s`, `m`, `h` or `d`.
Examples include `300`, `0.5s`, `45m` and `2h`.

## Timing and cancellation

The timer starts when Bash launches. The script runs in its own process group.
At the deadline the timer signals that group, including children that remain in it.
A process that starts a separate session can escape the group.

Allow enough time in the job for setup, the command, the grace period and cleanup.
For example, with a six-hour job limit and one hour of setup, a `320m` command
cannot reach its deadline. GitHub cancellation and job expiration do not count
as successful action timeouts.

## Local tests

```bash
python3 -B -m unittest discover -s tests -v
```

## License

See [LICENCE.txt](LICENCE.txt).
