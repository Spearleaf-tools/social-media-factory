"""drive_app.py - open the Google Drive app again when it has stopped, for someone who delivers through it.

    deliver watch --all --always on      preview: keep an eye on it from the moment they log in
    deliver watch --all --always off|show

Finished work is copied into a folder on this computer, and only that app takes it online. When the app
stops, nothing looks wrong here and nothing arrives there. This looks every quarter of an hour, opens the
app if it is not running, and says so on the screen. It also says when the app runs but the delivery folder
is gone, which usually means it was signed out. It never signs in, and never touches a delivered file.
Off until a person turns it on, and it does nothing for a brand that does not deliver through Google Drive.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

from smf import bootstrap, brands, notify, timers
from smf.addons import deliver as DV
from smf.addons import shared_folder as SF
from smf.studio.files import StudioError

EVERY_SECONDS = 15 * 60
FIRST_SECONDS = 2 * 60              # right after logging in, the app may still be starting by itself
STARTING_TRIES, STARTING_SECONDS = 12, 5
WINDOWS_APP = os.path.join("C:\\Program Files", "Google", "Drive File Stream", "launch.bat")
TITLE = "Google Drive"
USAGE = """
  factory.py deliver watch --brand ID|--all --always on|off|show [--confirm]
      keep the Google Drive app open on this computer, for brands that deliver through it
  --other-computer-is-gone   with --always off: forget a job held by a computer nobody uses any more
"""


def _folders(brand_id):
    """({brand name: folder} for the brands that deliver through Google Drive from this computer, [brands not read])."""
    found, unread = {}, []
    for b in [brand_id] if brand_id else brands.list_brands():
        try:
            brand = brands.load(b, allow_invalid=True)
            folder = DV.saved_folder(brand)
        except (brands.BrandError, StudioError):
            unread.append(b)
            continue
        if folder and DV._app(folder) == "Google Drive":
            found[brand.name] = folder
    return found, unread


def _open_app():
    command = ["cmd", "/c", WINDOWS_APP] if sys.platform == "win32" else ["open", "-g", "-a", "Google Drive"]
    try:
        subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass                                        # whether it runs is looked at next, whatever happened here


def _gone(folder):
    try:
        said = SF.ask({"do": "look", "path": folder})
    except SF.Stalled:
        return True
    return bool(said.get("error") or not said.get("ok"))


def look(brand_id=None):
    """One look. Returns what to say, or "" when all is well."""
    folders, unread = _folders(brand_id)
    not_read = "Could not read where %s's work is delivered." % ", ".join(unread) if unread else ""
    if not folders:
        return not_read
    one = next(iter(folders.values()))
    running = DV._app_running(one)
    if running is None:
        return "Could not see whether the Google Drive app is running, so check it yourself."
    if not running:
        _open_app()
        for _wait in range(STARTING_TRIES):
            time.sleep(STARTING_SECONDS)
            if DV._app_running(one):
                return "It had stopped, so finished work was not going online. It is open again."
        return "It has stopped and could not be opened, so finished work is NOT going online. Open it yourself."
    gone = sorted(name for name, folder in folders.items() if _gone(folder))
    if gone:
        return "It is running, but the delivery folder does not answer for %s. It may be signed out." % ", ".join(gone)
    return not_read


def watch(brand_id=None, rounds=None):
    """Look for ever (`rounds` is for tests). The same trouble is said once, until something changes."""
    print("%s watching the Google Drive app." % time.strftime("%Y-%m-%d %H:%M"), flush=True)
    last, n = "", 0
    time.sleep(FIRST_SECONDS)
    while rounds is None or n < rounds:
        try:
            said = look(brand_id)
        except Exception as e:                      # one bad look must not end the watching
            said = "It could not be looked at (%s)." % type(e).__name__
        if said and said != last:
            print(time.strftime("%Y-%m-%d %H:%M"), flush=True)
            notify.show(TITLE, said)
        last, n = said, n + 1
        time.sleep(EVERY_SECONDS)


def cli(args):
    opts, _words, code = bootstrap.read_options([a for a in args if a != "watch"], "deliver", USAGE,
                                                ("--all", "--service", "--confirm", "--other-computer-is-gone"),
                                                ("--brand", "--always"))
    if code is not None:
        return code
    brand_id, what = opts.get("--brand"), opts.get("--always")
    if bool(brand_id) == bool(opts.get("--all")):
        print("Say which brand with --brand, or --all for every brand. Nothing was done.")
        return 2
    if opts.get("--service") and not what:
        watch(brand_id)
        return 0
    if what not in ("on", "off", "show"):
        print("Write --always on, --always off or --always show. Nothing was done.")
        return 2
    if what == "on" and not _folders(brand_id)[0]:
        print("Nobody here delivers through Google Drive on this computer yet, so there is nothing to watch. Choose the "
              "shared folder first, with deliver setup. Nothing was added.")
        return 1
    return timers.cli("deliver", brand_id, None if what == "on" else what, bool(opts.get("--confirm")),
                      bool(opts.get("--other-computer-is-gone")))
