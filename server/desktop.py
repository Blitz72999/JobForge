"""Per-user Windows shortcuts and notification area controls."""

import ctypes
import os
import shutil
import tempfile
from pathlib import Path

from .db import HOME, ROOT

TEMPLATE = ROOT / ".venv" / "JobForge.background.lnk"
OPT_OUT = HOME / ".no-windows-startup"


def startup_link():
    # CSIDL_STARTUP respects the signed-in user's redirected Startup folder.
    path = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 7, None, 0, path) != 0 or not path.value:
        raise OSError("Windows Startup folder unavailable")
    return Path(path.value) / "JobForge (background).lnk"


def enabled():
    try:
        return startup_link().is_file()
    except OSError:
        return None


def set_startup(enable):
    link = startup_link()
    if enable:
        # Publish only a complete shortcut, including when upgrading to a new folder.
        with tempfile.NamedTemporaryFile(dir=link.parent, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            shutil.copyfile(TEMPLATE, temp)
            temp.replace(link)
        finally:
            temp.unlink(missing_ok=True)
        OPT_OUT.unlink(missing_ok=True)
    else:
        link.unlink(missing_ok=True)
        OPT_OUT.touch()


def mark():
    """JobForge mark for the tray and Windows shortcuts."""
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (160, 160))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, 159, 159), 32, fill="#101823")
    for color, points in [
        ("#49ebce", [(3, 11), (20, 2), (37, 11), (29, 15.5), (20, 11), (3, 20)]),
        ("#20c8bc", [(3, 24), (20, 15), (28, 19.5), (11, 28.5), (11, 34.5), (3, 30)]),
        ("#119995", [(15, 30.5), (23, 26), (23, 34), (15, 38.5)]),
    ]:
        draw.polygon([(4 * x, 4 * y) for x, y in points], fill=color)
    return image.resize((64, 64), Image.Resampling.LANCZOS)


def message(text, *, confirm=False):
    if os.name == "nt":
        # MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2, or MB_ICONWARNING.
        return (
            ctypes.windll.user32.MessageBoxW(None, text, "JobForge", 0x124 if confirm else 0x30)
            == 6
        )
    print(text)
    return False


def tray(open_app, stopping):
    import pystray

    def show():
        if not stopping.is_set():
            open_app()

    def stop():
        if not stopping.is_set() and message(
            "Stop JobForge after active work finishes? Save any edits first. Scheduled searches pause until you start JobForge again.",
            confirm=True,
        ):
            stopping.set()

    return pystray.Icon(
        "JobForge",
        mark(),
        "JobForge",
        pystray.Menu(
            pystray.MenuItem("Open JobForge", show, default=True),
            pystray.MenuItem("Stop JobForge", stop),
        ),
    )


def install():
    mark().save(
        ROOT / ".venv" / "JobForge.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64)]
    )
    if not OPT_OUT.exists():
        set_startup(True)


if __name__ == "__main__":
    install()
