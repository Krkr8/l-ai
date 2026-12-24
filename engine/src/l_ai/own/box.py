"""Runs a small Python program that a model wrote, where it can break nothing.

The program runs in WebAssembly, in a process of its own. It has no network, no files but Python's own ones, which it
can't change, no other programs, little memory and little time. Only what it prints comes back.

Used as `python -m l_ai.own.box <folder of Python> <seconds>`, with the program on standard input.
"""

import hashlib
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

MEMORY = 256 * 1024 * 1024
MOST = 20_000  # letters that may be printed
VERSION = "3.14"


def main() -> int:
    from wasmtime import Config, Engine, ExitTrap, Linker, Module, Store, Trap, WasiConfig, WasmtimeError

    home, seconds = Path(sys.argv[1]), float(sys.argv[2])
    program = sys.stdin.buffer.read().decode("utf-8", "replace")
    config = Config()
    config.epoch_interruption = True
    engine = Engine(config)
    module = _module(home, engine, Module)
    out = bytearray()
    why = ""

    def printed(data: bytes) -> int:
        nonlocal why
        room = MOST * 4 - len(out)
        out.extend(data[: max(0, room)])
        if len(data) > room and not why:
            why = "too_much"
            engine.increment_epoch()
        return len(data)

    wasi = WasiConfig()
    wasi.argv = ["python", "-I", "-B", "-c", program]
    wasi.env = [("PYTHONHOME", "/"), ("PYTHONDONTWRITEBYTECODE", "1")]
    wasi.preopen_dir(str(home / "lib"), "/lib", False)
    wasi.stdout_custom = printed
    wasi.stderr_custom = printed
    store = Store(engine)
    store.set_limits(memory_size=MEMORY)
    store.set_wasi(wasi)
    store.set_epoch_deadline(1)
    linker = Linker(engine)
    linker.define_wasi()
    late = threading.Timer(seconds, engine.increment_epoch)
    late.daemon = True
    code = 0
    try:
        instance = linker.instantiate(store, module)
        late.start()
        start: Any = instance.exports(store)["_start"]
        start(store)
    except ExitTrap as ended:
        code = ended.code
    except (Trap, WasmtimeError) as error:
        why = why or ("too_long" if "interrupt" in str(error).lower() else "ended")
        code = 1
    text = out.decode("utf-8", "replace")
    sys.stdout.buffer.write(json.dumps({"text": text[:MOST], "code": code, "why": why}).encode())
    sys.stdout.flush()
    os._exit(0)  # nothing that still runs in there is waited for


def _module(home: Path, engine: Any, make: Any) -> Any:
    """Getting it ready takes some seconds, so the result is kept beside it."""
    from importlib.metadata import version

    source = home / "python.wasm"
    mark = hashlib.sha256(f"{version('wasmtime')} {source.stat().st_size}".encode()).hexdigest()[:12]
    ready = home / f"python-{mark}.ready"
    try:
        return make.deserialize_file(engine, str(ready))
    except Exception:  # not there yet, or from another version or processor
        module = make.from_file(engine, str(source))
        unfinished = home / f"{ready.name}.{os.getpid()}.part"
        try:
            unfinished.write_bytes(module.serialize())
            unfinished.replace(ready)
        except OSError:
            unfinished.unlink(missing_ok=True)
        return module


if __name__ == "__main__":
    sys.exit(main())
