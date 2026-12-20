"""A desktop of its own for tests on Linux: a hidden Wayland session with real windows, keys and screenshots.

Run the script that uses it with `dbus-run-session -- python3 script.py`, so that it never meets the session of the
person at the computer. It needs mutter (part of GNOME), PyGObject and GStreamer's PipeWire plugin.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gst  # noqa: E402

KEYS = {"alt": 0xFFE9, "ctrl": 0xFFE3, "shift": 0xFFE1, "super": 0xFFEB, "F4": 0xFFC1, "Return": 0xFF0D,
        "Escape": 0xFF1B, "Tab": 0xFF09, "space": 0x20}  # fmt: skip


class Session:
    def __init__(self, size: str = "1280x860") -> None:
        assert "L_AI_OUTSIDE_BUS" not in os.environ
        self.home = Path(tempfile.mkdtemp(prefix="l-ai-session-"))
        self.env = {
            **os.environ,
            "GSETTINGS_BACKEND": "memory",  # never write to the settings of the person at the computer
            "WAYLAND_DISPLAY": "l-ai-test",
            "XDG_CONFIG_HOME": str(self.home / "config"),
            "XDG_DATA_HOME": str(self.home / "data"),
            "XDG_CACHE_HOME": str(self.home / "cache"),
            "GDK_BACKEND": "wayland",
        }
        self.env.pop("DISPLAY", None)
        self.log = open(self.home / "mutter.log", "w")  # noqa: SIM115
        self.mutter = subprocess.Popen(
            ["mutter", "--headless", "--wayland", "--no-x11", "--wayland-display", "l-ai-test", "--virtual-monitor", size],
            env=self.env, stdout=self.log, stderr=self.log,
        )  # fmt: skip
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.remote = self._call("RemoteDesktop", "/org/gnome/Mutter/RemoteDesktop", "", "CreateSession")[0]
        session_id = self.bus.call_sync(
            "org.gnome.Mutter.RemoteDesktop", self.remote, "org.freedesktop.DBus.Properties", "Get",
            GLib.Variant("(ss)", ("org.gnome.Mutter.RemoteDesktop.Session", "SessionId")), None, 0, 5000,
        ).unpack()[0]  # fmt: skip
        cast = self._call(
            "ScreenCast", "/org/gnome/Mutter/ScreenCast", "", "CreateSession",
            GLib.Variant("(a{sv})", ({"remote-desktop-session-id": GLib.Variant("s", session_id)},)),
        )[0]  # fmt: skip
        stream = self._call(
            "ScreenCast", cast, ".Session", "RecordMonitor",
            GLib.Variant("(sa{sv})", ("", {"cursor-mode": GLib.Variant("u", 0)})),
        )[0]  # fmt: skip
        self.stream = stream
        self.node = 0
        loop = GLib.MainLoop()

        def added(_c, _s, _p, _i, _n, parameters) -> None:
            self.node = parameters.unpack()[0]
            loop.quit()

        self.bus.signal_subscribe(
            None, "org.gnome.Mutter.ScreenCast.Stream", "PipeWireStreamAdded", stream, None, 0, added
        )
        self._call("RemoteDesktop", self.remote, ".Session", "Start")
        GLib.timeout_add_seconds(10, loop.quit)
        loop.run()
        Gst.init(None)

    def _call(self, api: str, path: str, part: str, method: str, values: GLib.Variant | None = None) -> tuple:
        name = f"org.gnome.Mutter.{api}"
        for _ in range(100):
            try:
                return self.bus.call_sync(name, path, name + part, method, values, None, 0, 5000).unpack()
            except GLib.Error as error:
                if "ServiceUnknown" not in error.message and "UnknownMethod" not in error.message:
                    raise
                time.sleep(0.1)
        raise TimeoutError(f"mutter doesn't offer {api}")

    def keys(self, *names: str) -> None:
        """Presses keys together, such as keys("alt", "F4")."""
        codes = [KEYS.get(name) or ord(name) for name in names]
        for down in (True, False):
            for code in codes if down else reversed(codes):
                self._call(
                    "RemoteDesktop",
                    self.remote,
                    ".Session",
                    "NotifyKeyboardKeysym",
                    GLib.Variant("(ub)", (code, down)),
                )
                time.sleep(0.02)

    def type(self, text: str) -> None:
        for letter in text:
            self.keys(letter)

    def click(self, x: float, y: float) -> None:
        """Moves the mouse there and clicks, in pixels of the screenshot."""
        where = GLib.Variant("(sdd)", (self.stream, float(x), float(y)))
        self._call("RemoteDesktop", self.remote, ".Session", "NotifyPointerMotionAbsolute", where)
        time.sleep(0.1)
        for down in (True, False):
            button = GLib.Variant("(ib)", (0x110, down))
            self._call("RemoteDesktop", self.remote, ".Session", "NotifyPointerButton", button)
            time.sleep(0.05)

    def screenshot(self, path: str) -> None:
        pipe = Gst.parse_launch(
            f"pipewiresrc path={self.node} num-buffers=1 always-copy=true keepalive-time=100 ! videoconvert ! pngenc ! filesink location={path}"
        )
        pipe.set_state(Gst.State.PLAYING)
        message = pipe.get_bus().timed_pop_filtered(8 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
        pipe.set_state(Gst.State.NULL)
        if message is None or message.type == Gst.MessageType.ERROR:
            raise RuntimeError(f"no screenshot: {message and message.parse_error()}")

    def end(self) -> None:
        self.mutter.terminate()
        self.mutter.wait(10)


if __name__ == "__main__":
    # Runs any command in a session of its own.
    session = Session()
    try:
        code = subprocess.run(sys.argv[1:], env=session.env).returncode
    finally:
        session.end()
    sys.exit(code)
