# Bridges the Python server to Windows shortcuts, tray commands and notifications. The tray
# shares a stop event with launch.monitor.
"""Per-user Windows shortcuts and notification area controls."""

import ctypes
import logging
import os
import shutil
import tempfile
from pathlib import Path

from .paths import HOME, ROOT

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


# Copy or remove the per-user startup link and retain the user's opt-out across later setup
# runs.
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


def message(text):
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, text, "JobForge", 0x30)  # MB_ICONWARNING
    else:
        print(text)


# Translate the native menu into callbacks. Shutdown is signaled to the application so active
# work can finish.
def tray(open_app, stopping):
    import pystray

    def show():
        if not stopping.is_set():
            open_app()

    # Keep confirmation in the native menu. A modal MessageBox inside
    # pystray's Windows callback can leave the tray unable to process clicks.
    confirm_stop = pystray.Menu(
        pystray.MenuItem("No, keep running", None),
        pystray.MenuItem("Yes, stop after active work finishes", stopping.set),
    )

    return pystray.Icon(
        "JobForge",
        mark(),
        "JobForge",
        pystray.Menu(
            pystray.MenuItem("Open JobForge", show, default=True),
            pystray.MenuItem(
                "Stop JobForge", confirm_stop, enabled=lambda _: not stopping.is_set()
            ),
        ),
    )


# Only the Windows launcher runs a tray. The server can finish a search
# with no browser open, or with the tray unavailable during shutdown.
_tray_icon = None


def run_tray(icon):
    global _tray_icon
    _tray_icon = icon
    try:
        icon.run()
    finally:
        _tray_icon = None


# Summarize the enabled sectors in one notification. Notification preferences affect the
# message and leave the imported jobs intact.
def notify_jobs(preferences, private, federal):
    """Send a single counts-only summary, excluding muted sectors even from the total."""
    icon = _tray_icon
    if icon is None or not preferences["jobNotifications"]:
        return
    counts = []
    if preferences["notifyPrivate"]:
        counts.append(("Private", private))
    if preferences["notifyFederal"]:
        counts.append(("Federal", federal))
    total = sum(count for _, count in counts)
    if not total:
        return
    title = f"JobForge · {total:,} new {'job' if total == 1 else 'jobs'}"
    body = "   ·   ".join(f"{sector} {count:,}" for sector, count in counts)
    try:
        if icon.visible:
            icon.notify(body, title)
    except Exception:
        # Windows can remove the notification area while signing out.
        logging.getLogger(__name__).warning("Windows job notification unavailable")


def install():
    mark().save(
        ROOT / ".venv" / "JobForge.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64)]
    )
    if not OPT_OUT.exists():
        set_startup(True)


if __name__ == "__main__":
    install()


def notify_ready(preferences, federal):
    # The in-app bell follows the Ready for review transition independently.
    # Keep job details off the Windows lock screen and honor muted sectors.
    icon = _tray_icon
    if (
        icon is None
        or not preferences["jobNotifications"]
        or not preferences["notifyFederal" if federal else "notifyPrivate"]
    ):
        return
    try:
        if icon.visible:
            icon.notify("Resume and cover letter ready for review.", "JobForge")
    except Exception:
        logging.getLogger(__name__).warning("Windows document notification unavailable")
