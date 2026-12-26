"""door.py - Mission Control's one address, for every tool that opens a page inside it.

Who has the address, starting Mission Control when nobody has, and closing it. It needs no Flask, so a
command that only asks a question works before setup.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import signal
import subprocess
import sys
import time

from smf import bootstrap
from smf.board_all.appicon import HOST, PORT

URL = "http://%s:%d/" % (HOST, PORT)
APP_NAME = "social-media-factory-boards"

TAKEN = {"us": "The Social Media Factory is already open at %s" % URL,
         "copy": "Another copy of the Social Media Factory on this computer is showing its own page at %s, so this one "
                 "cannot use that address. Close that one first." % URL,
         "other": "Another program on this computer is using the address %s, so the page cannot open there. Close that "
                  "program, then try again." % URL,
         "older": "The Social Media Factory has been open since before it was updated, so it cannot show this page yet. "
                  "If it is kept always on, turn that off and on again; otherwise close it where it was opened. Then "
                  "try again.",
         "nobody": "The Social Media Factory could not be opened on this computer. Run factory.py doctor to see why."}

# The choice of light or dark made in Mission Control, for the pages inside it that have no script file of their own.
THEME = 'try{if(localStorage.getItem("mc-theme")==="dark")document.documentElement.classList.add("mc-dark")}catch(e){}'
BAR_HERE = "<!--MISSION_CONTROL_BAR-->"      # where a page wants Mission Control's own top bar


def with_bar(page, tab):
    """`page` with Mission Control's top bar at its mark, `tab` shown as the open one. The bar is read from Mission
    Control's own page, so the two are always the same. Only the links: its switches need Mission Control's script."""
    if BAR_HERE not in page:
        return page
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "index.html"), encoding="utf-8") as f:
        shell = f.read()
    gear = re.search(r'<a class="gear".*?</a>', shell, re.S)
    bar = "%s\n  %s\n</header>" % (re.search(r'<header class="appbar">.*?</nav>', shell, re.S).group(0),
                                  gear.group(0).replace("<a ", '<a style="margin-left:auto" ', 1) if gear else "")
    bar = re.sub(r' id="[^"]*"', "", bar).replace('href="#', 'href="/#')
    bar = re.sub(r'(<nav.*?<a href="/#%s")' % tab, r'\1 aria-current="page"', bar, count=1, flags=re.S)
    return page.replace(BAR_HERE, bar, 1)


def copy_mark():
    return hashlib.sha256(bootstrap.ROOT.encode("utf-8")).hexdigest()[:8]


def ask(url_path, port, host=HOST, timeout=5):
    """The JSON object a page on this computer answers with. Raises OSError, ValueError or HTTPException."""
    conn = http.client.HTTPConnection(host, port, timeout=timeout)       # no proxy settings are followed
    try:
        conn.request("GET", url_path)
        said = json.loads(conn.getresponse().read(2000).decode("utf-8"))
        if not isinstance(said, dict):
            raise ValueError("not an answer from the Factory")
        return said
    finally:
        conn.close()


def who_has(port=PORT):
    """"nobody", "us" (this copy's page), "copy" (another copy of the Factory) or "other"."""
    try:
        said = ask("/api/hello", port)
    except ConnectionRefusedError:
        return "nobody"
    except (OSError, ValueError, http.client.HTTPException):
        return "other"
    if said.get("app") != APP_NAME:
        return "other"
    return "us" if said.get("copy") == copy_mark() else "copy"


def _pid(port):
    """The number of the running Mission Control's program; None when it is from before it could say."""
    try:
        pid = ask("/api/hello", port).get("pid")
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return pid if isinstance(pid, int) and pid > 1 else None


def holder(port=PORT):
    """who_has, and "older" when our own Mission Control is still the one from before an update."""
    who = who_has(port)
    return "older" if who == "us" and _pid(port) is None else who


def run_alone(args, log):
    """Start one factory.py command as a program of its own: whatever asked for it can end, and it stays."""
    os.makedirs(bootstrap.STATE_DIR, exist_ok=True)
    alone = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
             if sys.platform == "win32" else {"start_new_session": True})
    with open(os.path.join(bootstrap.STATE_DIR, log), "ab") as out:
        # Setup may be running on a Python without Flask, so this names the Factory's own.
        return subprocess.Popen([bootstrap.env_python() or sys.executable, os.path.join(bootstrap.ROOT, "factory.py")] + args,
                                cwd=bootstrap.ROOT, env=bootstrap.child_surroundings(), stdin=subprocess.DEVNULL,
                                stdout=out, stderr=out, **alone)


def open_up(wait=30):
    """See that this copy's Mission Control is running, and say who has the address. When nobody has, it is started
    as a program of its own: whatever asked for it can end, and Mission Control stays."""
    who = holder(PORT)
    if who != "nobody":
        return who
    started = run_alone(["boards", "--no-browser"], "mission-control.log")
    end, over = time.monotonic() + wait, False
    while who == "nobody" and not over and time.monotonic() < end:
        time.sleep(0.2)
        over = started.poll() is not None               # it gave up: ask once more, then stop waiting
        who = holder(PORT)
    if who == "us":
        print("The Social Media Factory was not open, so it was opened at %s. It stays open; factory.py boards --stop "
              "closes it." % URL, flush=True)
    return who


def close(wait=5):
    """Close this copy's Mission Control. Returns (exit code, what to say)."""
    who = holder(PORT)
    if who == "nobody":
        return 0, "The Social Media Factory is not open."
    if who != "us":
        return 1, TAKEN[who]
    pid = _pid(PORT)
    try:
        os.kill(pid, signal.SIGTERM)
    except (OSError, TypeError):
        return 1, "The Social Media Factory could not be closed from here. Close it where it was opened."
    end = time.monotonic() + wait
    while _pid(PORT) == pid and time.monotonic() < end:
        time.sleep(0.2)
    if _pid(PORT) == pid:
        return 1, "The Social Media Factory was asked to close and is still open. Try again."
    return 0, ("The Social Media Factory is closed. Everything you decided is saved. If it is kept always on, it starts "
               "again by itself in a moment.")
