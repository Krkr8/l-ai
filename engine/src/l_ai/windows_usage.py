"""How Windows tells what L-Ai uses: the same numbers the Task Manager shows, without special rights."""

import sys

if sys.platform == "win32":
    import ctypes
    import re
    import time
    from ctypes import wintypes

    from .usage import Look, family

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _pdh = ctypes.WinDLL("pdh")

    # --- processes

    class _Process(ctypes.Structure):
        _fields_ = (
            ("size", wintypes.DWORD), ("a", wintypes.DWORD), ("id", wintypes.DWORD), ("b", ctypes.c_size_t),
            ("c", wintypes.DWORD), ("d", wintypes.DWORD), ("parent", wintypes.DWORD), ("e", wintypes.LONG),
            ("f", wintypes.DWORD), ("name", wintypes.WCHAR * 260),
        )  # fmt: skip

    class _Memory(ctypes.Structure):
        _fields_ = (
            ("size", wintypes.DWORD), ("faults", wintypes.DWORD), ("most", ctypes.c_size_t),
            ("working", ctypes.c_size_t), ("a", ctypes.c_size_t), ("b", ctypes.c_size_t), ("c", ctypes.c_size_t),
            ("d", ctypes.c_size_t), ("e", ctypes.c_size_t), ("f", ctypes.c_size_t), ("private", ctypes.c_size_t),
            ("private_working", ctypes.c_size_t), ("shared", ctypes.c_uint64),
        )  # fmt: skip

    OLDER = _Memory.private_working.offset  # the size before Windows could tell the last two
    MODEL = "llama-server.exe"  # its memory is mostly the model's file, which Windows counts as shared

    _kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    _kernel32.Process32FirstW.argtypes = _kernel32.Process32NextW.argtypes = (
        wintypes.HANDLE, ctypes.POINTER(_Process)
    )  # fmt: skip
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _kernel32.GetProcessTimes.argtypes = (wintypes.HANDLE, *[ctypes.POINTER(ctypes.c_uint64)] * 4)
    _kernel32.K32GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(_Memory), wintypes.DWORD)

    def _processes() -> list[tuple[int, int, str]]:
        """All of them: number, number of the parent, name."""
        found: list[tuple[int, int, str]] = []
        picture = _kernel32.CreateToolhelp32Snapshot(2, 0)
        if picture in (None, wintypes.HANDLE(-1).value):
            return found
        try:
            one = _Process(size=ctypes.sizeof(_Process))
            more = _kernel32.Process32FirstW(picture, ctypes.byref(one))
            while more:
                found.append((one.id, one.parent, one.name))
                more = _kernel32.Process32NextW(picture, ctypes.byref(one))
        finally:
            _kernel32.CloseHandle(picture)
        return found

    def _ask(process: int) -> tuple[int, _Memory] | None:
        """When it started, and its memory."""
        handle = _kernel32.OpenProcess(0x1000, False, process)  # may ask for a little about it
        if not handle:
            return None
        try:
            born, *others = (ctypes.c_uint64() for _ in range(4))
            memory = _Memory()
            if not _kernel32.GetProcessTimes(handle, ctypes.byref(born), *map(ctypes.byref, others)):
                return None
            for size in (ctypes.sizeof(_Memory), OLDER):
                memory.size = size
                if _kernel32.K32GetProcessMemoryInfo(handle, ctypes.byref(memory), size):
                    return born.value, memory
            return None
        finally:
            _kernel32.CloseHandle(handle)

    def _ours(root: int) -> dict[int, int]:
        """Our processes, with the bytes of memory each takes."""
        every = _processes()
        names = {one: name for one, _, name in every}
        about = {one: said for one in family(root, ((a, b) for a, b, _ in every)) if (said := _ask(one))}
        # Windows gives numbers out again: whoever is older than its parent has that number from somebody else.
        true = [
            (one, parent) for one, parent, _ in every
            if one in about and parent in about and about[parent][0] <= about[one][0]
        ]  # fmt: skip
        found = {}
        for one in family(root, true) & about.keys():
            memory = about[one][1]
            whole = names.get(one, "").lower() == MODEL
            found[one] = memory.working if whole else memory.private_working or min(memory.working, memory.private)
        return found

    # --- graphics cards

    class _Value(ctypes.Structure):
        _fields_ = (("name", wintypes.LPWSTR), ("status", wintypes.DWORD), ("value", ctypes.c_double))

    AS_NUMBER = 0x200 | 0x8000  # not cut at 100 percent
    MORE = 0x800007D2
    _pdh.PdhOpenQueryW.argtypes = (wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE))
    _pdh.PdhAddEnglishCounterW.argtypes = (
        wintypes.HANDLE, wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)
    )  # fmt: skip
    _pdh.PdhCollectQueryData.argtypes = _pdh.PdhCloseQuery.argtypes = (wintypes.HANDLE,)
    _pdh.PdhGetFormattedCounterArrayW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    )  # fmt: skip
    for _name in ("PdhOpenQueryW", "PdhAddEnglishCounterW", "PdhCollectQueryData", "PdhGetFormattedCounterArrayW"):
        getattr(_pdh, _name).restype = wintypes.DWORD

    def _values(counter: wintypes.HANDLE) -> list[tuple[str, float]] | None:
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        for _ in range(3):  # there can be more of them a moment later
            room = ctypes.create_string_buffer(size.value) if size.value else None
            said = _pdh.PdhGetFormattedCounterArrayW(counter, AS_NUMBER, ctypes.byref(size), ctypes.byref(count), room)
            if said == 0 and room is not None:
                values = ctypes.cast(room, ctypes.POINTER(_Value))
                return [(one.name, one.value) for one in values[: count.value] if one.status in (0, 1)]
            if said != MORE:
                return None
        return None

    def taken() -> int:
        """Bytes of a card's own memory that all programs together hold now, on the card where that is most."""
        query, counter = wintypes.HANDLE(), wintypes.HANDLE()
        if _pdh.PdhOpenQueryW(None, 0, ctypes.byref(query)) != 0:
            return 0
        try:
            path = r"\GPU Adapter Memory(*)\Dedicated Usage"
            if _pdh.PdhAddEnglishCounterW(query, path, 0, ctypes.byref(counter)) != 0:
                return 0
            if _pdh.PdhCollectQueryData(query) != 0:
                return 0
            return int(max((value for _, value in _values(counter) or []), default=0))
        finally:
            _pdh.PdhCloseQuery(query)

    class _Counters:
        """Stays open, because the work of a card is told between two looks."""

        def __init__(self) -> None:
            self.query = wintypes.HANDLE()
            self.memory, self.work = wintypes.HANDLE(), wintypes.HANDLE()
            self.there = _pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.query)) == 0 and all(
                _pdh.PdhAddEnglishCounterW(self.query, path, 0, ctypes.byref(counter)) == 0
                for path, counter in (
                    (r"\GPU Process Memory(*)\Dedicated Usage", self.memory),
                    (r"\GPU Engine(*)\Utilization Percentage", self.work),
                )
            )

        def look(self, ours: set[int]) -> tuple[int | None, float | None]:
            if not self.there or _pdh.PdhCollectQueryData(self.query) != 0:
                return None, None
            memory, work = _values(self.memory), _values(self.work)
            size = sum(int(value) for name, value in memory if _whose(name) in ours) if memory is not None else None
            if work is None:
                return size, None
            parts: dict[str, float] = {}
            for name, value in work:
                process, _, part = name.partition("_luid_")
                if _whose(process) in ours:
                    parts[part] = parts.get(part, 0.0) + value
            return size, max(parts.values(), default=0.0)

    def _whose(name: str) -> int:
        found = re.match(r"pid_(\d+)", name)
        return int(found[1]) if found else -1

    _counters: _Counters | None = None

    def look(root: int) -> Look:
        global _counters
        _counters = _counters or _Counters()
        ours = _ours(root)
        size, percent = _counters.look(set(ours))
        return Look(time.monotonic(), sum(ours.values()), size, load=percent)
