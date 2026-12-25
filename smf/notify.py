"""notify.py - one small notice in the corner of this computer's screen.

For jobs that run by themselves, whose words nobody would read otherwise. It goes to this computer only,
and it is never the only place something is said: the same words are printed, and so land in the job's log.
"""
from __future__ import annotations

import base64
import platform
import subprocess

LONGEST = 220                                   # a notice shows about four short lines
MAC = ["osascript", "-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
       "-e", "end run"]
WINDOWS = ("function T($b) { [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b)) }; "
           "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
           "$n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Information; "
           "$n.Visible = $true; $n.ShowBalloonTip(10000, (T '%s'), (T '%s'), 'Info'); Start-Sleep 10; $n.Dispose()")


def _command(system, title, text):
    """The words are never part of the script itself, so a quote in a brand's name cannot change what runs."""
    if system == "Darwin":
        return MAC + [title, text]
    if system == "Windows":
        return ["powershell", "-NoProfile", "-NonInteractive", "-Command", WINDOWS % tuple(
            base64.b64encode(words.encode("utf-8")).decode("ascii") for words in (title, text))]
    return None


def show(title, text, system=None, runner=None):
    """Show it. False when the computer would not."""
    text = text if len(text) <= LONGEST else text[:LONGEST - 3] + "..."
    print("%s: %s" % (title, text), flush=True)
    command = _command(system or platform.system(), title, text)
    try:
        if command and (runner or subprocess.run)(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                  stderr=subprocess.DEVNULL, timeout=60).returncode == 0:
            return True
    except (OSError, subprocess.SubprocessError):
        pass
    print("  (This computer would not show that as a notice, so it is only written here.)", flush=True)
    return False
