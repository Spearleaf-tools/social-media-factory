"""install.py - the Social Media Factory as something installed on this computer.

    python factory.py boards --install                say what it would add; changes nothing
    python factory.py boards --install --confirm      add it
    python factory.py boards --install off            take it away again (add --confirm)
    GET, PUT /api/settings/install                    the same, from the Install button in Settings

Installed is three things: the page stays on from the moment they log in, whatever chat or window is closed
(timers.py), an icon opens it (appicon.py), and on a Mac that icon is in the Dock. Each is added only where it is
missing, and one that fails never holds back the others.
"""
from __future__ import annotations

import os
import platform
import threading
import time

from flask import jsonify

from smf import brands, timers
from smf.board_all import appicon, door
from smf.posting.ledger import LedgerError
from smf.posting.state import StateError

ONE_AT_A_TIME = threading.Lock()
WHO = "While it is on, anyone using this computer could open the page and press its buttons."
PIN = ("To keep the icon on the taskbar: open Start, type Social Media Factory, right-click it and choose Pin to taskbar. "
       "Windows only lets a person do that.")
WAITING = ("It was added, but this Mac has not let it start yet. If the Mac asks whether Python may use your files, choose "
           "Allow, then look here again.")


def state():
    """{offered, mac, on (it stays open by itself), icon, dock}"""
    system = platform.system()
    if system not in timers.OFFERED:
        return {"offered": False, "mac": False, "on": False, "icon": False, "dock": False}
    icon, mac = appicon.there(), system == "Darwin"
    return {"offered": True, "mac": mac, "on": timers.is_on("boards"), "icon": bool(icon),
            "dock": bool(mac and icon and appicon.in_dock(icon))}


def _size(path):
    return os.path.getsize(path) if os.path.isfile(path) else 0


def _started(log, before, wait=20):
    """Did the job really start? It says the address in its own log as soon as it runs, also while another holds it."""
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if _size(log) > before:
            with open(log, "rb") as f:
                f.seek(before)
                if door.URL.encode("ascii") in f.read():
                    return True
        time.sleep(0.5)
    return False


def _stay_on(mac):
    log = timers.log_of("boards")
    before = _size(log)
    timers.add("boards", None, None, confirm=True)
    if mac and not _started(log, before):
        raise timers.TimerError(WAITING)


def install():
    """Add what is missing. (True when all of it is there, what to say)."""
    now = state()
    if not now["offered"]:
        return False, "Installing it is only offered on a Mac or a Windows computer."
    mac, trouble = now["mac"], []
    steps = [(now["on"], lambda: _stay_on(mac)), (now["icon"], lambda: appicon.add(confirm=True)),
             (not mac, lambda: appicon.in_dock(appicon.there()) or appicon.put_in_dock(appicon.there()))]
    for there, do in steps:
        try:
            if not there:
                do()
        except (timers.TimerError, appicon.AppError, brands.BrandError, StateError, LedgerError) as e:
            trouble.append(str(e))
        except OSError as e:
            trouble.append("A file could not be written (%s)." % type(e).__name__)
    if trouble:
        return False, " ".join(["Part of it did not work."] + trouble)
    return True, "Installed. It now stays open by itself, and %s" % ("its icon is in your Dock." if mac else
                                                                     "its icon is in your Start menu. " + PIN)


def cli(off, confirm):
    if off:
        code = 0
        for take_off in (lambda: timers.remove("boards", None, confirm), lambda: appicon.remove(confirm)):
            try:
                print("\n".join(take_off()))
            except (timers.TimerError, appicon.AppError, brands.BrandError, StateError, LedgerError, OSError) as e:
                print(str(e))
                code = 1
        return code
    if confirm:
        ok, said = install()
        print(said)
        return 0 if ok else 1
    now = state()
    if not now["offered"]:
        print(install()[1])
        return 1
    print("This would install the Social Media Factory on this computer:")
    print("  it stays open by itself from the moment they log in, whatever chat or window is closed%s" % (
        " (already so)" if now["on"] else ""))
    print("  an icon that opens it, in their %s%s" % ("Applications folder" if now["mac"] else "Start menu",
                                                      " (already there)" if now["icon"] else ""))
    if now["mac"]:
        print("  that icon in the Dock; the Dock blinks once%s" % (" (already there)" if now["dock"] else ""))
    print("It sends nothing anywhere. %s" % WHO)
    print("Nothing was added. Run this again with --confirm to add it.")
    return 0


def add_routes(app, only_this_page, sent):
    @app.get("/api/settings/install")
    def install_state():
        only_this_page()
        return jsonify(state())

    @app.put("/api/settings/install")
    def install_press():
        sent()
        with ONE_AT_A_TIME:
            ok, said = install()
        return jsonify(dict(state(), ok=ok, said=said))
