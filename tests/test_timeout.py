"""Exercise the same entry point as the composite action, without a GitHub runner."""

import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import unittest


ENTRY = Path(__file__).resolve().parents[1] / "run.sh"
WINDOWS = os.name == "nt"


class TimeoutTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.output = self.root / "outputs"
        self.output.touch()
        self.temp = self.root / "runner temp"
        self.temp.mkdir()

    def start(self, command, **inputs):
        env = dict(os.environ, GITHUB_OUTPUT=str(self.output), RUNNER_TEMP=str(self.temp))
        if WINDOWS:
            env["RUNNER_OS"] = "Windows"
        options = dict(timelimit="1m", signal="TERM", kill_after="0.2s",
                       quiet="true", working_directory="", command=command)
        options.update(inputs)
        env.update({"INPUT_" + k.upper(): v for k, v in options.items()})
        return subprocess.Popen(
            [env.get("RBC_BASH", "bash"), ENTRY.as_posix()], cwd=self.root, env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )

    def finish(self, process, status, timed_out=False, valid=True):
        try:
            stdout, stderr = process.communicate(timeout=6)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            self.fail("timer did not stop the process group")
        self.assertEqual(process.returncode, status, stderr)
        self.assertEqual(list(self.temp.iterdir()), [])
        lines = self.output.read_text().splitlines()
        if valid:
            expected = {"exit_code": str(124 if timed_out else status),
                        "timed_out": str(timed_out).lower()}
            self.assertEqual(dict(line.split("=", 1) for line in lines), expected)
        else:
            self.assertEqual(lines, [])
        return stdout, stderr

    def test_multiline_command_and_directory(self):
        folder = self.root / "a folder's name"
        folder.mkdir()
        p = self.start('n=6\necho "$((n + 1))" | tee result', working_directory=folder.name)
        self.assertEqual(self.finish(p, 0), ("7\n", ""))
        self.assertEqual((folder / "result").read_text(), "7\n")

    def test_nonzero_exit(self):
        self.finish(self.start("exit 7"), 7)

    def test_windows_newlines(self):
        result = self.finish(self.start('v=42\r\necho "$v"\r\n'), 0)
        self.assertEqual(result, ("42\n", ""))

    def test_exit_124_is_a_failure(self):
        self.finish(self.start("exit 124"), 124)

    def test_pipefail(self):
        self.finish(self.start("false | true\nexit 0"), 1)

    @unittest.skipIf(WINDOWS, "POSIX signal exit status")
    def test_signal_exit_is_a_failure(self):
        self.finish(self.start('kill -TERM "$$"'), 128 + signal.SIGTERM)

    def test_timeout(self):
        self.finish(self.start("sleep 30", timelimit="0.25s"), 0, timed_out=True)

    @unittest.skipIf(WINDOWS, "SIGUSR1 is POSIX only")
    def test_custom_signal(self):
        command = """trap 'touch received; exit 0' USR1
while :; do sleep .05; done"""
        self.finish(self.start(command, timelimit=".5", signal="SIGUSR1", kill_after="1s"),
                    0, timed_out=True)
        self.assertTrue((self.root / "received").exists())

    def test_kill_after_also_cleans_up_children(self):
        # The parent exits on TERM while the child ignores it and inherits the pipes.
        command = """(trap '' TERM; sleep 30) &
wait"""
        self.finish(self.start(command, timelimit=".3s"), 0, timed_out=True)

    @unittest.skipIf(WINDOWS, "Windows process termination does not send SIGTERM")
    def test_cancellation_is_a_failure(self):
        process = self.start('echo "$$" > ready; exec sleep 30')
        ready = self.root / "ready"
        for _ in range(200):
            if ready.exists() and ready.stat().st_size:
                break
            time.sleep(.01)
        process.terminate()
        self.finish(process, 128 + signal.SIGTERM, valid=False)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(ready.read_text()), 0)

    def test_invalid_inputs(self):
        for params in ({"timelimit": "-2s"}, {"kill_after": "soon"}, {"signal": "BAD"}):
            with self.subTest(params=params):
                self.finish(self.start("touch started", **params), 1, valid=False)
                self.assertFalse((self.root / "started").exists())
