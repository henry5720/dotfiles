"""Windows fixture 的無名稱 Job Object；先收進 job 才恢復子程序，避免 spawn 清理競態。"""
import ctypes
import subprocess
from ctypes import wintypes as w


class WindowsProcessJob:
    def __init__(self):
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        signatures = {
            "CreateJobObjectW": ([ctypes.c_void_p, w.LPCWSTR], w.HANDLE),
            "SetInformationJobObject": ([w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD], w.BOOL),
            "QueryInformationJobObject": ([w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p], w.BOOL),
            "AssignProcessToJobObject": ([w.HANDLE, w.HANDLE], w.BOOL),
            "TerminateJobObject": ([w.HANDLE, w.UINT], w.BOOL),
            "CloseHandle": ([w.HANDLE], w.BOOL),
            "CreateToolhelp32Snapshot": ([w.DWORD, w.DWORD], w.HANDLE),
            "OpenThread": ([w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            "ResumeThread": ([w.HANDLE], w.DWORD),
            "OpenProcess": ([w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            "WaitForSingleObject": ([w.HANDLE, w.DWORD], w.DWORD),
        }
        for name, (args, result) in signatures.items():
            fn = getattr(self.k, name)
            fn.argtypes, fn.restype = args, result

        class Basic(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong),
                        ("flags", w.DWORD), ("min_working", ctypes.c_size_t), ("max_working", ctypes.c_size_t),
                        ("active_limit", w.DWORD), ("affinity", ctypes.c_size_t),
                        ("priority", w.DWORD), ("scheduling", w.DWORD)]

        class Limits(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_ulonglong * 6),
                        ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                        ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

        self.handle = self.k.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = Limits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.k.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError(ctypes.get_last_error())
            self.k.CloseHandle(self.handle)
            raise error

    def popen(self, argv, **kwargs):
        flags = kwargs.pop("creationflags", 0) | 0x4  # CREATE_SUSPENDED
        proc = subprocess.Popen(argv, creationflags=flags, **kwargs)
        try:
            if not self.k.AssignProcessToJobObject(self.handle, w.HANDLE(int(proc._handle))):
                raise ctypes.WinError(ctypes.get_last_error())
            self._resume(proc.pid)
        except BaseException:
            proc.kill()
            proc.wait(timeout=10)
            raise
        return proc

    def _resume(self, pid):
        class Thread(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("tid", w.DWORD),
                        ("owner", w.DWORD), ("priority", w.LONG), ("delta", w.LONG), ("flags", w.DWORD)]

        for name in ("Thread32First", "Thread32Next"):
            fn = getattr(self.k, name)
            fn.argtypes, fn.restype = [w.HANDLE, ctypes.POINTER(Thread)], w.BOOL
        snapshot = self.k.CreateToolhelp32Snapshot(4, 0)  # TH32CS_SNAPTHREAD
        if snapshot == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        thread = Thread()
        thread.size = ctypes.sizeof(thread)
        try:
            found = self.k.Thread32First(snapshot, ctypes.byref(thread))
            while found:
                if thread.owner == pid:
                    handle = self.k.OpenThread(2, False, thread.tid)  # THREAD_SUSPEND_RESUME
                    if not handle:
                        raise ctypes.WinError(ctypes.get_last_error())
                    try:
                        if self.k.ResumeThread(handle) == 0xFFFFFFFF:
                            raise ctypes.WinError(ctypes.get_last_error())
                    finally:
                        self.k.CloseHandle(handle)
                    return
                found = self.k.Thread32Next(snapshot, ctypes.byref(thread))
            raise RuntimeError("Suspended process has no primary thread")
        finally:
            self.k.CloseHandle(snapshot)

    def watch(self, pid):
        handle = self.k.OpenProcess(0x100000 | 0x1000, False, pid)  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def wait_gone(self, handle, timeout_ms=10000):
        try:
            if self.k.WaitForSingleObject(handle, timeout_ms) != 0:
                raise RuntimeError("Owned child did not exit after launcher cancellation")
        finally:
            self.k.CloseHandle(handle)

    def terminate(self):
        if not self.k.TerminateJobObject(self.handle, 1):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        # JobObjectBasicProcessIdList；只看本 job，不查別人的 command line／CIM／服務。
        buffer = ctypes.create_string_buffer(65536)
        leftovers = []
        try:
            if not self.k.QueryInformationJobObject(self.handle, 3, buffer, len(buffer), None):
                raise ctypes.WinError(ctypes.get_last_error())
            count = ctypes.c_uint32.from_buffer(buffer, 4).value
            leftovers = list((ctypes.c_size_t * count).from_buffer(buffer, 8))
        finally:
            self.k.CloseHandle(self.handle)  # 即使查詢／測試失敗，仍清理所有 descendant。
        if leftovers:
            raise RuntimeError(f"Orphan processes required forced job cleanup: {leftovers}")
