"""Downloads wasm-bindgen, which `build-phone.mjs` needs: `python scripts/fetch-bindgen.py FOLDER`."""

import hashlib
import io
import platform
import sys
import tarfile
import urllib.request

VERSION = "0.2.130"  # the same as in link/Cargo.lock
FILES = {
    ("Linux", "x86_64"): (
        "x86_64-unknown-linux-musl", "9687f3bb551b9f66f37ed32a40d7913a00f7962db653054e56857bc306c3227f"
    ),
    ("Darwin", "arm64"): (
        "aarch64-apple-darwin", "b90ddb9357f584b1af897d58ad77e4cce2b48fc17e2a967bc249a87f72809444"
    ),
}  # fmt: skip

system, expected = FILES[platform.system(), platform.machine()]
name = f"wasm-bindgen-{VERSION}-{system}"
place = f"https://github.com/wasm-bindgen/wasm-bindgen/releases/download/{VERSION}/{name}.tar.gz"
with urllib.request.urlopen(place, timeout=120) as answer:
    content = answer.read()
if hashlib.sha256(content).hexdigest() != expected:
    sys.exit("This isn't the expected file.")
with tarfile.open(fileobj=io.BytesIO(content)) as packed:
    for one in packed.getmembers():
        one.name = one.name.removeprefix(name).lstrip("/")
        if one.isfile():
            packed.extract(one, sys.argv[1], filter="data")
