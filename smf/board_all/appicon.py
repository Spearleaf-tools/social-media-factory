"""appicon.py - `factory.py boards --app`: something to double-click that opens the page of all brands.

Mac: a small app in the person's own ~/Applications (it can be dragged to the Dock). Windows: a shortcut
in their Start menu. Both start the page if it is not running and open it in the browser. A preview
unless confirmed; `off` removes only what was made here, and leaves anything that is not as it was made.
"""
from __future__ import annotations

import json
import os
import platform
import plistlib
import shlex
import shutil
import subprocess
from pathlib import Path

from smf import bootstrap, timers

NAME = "Social Media Factory"
LOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "icon")      # .icns for a Mac, .ico for Windows
HOST, PORT = "127.0.0.1", 8630               # board_all/server.py uses these; a test keeps them the same


class AppError(Exception):
    """Worded for the person."""


def _run(command):
    try:
        return subprocess.run(command, capture_output=True, timeout=60).returncode
    except (OSError, subprocess.TimeoutExpired):
        return 1


def _place(system, folder):
    if system == "Darwin":
        return os.path.join(folder or os.path.join(os.path.expanduser("~"), "Applications"), NAME + ".app")
    if system == "Windows":
        folder = folder or os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                                        "Microsoft", "Windows", "Start Menu", "Programs")
        return os.path.join(folder, NAME + ".lnk")
    raise AppError("Something to double-click is only offered on a Mac or a Windows computer.")


def _mac_script(python):
    """The app, in AppleScript. It stays open while the page runs, because a Mac stops whatever an app started
    once the app ends (nohup, a new session and a launchd job were all tried and stopped within 2 seconds).
    Opening it again, or a click in the Dock, opens the browser; quitting it stops the page it started."""
    url = "http://%s:%d/" % (HOST, PORT)
    up = "curl -s -o /dev/null -m 2 %s" % url
    start = ("cd %s && mkdir -p .factory && { %s || { %s factory.py boards --no-browser </dev/null "
             ">>.factory/boards-app.log 2>&1 & echo $!; }; }" % (shlex.quote(bootstrap.ROOT), up, shlex.quote(python)))
    wait = "n=0; until %s || [ $n -ge 60 ]; do n=$((n + 1)); sleep 0.5; done" % up
    said = lambda text: json.dumps(text, ensure_ascii=False)            # AppleScript quotes text the same way
    return """property startedPage : ""
on showPage()
	set pid to do shell script %s
	if pid is not "" then set startedPage to pid
	do shell script %s
	open location %s
end showPage
on run
	set startedPage to ""
	showPage()
end run
on reopen
	showPage()
end reopen
on quit
	if startedPage is not "" then do shell script "kill " & startedPage & " 2>/dev/null; true"
	continue quit
end quit
""" % (said(start), said(wait), said(url))


def there(state_dir=None):
    """Where the icon this copy of the Factory made is, or nothing. A Mac app from before it had the Factory's own mark
    counts as nothing, so installing makes it again."""
    path = _record(state_dir or bootstrap.STATE_DIR)[1].get("path") or ""
    if path.endswith(".app") and _read(os.path.join(path, "Contents", "Resources", "applet.icns")) != _read(LOOK + ".icns"):
        return ""
    return path if os.path.lexists(path) else ""


def _dress(path, run):
    """Give the app the Factory's mark instead of the Mac's picture of a script, and sign it again: a Mac refuses an app
    that was changed after it was signed. True when it worked."""
    info, inside = os.path.join(path, "Contents", "Info.plist"), os.path.join(path, "Contents", "Resources")
    os.makedirs(inside, exist_ok=True)
    shutil.copyfile(LOOK + ".icns", os.path.join(inside, "applet.icns"))
    if os.path.isfile(os.path.join(inside, "Assets.car")):         # holds the script picture, and would be used first
        os.unlink(os.path.join(inside, "Assets.car"))
    with open(info, "rb") as f:
        said = plistlib.load(f)
    said.pop("CFBundleIconName", None)
    with open(info, "wb") as f:
        plistlib.dump(said, f)
    return run(["codesign", "--force", "--sign", "-", path]) == 0


# ----------------------------------------------------------------------------- the Dock (Mac)
def _dock_address(path):
    return Path(path).as_uri() + "/"


def _dock(path):
    """(everything the Dock keeps, the apps in it that are not `path`, how many times `path` is there)"""
    try:
        kept = plistlib.loads(subprocess.run(["defaults", "export", "com.apple.dock", "-"], capture_output=True, timeout=20).stdout)
        apps = kept.get("persistent-apps") or []
        others = [tile for tile in apps
                  if ((tile.get("tile-data") or {}).get("file-data") or {}).get("_CFURLString") != _dock_address(path)]
        return kept, others, len(apps) - len(others)
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError, plistlib.InvalidFileException):
        return {}, [], 0


def in_dock(path):
    return _dock(path)[2] > 0


def _out_of_dock(path):
    """Take only this icon out of the Dock's list; the Dock shows it once it starts again. A place kept for an app that was
    made again goes on showing the old picture, so that one is taken out as well. True when it was there."""
    kept, others, times = _dock(path)
    if not times:
        return False
    try:
        return subprocess.run(["defaults", "import", "com.apple.dock", "-"], input=plistlib.dumps(dict(kept, **{"persistent-apps": others})),
                              capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def put_in_dock(path, runner=None):
    """At the end of the apps in the Dock. The Dock reads its list only when it starts, so it is started again."""
    if not path:
        raise AppError("There is no icon to put in the Dock yet.")
    run = runner or _run
    tile = ("<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>%s</string>"
            "<key>_CFURLStringType</key><integer>15</integer></dict></dict></dict>" % _dock_address(path))
    if run(["defaults", "write", "com.apple.dock", "persistent-apps", "-array-add", tile]) != 0 or run(["killall", "Dock"]) != 0 \
            or not in_dock(path):
        raise AppError("The Mac would not put the icon in the Dock. Drag it there yourself: it is called %s, in the Applications "
                       "folder inside your home folder." % NAME)


def _shortcut_command(path, python):
    quoted = lambda text: "'%s'" % text.replace("'", "''")
    quiet = os.path.join(os.path.dirname(python), "pythonw.exe")       # no black window behind the browser
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut(%s); $s.TargetPath = %s; "
              "$s.Arguments = %s; $s.WorkingDirectory = %s; $s.IconLocation = %s; $s.Save()"
              % (quoted(path), quoted(quiet if os.path.isfile(quiet) else python),
                 quoted(subprocess.list2cmdline([os.path.join(bootstrap.ROOT, "factory.py"), "boards"])),
                 quoted(bootstrap.ROOT), quoted(LOOK + ".ico")))
    return ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]


def _record(state_dir):
    path = os.path.join(state_dir, "boards-app.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            return path, json.load(f)
    except (OSError, ValueError):
        return path, {}


def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def add(confirm=False, system=None, folder=None, python=None, runner=None, state_dir=None):
    system, python = system or platform.system(), python or bootstrap.env_python()
    path = _place(system, folder)
    record_path, record = _record(state_dir or bootstrap.STATE_DIR)
    if os.path.lexists(path) and record.get("path") != path:
        raise AppError("There is already something called '%s' there that this copy of the Factory did not make, so "
                       "nothing was changed: %s. If it is from the Factory's earlier folder, delete it yourself and ask "
                       "again." % (NAME, path))
    if not python:
        raise AppError("The Social Media Factory is not set up on this computer yet, so there is nothing to open.")
    lines = ["%s %s that opens the page of all your brands:" % (
        "Added" if confirm else "This would add", "an app" if system == "Darwin" else "a Start menu shortcut"),
        "  %s" % path]
    if system == "Darwin":
        lines.append("  Drag it to the Dock to keep it there. It stays open while the page is on; quit it to close the page.")
        if bootstrap.ROOT.startswith(tuple(os.path.join(os.path.expanduser("~"), f, "") for f in timers.MAC_PROTECTS)):
            lines.append("  The Factory's folder is in a place a Mac protects, so the Mac may ask for permission the "
                         "first time.")
    if not confirm:
        return lines + ["Nothing was added. Run this again with --confirm to add it."]
    made, run = {}, runner or _run
    if system == "Darwin":
        was_in_dock = in_dock(path)
        if os.path.lexists(path):
            remove(True, state_dir, restart_dock=False)     # one from before; it stops here when somebody changed that one
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if run(["osacompile", "-s", "-o", path, "-e", _mac_script(python)]) != 0 or not os.path.isdir(path):
            raise AppError("The Mac would not make the app. Nothing else was changed.")
        if not _dress(path, run):
            shutil.rmtree(path)                         # made a moment ago, and it would not open
            raise AppError("The Mac would not make the app. Nothing else was changed.")
        for folder_, _dirs, names in os.walk(path):
            for name in names:
                f = os.path.join(folder_, name)
                made[os.path.relpath(f, path).replace(os.sep, "/")] = _read(f).hex()
    else:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if (runner or _run)(_shortcut_command(path, python)) != 0 or not os.path.isfile(path):
            raise AppError("Windows would not make the shortcut. Nothing else was changed.")
        made[""] = _read(path).hex()
    os.makedirs(os.path.dirname(record_path), exist_ok=True)
    with open(record_path, "w", encoding="utf-8") as f:
        json.dump({"path": path, "system": system, "made": made}, f)
    if system == "Darwin" and was_in_dock:
        put_in_dock(path, runner)
    return lines


def remove(confirm=False, state_dir=None, system=None, folder=None, restart_dock=True):
    record_path, record = _record(state_dir or bootstrap.STATE_DIR)
    path, made = record.get("path"), record.get("made") or {}
    if not path:
        system = system or platform.system()
        there = _place(system, folder) if system in ("Darwin", "Windows") else ""
        if there and os.path.lexists(there):
            return ["There is one called '%s', but this copy of the Factory did not make it, so it was left alone: %s. If it "
                    "is from the Factory's earlier folder, delete it yourself: it opens that folder, not this one."
                    % (NAME, there)]
        return ["This copy of the Factory has not made anything to double-click, so there is nothing to remove."]
    files = {os.path.join(path, *n.split("/")) if n else path: n for n in made}
    changed = [f for f, n in files.items() if os.path.lexists(f)
               and _read(f) != bytes.fromhex(made[n])]
    if changed:
        raise AppError("It is not as the Factory made it, so it was left alone: %s" % path)
    if not confirm:
        return ["This would remove %s. Nothing was changed. Run this again with --confirm." % path]
    for f in files:
        if os.path.isfile(f):
            os.unlink(f)
    if record.get("system") == "Darwin":            # only folders that are now empty
        for folder, _dirs, _names in os.walk(path, topdown=False):
            if not os.listdir(folder):
                os.rmdir(folder)
    os.unlink(record_path)
    if record.get("system") == "Darwin" and _out_of_dock(path) and restart_dock:
        _run(["killall", "Dock"])
    return ["Removed." + (" If it is still open, quit it." if record.get("system") == "Darwin" else "")]
