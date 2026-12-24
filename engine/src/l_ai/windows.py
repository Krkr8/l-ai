"""What only Windows has: protecting secrets with the person's account, and ending our children with us."""

import sys

if sys.platform == "win32":
    import ctypes
    import winreg
    from ctypes import wintypes
    from pathlib import Path
    from typing import Any

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _Blob(ctypes.Structure):
        _fields_ = (("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char)))

    _kernel32.LocalFree.argtypes = (ctypes.c_void_p,)

    class Account:
        """DPAPI: only this Windows account can open it again."""

        name = "windows"

        def seal(self, secret: bytes) -> bytes:
            return self._call(_crypt32.CryptProtectData, secret)

        def open(self, sealed: bytes) -> bytes:
            return self._call(_crypt32.CryptUnprotectData, sealed)

        def _call(self, function: Any, data: bytes) -> bytes:
            buffer = ctypes.create_string_buffer(data, len(data))
            source = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
            result = _Blob()
            if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                return ctypes.string_at(result.data, result.size)
            finally:
                _kernel32.LocalFree(result.data)

    class _Limits(ctypes.Structure):
        _fields_ = (
            ("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", wintypes.DWORD), ("c", ctypes.c_size_t),
            ("d", ctypes.c_size_t), ("e", wintypes.DWORD), ("f", ctypes.c_size_t), ("g", wintypes.DWORD),
            ("h", wintypes.DWORD), ("io", ctypes.c_uint64 * 6), ("i", ctypes.c_size_t), ("j", ctypes.c_size_t),
            ("k", ctypes.c_size_t), ("l", ctypes.c_size_t),
        )  # fmt: skip

    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    _kernel32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    _kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _job: int | None = None

    def end_with_us(pid: int) -> None:
        """Windows ends this process when the engine is gone, even after a crash, so the GPU is never left full."""
        global _job
        if _job is None:
            job = _kernel32.CreateJobObjectW(None, None)
            limits = _Limits(flags=0x2000)  # end everything in the job when its last handle closes
            if not job or not _kernel32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise ctypes.WinError(ctypes.get_last_error())
            _job = job
        process = _kernel32.OpenProcess(0x0101, False, pid)  # may end it, and set its limits
        if not process:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not _kernel32.AssignProcessToJobObject(_job, process):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            _kernel32.CloseHandle(process)

    class _Memory(ctypes.Structure):
        _fields_ = (
            ("length", wintypes.DWORD), ("load", wintypes.DWORD), ("total", ctypes.c_uint64),
            ("free", ctypes.c_uint64), ("a", ctypes.c_uint64), ("b", ctypes.c_uint64), ("c", ctypes.c_uint64),
            ("d", ctypes.c_uint64), ("e", ctypes.c_uint64),
        )  # fmt: skip

    def memory() -> tuple[int, int]:
        """Bytes of memory: all of it, and what is free."""
        found = _Memory(length=ctypes.sizeof(_Memory))
        _kernel32.GlobalMemoryStatusEx(ctypes.byref(found))
        return found.total, found.free

    DISPLAYS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"

    def processor() -> str:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            return str(winreg.QueryValueEx(key, "ProcessorNameString")[0])

    def cards() -> list[tuple[str, int]]:
        """The graphics cards: name and bytes of their own memory."""
        found = []
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, DISPLAYS) as displays:
            for number in range(32):
                try:
                    with winreg.OpenKey(displays, f"{number:04}") as display:
                        name = str(winreg.QueryValueEx(display, "DriverDesc")[0])
                        try:
                            size = int(winreg.QueryValueEx(display, "HardwareInformation.qwMemorySize")[0])
                        except (OSError, ValueError):
                            size = 0
                        found.append((name, size))
                except OSError:
                    continue
        return found

    class _Guid(ctypes.Structure):
        _fields_ = (("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8))

    FOLDERS = {  # as Windows names them
        "DOCUMENTS": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
        "DOWNLOAD": "374DE290-123F-4565-9164-39C4925E467B",
    }
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    _shell32.SHGetKnownFolderPath.argtypes = (
        ctypes.POINTER(_Guid), wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)
    )  # fmt: skip
    _ole32.CoTaskMemFree.argtypes = (ctypes.c_void_p,)

    def known_folder(kind: str) -> Path | None:
        """The folder where it really is: the person may have moved it, for example to another drive."""
        from uuid import UUID

        raw = UUID(FOLDERS[kind]).bytes_le
        guid = _Guid.from_buffer_copy(raw)
        found = ctypes.c_wchar_p()
        if _shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(found)) != 0:
            return None
        try:
            path = Path(found.value or "")
        finally:
            _ole32.CoTaskMemFree(found)
        return path if path.is_absolute() and path.is_dir() else None
