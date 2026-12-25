#!/usr/bin/env python3
"""Run a command with a memory limit: python capped.py <MB> <command> [args...]

For a test run on code that was broken on purpose. A break can turn a loop into one that never ends and fills a list the
whole time: on 2026-12-25 one took 4.5 GB in half a minute, and Claude Code stopped every kitchen on the PC to free memory.
Past the limit Python raises MemoryError, so the run ends red by itself.

- Windows: the command and all it starts share the limit, and whatever still runs when the command ends is stopped (a job
  object).
- Linux and macOS: each process gets the limit for itself (RLIMIT_AS).

Exit code: the command's own; 2 when the arguments are wrong or no limit could be set, and then nothing was started.
"""
import subprocess
import sys

MB = 2**20

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    JOB_MEMORY, KILL_ON_CLOSE, EXTENDED_LIMITS = 0x200, 0x2000, 9  # winnt.h

    class BasicLimits(ctypes.Structure):
        _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                    ("min_working_set", ctypes.c_size_t), ("max_working_set", ctypes.c_size_t),
                    ("active_processes", wintypes.DWORD), ("affinity", ctypes.c_size_t),
                    ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("basic", BasicLimits), ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t),
                    ("job_memory", ctypes.c_size_t), ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

    def set_limit(megabytes: int) -> str:
        """Put this process, and with it all it starts, under the limit. Returns why that failed, or ''.
        The job's handle stays open on purpose: it closes when this process ends, which stops what is left."""
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        limits = ExtendedLimits(basic=BasicLimits(flags=JOB_MEMORY | KILL_ON_CLOSE), job_memory=megabytes * MB)
        job = kernel.CreateJobObjectW(None, None)
        done = (job
                and kernel.SetInformationJobObject(job, EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits))
                and kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()))
        return "" if done else f"Windows error {ctypes.get_last_error()}"
else:
    import resource

    def set_limit(megabytes: int) -> str:
        """Put this process, and each one it starts, under the limit. Returns why that failed, or ''."""
        try:
            resource.setrlimit(resource.RLIMIT_AS, (megabytes * MB, megabytes * MB))
        except (OSError, ValueError) as error:
            return str(error)
        return ""


def main(args: list[str]) -> int:
    if len(args) < 2 or not args[0].isdecimal() or int(args[0]) == 0:
        print("usage: python capped.py <MB, a whole number above 0> <command> [args...]", file=sys.stderr)
        return 2
    problem = set_limit(int(args[0]))
    if problem:
        print(f"capped: no memory limit could be set ({problem}), so nothing was started", file=sys.stderr)
        return 2
    try:
        return subprocess.run(args[1:]).returncode
    except OSError as error:
        print(f"capped: {args[1]} couldn't be started ({error})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
