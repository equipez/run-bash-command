# equipez/run-bash-command

Run Bash commands on Linux, macOS or Windows x64. For stress tests, reaching
the specified time limit counts as success. A command that fails before the
deadline still fails the step, including one that exits with code `124`.

## Usage

```yaml
- name: Run a stress test
  id: stress
  uses: equipez/run-bash-command@v3.1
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
  shell: bash
  run: echo "timed_out=$TIMED_OUT exit_code=$EXIT_CODE"
```

## Requirements

Use Bash and Python 3.8 or later. On Linux and macOS the timer uses `python3`.
On Windows x64 use Git for Windows Bash and native Windows `python` on `PATH`.
The `command` input is always a Bash script, even on `windows-latest`.

## Upgrading from v2

The timer uses only the Python standard library. It works without `timeout`,
`gtimeout`, Homebrew or a coreutils download. Remove the deprecated
`install-coreutils` input from your workflows.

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
| `kill-after` | `30s` | Grace period before forcibly stopping remaining processes. Zero disables escalation. |
| `quiet` | `false` | Suppress timer messages. Command output still appears in the log. |
| `install-coreutils` | Ignored | Deprecated compatibility input. |

Durations accept decimal numbers in seconds or a suffix of `s`, `m`, `h` or `d`.
Examples include `300`, `0.5s`, `45m` and `2h`.

## Timing and cancellation

On Linux and macOS, the timer signals the Bash process group at the deadline.
A process that starts a separate session can escape the group.

On Windows, the timer puts Git Bash and its descendants in a Windows Job Object.
`TERM` and `INT` request Ctrl+Break. If the command shares no console with
the timer, delivery may fail and the timer stops the job immediately. Otherwise
the timer allows the configured grace period. `KILL` stops the job immediately.
The corresponding numbers (`15`, `2`, `9`) and names with a `SIG` prefix also work.
When the timer exits, Windows closes the job and stops any remaining children,
even after a successful command.

Allow enough time in the job for setup, the command, the grace period and cleanup.
For example, with a six-hour job limit and one hour of setup, a `320m` command
cannot reach its deadline. GitHub cancellation and job expiration do not count
as successful action timeouts.

## Tests

On Linux or macOS, run

```bash
python3 -B -m unittest discover -s tests -v
```

On GitHub, run **Actions → Test Bash on Windows → Run workflow** to exercise
the action on `windows-latest`. This also checks that a timed-out command
leaves no native Windows child running.

## License

See [LICENCE.txt](LICENCE.txt).
