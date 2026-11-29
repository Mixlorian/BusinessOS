"""Contención de todo el árbol de Codex mediante un Job Object de Windows."""

import ctypes
import subprocess
from contextlib import contextmanager
from ctypes import wintypes

CREATE_SUSPENDED = 0x00000004
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9


class BasicLimits(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
        ("flags", wintypes.DWORD), ("min_working_set", ctypes.c_size_t),
        ("max_working_set", ctypes.c_size_t), ("active_processes", wintypes.DWORD),
        ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD),
        ("scheduling", wintypes.DWORD),
    ]


class ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("basic", BasicLimits), ("io_counters", ctypes.c_uint64 * 6),
        ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
        ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t),
    ]


def _bind(dll, name, result, *arguments):
    function = getattr(dll, name)
    function.restype = result
    function.argtypes = arguments
    return function


@contextmanager
def windows_job_process(args, **kwargs):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, dword, pointer = wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p
    create = _bind(kernel, "CreateJobObjectW", handle, pointer, wintypes.LPCWSTR)
    configure = _bind(kernel, "SetInformationJobObject", wintypes.BOOL,
                      handle, ctypes.c_int, pointer, dword)
    assign = _bind(kernel, "AssignProcessToJobObject", wintypes.BOOL, handle, handle)
    close = _bind(kernel, "CloseHandle", wintypes.BOOL, handle)
    resume = _bind(ctypes.WinDLL("ntdll"), "NtResumeProcess", ctypes.c_long, handle)
    job = create(None, None)
    if not job:
        raise ctypes.WinError()
    process = None
    assigned = False
    try:
        limits = ExtendedLimits()
        limits.basic.flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not configure(job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                         ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError()
        process = subprocess.Popen(args, creationflags=CREATE_SUSPENDED, **kwargs)
        # CPython conserva este handle después de cerrar el del hilo inicial.
        process_handle = int(process._handle)
        if not assign(job, process_handle):
            raise ctypes.WinError()
        assigned = True
        if resume(process_handle) != 0:
            raise OSError("Windows no pudo reanudar el proceso contenido")
        yield process
    finally:
        # El handle del Job no se hereda y el Job no permite breakaway.
        if not close(job):
            raise ctypes.WinError()
        if process is not None:
            if not assigned:
                process.kill()
            process.wait()
