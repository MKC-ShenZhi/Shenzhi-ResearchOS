"""Process ownership for the local fixture; no port-based killing or PID files.

Windows services belong to a kill-on-close Job Object. A gated, base-Python
launcher joins the job before it can spawn Python shims or Next descendants.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import signal
import subprocess
import sys


if os.name == 'nt':
    import ctypes
    from ctypes import wintypes

    class _BasicLimits(ctypes.Structure):
        _fields_ = [('process_time', ctypes.c_longlong), ('job_time', ctypes.c_longlong),
                    ('flags', wintypes.DWORD), ('min_working_set', ctypes.c_size_t),
                    ('max_working_set', ctypes.c_size_t), ('active_processes', wintypes.DWORD),
                    ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD), ('scheduling', wintypes.DWORD)]

    class _IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in
                    ('read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes')]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [('basic', _BasicLimits), ('io', _IoCounters),
                    ('process_memory', ctypes.c_size_t), ('job_memory', ctypes.c_size_t),
                    ('peak_process_memory', ctypes.c_size_t), ('peak_job_memory', ctypes.c_size_t)]

    _kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    for _name, _args, _result in [
        ('CreateJobObjectW', [ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
        ('SetInformationJobObject', [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
        ('AssignProcessToJobObject', [wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
        ('CloseHandle', [wintypes.HANDLE], wintypes.BOOL),
        ('CreateMutexW', [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
        ('OpenMutexW', [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
        ('ReleaseMutex', [wintypes.HANDLE], wintypes.BOOL),
        ('CreateEventW', [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
        ('OpenEventW', [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
        ('SetEvent', [wintypes.HANDLE], wintypes.BOOL),
        ('WaitForSingleObject', [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
    ]:
        getattr(_kernel, _name).argtypes = _args
        getattr(_kernel, _name).restype = _result

    def _checked(value):
        if not value:
            raise ctypes.WinError(ctypes.get_last_error())
        return value


class ServiceProcesses:
    def __init__(self):
        self.processes = []
        self.job = None

    def spawn(self, command, *, cwd, env, output):
        if os.name == 'nt':
            if self.job is None:
                self.job = _checked(_kernel.CreateJobObjectW(None, None))
                limits = _ExtendedLimits()
                limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                try:
                    _checked(_kernel.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
                except BaseException:
                    self.close()
                    raise
            # sys.executable can itself be a venv redirector. Use base Python
            # only for this stdlib launcher; execute the original command intact.
            process = subprocess.Popen(
                [sys._base_executable, str(Path(__file__).resolve()), '--child', *command],
                cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=output, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW)
            self.processes.append(process)
            try:
                _checked(_kernel.AssignProcessToJobObject(self.job, int(process._handle)))
                process.stdin.write(b'1')
                process.stdin.close()
            except BaseException:
                # Until the gate opens this launcher has no descendants.
                process.terminate()
                process.wait(timeout=10)
                raise
        else:
            process = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                       stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
            self.processes.append(process)
        return process

    def close(self):
        if self.job is not None:
            job, self.job = self.job, None
            _checked(_kernel.CloseHandle(job))  # Includes descendants of already-exited launchers.
        for process in reversed(self.processes):
            if os.name != 'nt':
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            try:
                process.wait(timeout=10)
            finally:
                if os.name != 'nt':
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
        self.processes.clear()


def _preview_name(root):
    key = hashlib.sha256(os.path.normcase(str(Path(root).resolve())).encode('utf-8')).hexdigest()[:24]
    return 'Local\\ShenzhiMessageBlocks-' + key


class PreviewControl:
    """Workspace-scoped Windows stop signal and single-preview ownership lock."""
    def __init__(self, root):
        if os.name != 'nt':
            raise RuntimeError('The stop shortcut currently supports Windows; use Ctrl+C on other systems.')
        name = _preview_name(root)
        self.owner = _checked(_kernel.CreateMutexW(None, True, name))
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            _kernel.CloseHandle(self.owner)
            raise RuntimeError('Mock preview is already running; run --stop or the Mock stop task first.')
        try:
            self.stop = _checked(_kernel.CreateEventW(None, True, False, name + '-stop'))
        except BaseException:
            _kernel.ReleaseMutex(self.owner)
            _kernel.CloseHandle(self.owner)
            raise

    def requested(self):
        return _kernel.WaitForSingleObject(self.stop, 0) == 0

    def wait(self, seconds):
        return _kernel.WaitForSingleObject(self.stop, int(seconds * 1000)) == 0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        _kernel.CloseHandle(self.stop)
        _kernel.ReleaseMutex(self.owner)
        _kernel.CloseHandle(self.owner)


def stop_preview(root, timeout=30):
    if os.name != 'nt':
        raise RuntimeError('The stop shortcut currently supports Windows; use Ctrl+C on other systems.')
    name = _preview_name(root)
    owner = _kernel.OpenMutexW(0x00100001, False, name)  # SYNCHRONIZE | MUTEX_MODIFY_STATE
    if not owner:
        if ctypes.get_last_error() == 2:
            return False
        _checked(owner)
    stop = None
    try:
        stop = _checked(_kernel.OpenEventW(2, False, name + '-stop'))
        _checked(_kernel.SetEvent(stop))
        result = _kernel.WaitForSingleObject(owner, int(timeout * 1000))
        if result not in (0, 0x80):  # Acquired, or abandoned after owner termination.
            raise RuntimeError('Mock did not finish stopping within the timeout; inspect its terminal/logs.')
        _checked(_kernel.ReleaseMutex(owner))
        return True
    finally:
        if stop:
            _kernel.CloseHandle(stop)
        _kernel.CloseHandle(owner)


if __name__ == '__main__':
    if len(sys.argv) < 3 or sys.argv[1] != '--child':
        raise SystemExit('Internal fixture launcher; use fixtures.py --serve or --stop.')
    if sys.stdin.buffer.read(1) != b'1':
        raise SystemExit(1)
    raise SystemExit(subprocess.call(sys.argv[2:], stdin=subprocess.DEVNULL))
