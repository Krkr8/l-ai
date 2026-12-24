"""Takes one picture of the screen, after a yes on a card, so that a model can say what is on it."""

import io
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import NotThere

LARGEST_SIDE = 1600  # dots. Enough to read the text on it, and small enough for a model
PATIENCE = 60.0  # seconds for the question that the desktop itself may ask
NOT_ALLOWED = (  # desktops ask once and remember a no
    "The desktop didn't allow a picture of the screen. It asks the person only once. They can change it in the "
    "settings of their system, under privacy, at the screenshots."
)


def take() -> bytes:
    """A picture of the whole screen as PNG or JPEG."""
    from PIL import Image

    if sys.platform == "win32":
        from PIL import ImageGrab

        try:
            found = ImageGrab.grab(all_screens=False)
        except OSError as error:  # the computer is locked, or asks for a password
            raise NotThere("The screen can't be seen right now.") from error
    else:
        found = Image.open(io.BytesIO(_from_the_desktop()))
    return smaller(found)


def smaller(picture: "Image.Image") -> bytes:  # type: ignore[name-defined]  # noqa: F821
    picture = picture.convert("RGB")
    picture.thumbnail((LARGEST_SIDE, LARGEST_SIDE))
    out = io.BytesIO()
    picture.save(out, "PNG", optimize=True)
    if out.tell() > 2_000_000:  # a photo in the background
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=88)
    return out.getvalue()


def _from_the_desktop() -> bytes:
    """Linux: every desktop has a "portal" for this. It may ask the person too. It writes a file, which we remove."""
    from jeepney import DBusAddress, DBusErrorResponse, MatchRule, message_bus, new_method_call  # type: ignore[import-untyped]
    from jeepney.io.blocking import open_dbus_connection  # type: ignore[import-untyped]

    portal = DBusAddress(
        "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Desktop", "org.freedesktop.portal.Screenshot"
    )
    try:
        with open_dbus_connection() as bus:
            rule = MatchRule(type="signal", interface="org.freedesktop.portal.Request", member="Response")
            bus.send_and_get_reply(message_bus.AddMatch(rule), timeout=5)
            with bus.filter(rule, bufsize=8) as answers:
                options = {"interactive": ("b", False), "handle_token": ("s", "l_ai")}
                reply = bus.send_and_get_reply(
                    new_method_call(portal, "Screenshot", "sa{sv}", ("", options)), timeout=PATIENCE
                )
                if reply.header.message_type.name == "error":
                    raise DBusErrorResponse(reply)
                handle = reply.body[0]
                while True:
                    answer = bus.recv_until_filtered(answers, timeout=PATIENCE)
                    if any(value == handle for value in answer.header.fields.values()):
                        break
    except (OSError, KeyError, DBusErrorResponse) as error:  # no portal, no bus, or nobody answered
        raise NotThere("This desktop gives no picture of the screen to other programs.") from error
    code, results = answer.body
    if code != 0 or "uri" not in results:
        raise NotThere(NOT_ALLOWED)
    path = Path(unquote(urlsplit(results["uri"][1]).path))
    try:
        return path.read_bytes()
    except OSError as error:
        raise NotThere(NOT_ALLOWED) from error
    finally:
        path.unlink(missing_ok=True)
