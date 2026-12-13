"""Supervise Git Bash and its descendants in a private Windows Job Object."""

import ctypes as ct
from ctypes import wintypes as wt
from enum import Enum
import os
import signal
import subprocess
import time


class StopSignal(Enum):
    SIGINT = 2
    SIGKILL = 9
    SIGTERM = 15


def parse_signal(value):
    name = value.upper()
    if not name.startswith("SIG"):
        name = "SIG" + name
    try:
        return StopSignal(int(value)) if value.isdecimal() else StopSignal[name]
    except (KeyError, ValueError):
        raise ValueError("Windows supports TERM, INT and KILL") from None


# Win32 structures from winnt.h. Pointer-sized fields must stay 64-bit on x64.
class BasicLimits(ct.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ct.c_int64),
        ("PerJobUserTimeLimit", ct.c_int64),
        ("LimitFlags", wt.DWORD),
        ("MinimumWorkingSetSize", ct.c_size_t),
        ("MaximumWorkingSetSize", ct.c_size_t),
        ("ActiveProcessLimit", wt.DWORD),
        ("Affinity", ct.c_size_t),
        ("PriorityClass", wt.DWORD),
        ("SchedulingClass", wt.DWORD),
    ]


class ExtendedLimits(ct.Structure):
    _fields_ = [
        ("BasicLimitInformation", BasicLimits),
        ("IoInfo", ct.c_uint64 * 6),
        ("ProcessMemoryLimit", ct.c_size_t),
        ("JobMemoryLimit", ct.c_size_t),
        ("PeakProcessMemoryUsed", ct.c_size_t),
        ("PeakJobMemoryUsed", ct.c_size_t),
    ]


class Accounting(ct.Structure):
    _fields_ = [
        ("Times", ct.c_int64 * 4),
        ("TotalPageFaultCount", wt.DWORD),
        ("TotalProcesses", wt.DWORD),
        ("ActiveProcesses", wt.DWORD),
        ("TotalTerminatedProcesses", wt.DWORD),
    ]


kernel = ct.WinDLL("kernel32", use_last_error=True)
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
PROCESS_SET_QUOTA = 0x0100
PROCESS_TERMINATE = 0x0001


def checked(result, function, arguments):
    if not result:
        raise ct.WinError(ct.get_last_error())
    return result


def api(name, result_type, *args):
    func = getattr(kernel, name)
    func.argtypes = args
    func.restype = result_type
    func.errcheck = checked
    return func


create_job = api("CreateJobObjectW", wt.HANDLE, wt.LPVOID, wt.LPCWSTR)
set_info = api("SetInformationJobObject", wt.BOOL, wt.HANDLE, ct.c_int, wt.LPVOID, wt.DWORD)
query_info = api("QueryInformationJobObject", wt.BOOL, wt.HANDLE, ct.c_int, wt.LPVOID,
                 wt.DWORD, wt.LPDWORD)
open_process = api("OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
assign = api("AssignProcessToJobObject", wt.BOOL, wt.HANDLE, wt.HANDLE)
terminate = api("TerminateJobObject", wt.BOOL, wt.HANDLE, wt.UINT)
close = api("CloseHandle", wt.BOOL, wt.HANDLE)


def stop(job, process, sig, grace):
    if sig != StopSignal.SIGKILL:
        try:
            process.send_signal(signal.CTRL_BREAK_EVENT)
        except OSError:
            # Headless Windows services may have no shared console.
            pass
        else:
            deadline = time.monotonic() + grace
            info = Accounting()
            while not grace or time.monotonic() < deadline:
                query_info(job, JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION, ct.byref(info),
                           ct.sizeof(info), None)
                if info.ActiveProcesses == 0:
                    return
                time.sleep(0.1)
    terminate(job, 124)


def run(script, limit, sig, grace):
    job = create_job(None, None)
    process = None
    assigned = False
    try:
        limits = ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        set_info(job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ct.byref(limits), ct.sizeof(limits))

        # Bash waits for a newline. No user command can start before job assignment.
        command = ['IFS= read -r _ || exit 1; source "$0"', script.replace("\\", "/")]
        process = subprocess.Popen(
            [os.environ["RBC_BASH"], "-c", *command], stdin=subprocess.PIPE,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        with process.stdin:
            handle = open_process(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, process.pid)
            try:
                assign(job, handle)
                assigned = True
            finally:
                close(handle)
            process.stdin.write(b"\n")
        try:
            return process.wait(timeout=limit or None), False
        except subprocess.TimeoutExpired:
            stop(job, process, sig, grace)
            return 124, True
    finally:
        # Also clean up on cancellation, or if the launcher exited before its children.
        close(job)
        if process is not None:
            if not assigned and process.poll() is None:
                process.kill()  # Assignment itself may have failed.
            process.wait()
