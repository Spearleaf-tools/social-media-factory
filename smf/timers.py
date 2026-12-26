"""timers.py - one job this computer starts by itself. Off until a person turns it on, except the two that only
fetch: those come on with the first connected account (posting/daily.py, turn_on).

    add("channels", None, at="08:30")            preview: every day at 08:30
    add("channels", None, at="08:30", confirm=True)
    add(verb, "maple-and-main", at=None)         keep it running, from the moment they log in
    show("channels") ; remove("channels", confirm=True)
    add_unasked("results", "07:45")              for every brand, unless it is there or a person turned it off

WHAT MAY RUN
Only a verb listed in JOBS, only as written there, for one brand or for all of them. Nothing in JOBS
may send, post or pay. A tool that wants a job adds its line there.

HOW
Mac: a LaunchAgent in the person's own Library. Windows: a task in Task Scheduler. Both belong to the
person and only work while that person is logged in. Any other system: not offered. The definition
holds no key: a job does not see what a terminal was set up with, so its keys can only come from the
keys file, and the preview says so when they are not there.

ONE COMPUTER HOLDS A JOB
A brand's folder is often shared between computers. Each brand the job covers gets a note in
_state/scheduled-jobs.json saying which computer holds it, and a second computer refuses to add the
same one, except for a job marked "each" in JOBS. The job's own details are in .factory/jobs/. An update is a NEW folder with the brands copied
into it, while the job keeps starting the old one: the note leads this copy to that job, so it can say
so and take it over.

Everything that touches the computer goes through a `Computer`, so a test can hand in its own folders
and its own way of running a command, and never reach the real ones.
"""
from __future__ import annotations

import getpass
import hashlib
import html
import json
import os
import platform
import plistlib
import re
import subprocess
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime

from smf import bootstrap, brands, keys
from smf.posting import state as S
from smf.posting.ledger import LedgerError

# verb -> what it does in plain words, the keys it cannot work without, and any fixed options
JOBS = {
    "channels": {"about": "look at every channel's calendar, save what it finds, and show a notice on this computer when "
                          "there is new trouble. It only reads",
                 "keys": ("METRICOOL_USER_TOKEN", "METRICOOL_USER_ID"), "options": ("--service",)},
    "results": {"about": "save the numbers of what went out, and show a notice on this computer when some could not be "
                         "fetched. It only reads",
                "keys": ("METRICOOL_USER_TOKEN", "METRICOOL_USER_ID"), "options": ("--service",)},
    "deliver": {"about": "look every quarter of an hour whether the Google Drive app is running, open it again when it is "
                         "not (also when you quit it yourself), and say so on this computer", "keys": (),
                "options": ("--service",)},
    "boards": {"about": "keep the page of all your brands open to this computer's own browser, at one address. It sends "
                        "nothing anywhere", "keys": (), "options": ("--service",), "each": True},
}                                       # "each": every computer may hold its own, because it only serves that computer
NOTE_FILE = "scheduled-jobs.json"
OFFERED = ("Darwin", "Windows")
MAC_PROTECTS = ("Documents", "Desktop", "Downloads", os.path.join("Library", "CloudStorage"),
                os.path.join("Library", "Mobile Documents"))


class TimerError(Exception):
    """Worded for the person."""


def _run(command):
    """(exit code, what it said). No exit code (None) means it never answered, which says nothing about a job."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=60)
        return done.returncode, (done.stdout or "") + (done.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, type(e).__name__


NO_ANSWER = ("This computer did not answer when it was asked about the job, so nothing was changed. Try again in a "
             "minute.")


def _machine(system):
    """Something that is the same every time on this computer. Its network number, unless Python had to make one up (newer
    Macs hide it): that one is new in every run, so the computer's own mark is asked for instead."""
    node = uuid.getnode()
    if not (node >> 40) & 1:                                # the bit that marks a made-up one
        return str(node)
    if system == "Darwin":
        found = re.search(r'"IOPlatformUUID" = "([^"]+)"', _run(["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"])[1])
        if found:
            return found.group(1)
    elif system == "Windows":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
                return str(winreg.QueryValueEx(key, "MachineGuid")[0])
        except (ImportError, OSError):
            pass
    return platform.node()


class Computer(object):
    """This computer, or a stand-in for one."""

    def __init__(self, system=None, runner=None, agents_dir=None, jobs_dir=None, name=None, user=None, python=None,
                 computer_id=None):
        self.system = system or platform.system()
        self.run = runner or _run
        self.agents_dir = agents_dir or os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents")
        self.jobs_dir = jobs_dir or os.path.join(bootstrap.STATE_DIR, "jobs")
        self.name = name or platform.node() or "this computer"
        self.python = python or bootstrap.env_python()
        self.user = user                        # a user number on a Mac, a user name on Windows
        # Two computers can carry the same name, so the note also holds a short mark made from the machine.
        self.id = computer_id or hashlib.sha256(
            ("%s|%s" % (_machine(self.system), os.path.expanduser("~"))).encode("utf-8")).hexdigest()[:12]

    @property
    def domain(self):
        return "gui/%s" % (self.user if self.user is not None else os.getuid())

    @property
    def windows_user(self):
        domain = os.environ.get("USERDOMAIN")
        return self.user or ("%s\\%s" % (domain, getpass.getuser()) if domain else getpass.getuser())


# ----------------------------------------------------------------------------- where things are written down
def _name(verb, brand_id):
    return "%s-%s" % (verb, brand_id or "all")


def _label(name):
    """Different for every copy of the Factory, so two copies on one computer never share a job."""
    return "social-media-factory.%s.%s" % (name, hashlib.sha256(bootstrap.ROOT.encode("utf-8")).hexdigest()[:8])


def _known(verb):
    if verb not in JOBS:
        raise TimerError("'%s' is not something the Factory may run by itself. It may run: %s."
                         % (verb, ", ".join(sorted(JOBS))))


def _covered(verb, brand_id):
    _known(verb)
    found = [brands.load(brand_id)] if brand_id else [brands.load(b, allow_invalid=True) for b in brands.list_brands()]
    if not found:
        raise TimerError("There are no brands here yet, so there is nothing to run it for.")
    return found


def _covered_to_turn_off(verb, brand_id):
    """(the brands whose note can be read, {brand id: why another's cannot}). A damaged brand must never keep a
    job on."""
    _known(verb)
    found, unread = [], {}
    for b in [brand_id] if brand_id else brands.list_brands():
        try:
            brand = brands.load(b, allow_invalid=True)
            _notes(brand).read()
            found.append(brand)
        except (brands.BrandError, S.StateError, LedgerError) as e:
            unread[b] = e
    return found, unread


def _notes(brand):
    return S.StateFile(brand, NOTE_FILE, "which computer runs the automatic jobs", fresh={"jobs": {}})


def _key(pc, verb):
    """What a brand's note is kept under. A job every computer may hold has one note for each of them."""
    return "%s@%s" % (verb, pc.id) if JOBS[verb].get("each") else verb


def _note(pc, brand, verb):
    """The brand's note about this job, or None. A note from before each computer had its own still counts here."""
    jobs = _notes(brand).read()["jobs"]
    old = jobs.get(verb)
    return jobs.get(_key(pc, verb)) or (old if not JOBS[verb].get("each") or (old or {}).get("computer_id") == pc.id else None)


def _record_path(pc, name):
    return os.path.join(pc.jobs_dir, name + ".json")


def _label_in_use(pc, name):
    """The label the job was added under. It changes when the Factory's folder moves, so the saved one wins."""
    try:
        with open(_record_path(pc, name), "r", encoding="utf-8") as f:
            return str(json.load(f)["label"])
    except (OSError, ValueError, KeyError, TypeError):
        return _label(name)


def _definition_path(pc, name, label):
    return os.path.join(pc.agents_dir, label + ".plist") if pc.system == "Darwin" else \
        os.path.join(pc.jobs_dir, name + ".xml")


def _there(pc, label):
    """Does THIS computer hold a job of that label? True, False, or None when it did not answer."""
    if pc.system == "Darwin":
        return os.path.isfile(_definition_path(pc, "", label))
    if pc.system != "Windows":
        return False
    rc, said = pc.run(["schtasks", "/Query", "/TN", label])
    # shortcut: "no such job" and "not allowed" share an exit code, and only the English words are known here
    return None if rc is None or (rc != 0 and "denied" in said.lower()) else rc == 0


def _is_here(pc, name):
    """The same for this copy's own job. Asked of the computer itself, not of a note that may be shared."""
    return _there(pc, _label_in_use(pc, name))


def _folder(pc, name, label):
    """The Factory folder a job starts; None when it cannot be read. This copy's own record says it for its own job,
    the computer's definition for any other."""
    try:
        with open(_record_path(pc, name), "r", encoding="utf-8") as f:
            record = json.load(f)
        if record["label"] == label:
            return os.path.dirname(record["command"][1])
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        pass
    if pc.system == "Darwin":
        try:
            with open(_definition_path(pc, "", label), "rb") as f:
                return str(plistlib.load(f)["WorkingDirectory"])
        except (OSError, ValueError, KeyError, TypeError, plistlib.InvalidFileException):
            return None
    found = re.search(r"<WorkingDirectory>(.*?)</WorkingDirectory>", pc.run(["schtasks", "/Query", "/TN", label, "/XML"])[1], re.S)
    folder = html.unescape(found.group(1)).strip() if found else ""
    return folder if folder.isascii() and folder else None          # Windows may spell an accent wrongly here


def _labels(pc, name):
    """The labels of every job of this name on this computer, whichever copy of the Factory made it."""
    if pc.system == "Darwin":
        said = "\n".join(sorted(os.listdir(pc.agents_dir))) if os.path.isdir(pc.agents_dir) else ""
    else:
        said = pc.run(["schtasks", "/Query", "/FO", "CSV", "/NH"])[1]
    return sorted(set(re.findall(r"social-media-factory\.%s\.[0-9a-f]{8}(?![0-9a-f])" % re.escape(name), said)))


def _same_note(pc, folder, brand, verb, note):
    """Is the job of that other folder the one this note is about? Yes when the same brand there holds the same note:
    this folder was copied from it. Also when that folder is not there (deleted after an update, or on a drive that is
    not plugged in); nobody can ask it, so everything said about such a job names the folder. Another copy's own job is
    left alone."""
    if not folder:
        return False
    if not os.path.isdir(folder):
        return True
    try:
        with open(os.path.join(folder, "Client", brand.id, "_state", NOTE_FILE), "r", encoding="utf-8") as f:
            jobs = json.load(f)["jobs"]
        theirs = jobs.get(_key(pc, verb)) or jobs[verb]
        return (theirs["job"], theirs["added_at"]) == (note.get("job"), note.get("added_at"))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _from_earlier_folder(pc, verb, name, noted):
    """Labels of this computer's jobs that `noted` [(brand, note)] is about, but that start an earlier folder."""
    own, found = _label_in_use(pc, name), []
    for brand, note in noted:
        if note.get("job") != name or note.get("computer_id") != pc.id:
            continue
        labels = [note["label"]] if note.get("label") else [
            n for n in _labels(pc, name) if n != own and _same_note(pc, _folder(pc, name, n), brand, verb, note)]
        found += [n for n in labels if n != own and n not in found and _there(pc, n) is not False]
    return found


def is_on(verb, pc=None):
    """Does this computer hold the job for every brand, and does that job start this folder?"""
    pc = pc or Computer()
    name = _name(verb, None)
    folder = _folder(pc, name, _label_in_use(pc, name)) if _is_here(pc, name) else None
    return bool(folder) and os.path.realpath(folder) == os.path.realpath(bootstrap.ROOT)


def log_of(verb, pc=None):
    """Where the job for every brand writes what it says (Mac only; Windows keeps none)."""
    return os.path.join((pc or Computer()).jobs_dir, _name(verb, None) + ".log")


def _whose(pc, name, label):
    """One sentence that says which Factory folder a job of an earlier folder starts."""
    folder = _folder(pc, name, label)
    if not folder:
        return " It is the job of another Factory folder on this computer."
    if os.path.isdir(folder):
        return " It is the job of the Factory's earlier folder: %s." % folder
    return (" It is the job of a Factory folder that is not there now: %s. If that is on a drive that is not plugged in and "
            "you still use it, that folder's job is the one this is about." % folder)


def _another_copy(pc, name):
    """One sentence when some other Factory folder on this computer runs a job of this name that is not known to be ours."""
    if any(_there(pc, n) is not False for n in _labels(pc, name) if n != _label_in_use(pc, name)):
        return (" Another Factory folder on this computer still runs the same kind of job. If that is the folder you used "
                "before, open it in your AI and turn it off there.")
    return ""


def _for_everyone(pc, verb):
    """(brand, note) of THIS computer's job that covers every brand, or None. It also does the work for a brand added
    after it was turned on, which has no note of its own. Another computer's job says nothing about the brands here:
    it covers the brands on that one."""
    for brand in _covered_to_turn_off(verb, None)[0]:
        note = _note(pc, brand, verb)
        if note and note.get("job") == _name(verb, None) and note.get("computer_id") == pc.id:
            return brand, note
    return None


# ----------------------------------------------------------------------------- the two kinds of definition
def _plist(label, command, at, log):
    job = {"Label": label, "ProgramArguments": command, "WorkingDirectory": bootstrap.ROOT,
           "StandardOutPath": log, "StandardErrorPath": log}
    if at:
        job["StartCalendarInterval"] = {"Hour": int(at[:2]), "Minute": int(at[3:])}
    else:
        job["RunAtLoad"] = job["KeepAlive"] = True
    return plistlib.dumps(job)


def _task_xml(command, at, user):
    """A Task Scheduler definition. XML, because the plain command line cannot say "catch up on a
    missed start" or "start it again if it stops", and it limits how long the command may be."""
    root = ET.Element("Task", {"version": "1.2", "xmlns": "http://schemas.microsoft.com/windows/2004/02/mit/task"})

    def put(parent, tag, text=None, **attributes):
        node = ET.SubElement(parent, tag, attributes)
        node.text = text
        return node

    triggers = put(root, "Triggers")
    if at:
        trigger = put(triggers, "CalendarTrigger")
        put(trigger, "StartBoundary", "%sT%s:00" % (datetime.now().strftime("%Y-%m-%d"), at))
        put(put(trigger, "ScheduleByDay"), "DaysInterval", "1")
    else:
        put(put(triggers, "LogonTrigger"), "UserId", user)
    who = put(put(root, "Principals"), "Principal", id="Author")
    put(who, "UserId", user)
    put(who, "LogonType", "InteractiveToken")
    put(who, "RunLevel", "LeastPrivilege")
    settings = put(root, "Settings")
    put(settings, "MultipleInstancesPolicy", "IgnoreNew")
    put(settings, "DisallowStartIfOnBatteries", "false")
    put(settings, "StopIfGoingOnBatteries", "false")
    put(settings, "StartWhenAvailable", "true")
    put(settings, "ExecutionTimeLimit", "PT1H" if at else "PT0S")       # PT0S: no limit
    if not at:
        again = put(settings, "RestartOnFailure")
        put(again, "Interval", "PT1M")
        put(again, "Count", "255")
    action = put(put(root, "Actions", Context="Author"), "Exec")
    put(action, "Command", command[0])
    put(action, "Arguments", subprocess.list2cmdline(command[1:]))
    put(action, "WorkingDirectory", bootstrap.ROOT)
    return ('<?xml version="1.0" encoding="UTF-16"?>\n' + ET.tostring(root, encoding="unicode")).encode("utf-16")


def _start_commands(pc, label, definition, keep_running):
    if pc.system == "Darwin":
        return [["launchctl", "bootstrap", pc.domain, definition]]
    return [["schtasks", "/Create", "/TN", label, "/XML", definition, "/F"]] + (
        [["schtasks", "/Run", "/TN", label]] if keep_running else [])


def _stop(pc, label):
    """Take the job out of the computer's own list. True when it is no longer there."""
    if pc.system == "Darwin":
        pc.run(["launchctl", "bootout", "%s/%s" % (pc.domain, label)])
        for _wait in range(10):                             # a job that is running takes a moment to stop
            if pc.run(["launchctl", "print", "%s/%s" % (pc.domain, label)])[0] not in (0, None):
                return True
            time.sleep(0.5)
        return False
    pc.run(["schtasks", "/End", "/TN", label])
    deleted = pc.run(["schtasks", "/Delete", "/TN", label, "/F"])[0] == 0
    return deleted and _there(pc, label) is False


def _forget(pc, verb, name, covered, *definitions):
    for brand in covered:
        with _notes(brand).edit() as data:
            for key in {verb, _key(pc, verb)}:
                note = data["jobs"].get(key) or {}
                if note.get("job") == name and (key == _key(pc, verb) or note.get("computer_id") == pc.id):
                    del data["jobs"][key]
    for path in definitions + (_record_path(pc, name),):
        if os.path.isfile(path):
            os.unlink(path)


# ----------------------------------------------------------------------------- add, remove, show
def _warnings(pc, verb):
    out = []
    missing = keys.for_a_job(JOBS[verb]["keys"])
    if missing:
        out.append("It would NOT work yet: %s %s not in the keys file. A job that starts by itself cannot see keys kept "
                   "anywhere else, such as a terminal's settings or a password program."
                   % (" and ".join(missing), "is" if len(missing) == 1 else "are"))
    if pc.system == "Darwin" and bootstrap.ROOT.startswith(tuple(
            os.path.join(os.path.expanduser("~"), folder, "") for folder in MAC_PROTECTS)):
        out.append("The Factory's folder is in a place a Mac protects (Documents, Desktop, Downloads or a cloud drive), "
                   "so the Mac may ask for permission the first time, or block it. Look the next day whether it ran.")
    return out


def _turned_off(pc, name):
    """The mark that a person turned this job off here, so nothing turns it on again by itself."""
    return os.path.join(pc.jobs_dir, name + ".off")


def add_unasked(verb, at, pc=None):
    """Add the job for every brand without being asked. True when it was added, False when it is there already or a person
    turned it off. Raises TimerError, in plain words, when it could not work here."""
    pc = pc or Computer()
    if os.path.isfile(_turned_off(pc, _name(verb, None))) or _for_everyone(pc, verb):
        return False
    missing = keys.for_a_job(JOBS[verb]["keys"])
    if missing:
        raise TimerError("%s %s not in the keys file, and a job that starts by itself cannot see keys kept anywhere else."
                         % (" and ".join(missing), "is" if len(missing) == 1 else "are"))
    add(verb, None, at, confirm=True, pc=pc)
    return True


def add(verb, brand_id=None, at=None, confirm=False, pc=None):
    """Add (or change the time of) one job. `at` is "HH:MM" for once a day, or None to keep it
    running. A preview unless confirm=True. Returns the lines to show."""
    pc = pc or Computer()
    covered = _covered(verb, brand_id)
    if pc.system not in OFFERED:
        raise TimerError("Running by itself is only offered on a Mac or a Windows computer. Here, ask for it when you "
                         "want it.")
    if at is not None and not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", at):
        raise TimerError("Write the time as HH:MM on a 24-hour clock, for example 08:30.")
    if not pc.python:
        raise TimerError("The Social Media Factory is not set up on this computer yet, so nothing can run by itself.")
    name = _name(verb, brand_id)
    here = _is_here(pc, name)
    if here is None:
        raise TimerError(NO_ANSWER)
    everyone, noted = _for_everyone(pc, verb), []
    for brand in covered:
        note = _note(pc, brand, verb)
        if note:
            noted.append((brand, note))
        elif everyone:
            note = everyone[1]
        if note and note.get("job") != name:
            raise TimerError("%s is already covered by another automatic job (%s, on %s). Turn that one off first."
                             % (brand.name, note.get("job"), note.get("computer")))
        if note and not here and note.get("computer_id") != pc.id:
            raise TimerError("Another computer, %s, already does this for %s. Two would do the same work twice. Turn it "
                             "off there first." % (note.get("computer"), brand.name))
    earlier = _from_earlier_folder(pc, verb, name, noted)
    old_labels, label = ([_label_in_use(pc, name)] if here else []) + earlier, _label(name)
    python, quiet = pc.python, os.path.join(os.path.dirname(pc.python), "pythonw.exe")
    if pc.system == "Windows" and at is None and os.path.isfile(quiet):
        python = quiet                          # no black window, which would stop the job when somebody closes it
    command = [python, os.path.join(bootstrap.ROOT, "factory.py"), verb] + (
        ["--brand", brand_id] if brand_id else ["--all"]) + list(JOBS[verb]["options"])
    definition, log = _definition_path(pc, name, label), os.path.join(pc.jobs_dir, name + ".log")
    lines = ["%s one automatic job on this computer (%s):" % ("Added" if confirm else "This would add", pc.name),
             "  what: %s." % JOBS[verb]["about"],
             "  when: %s." % ("every day at %s on this computer's clock, while you are logged in" % at if at else
                              "all the time while you are logged in, and started again if it stops"),
             "  for: %s" % ", ".join(b.name for b in covered),
             "  the exact command: %s" % subprocess.list2cmdline(command),
             "  where the computer keeps it: %s" % (definition if pc.system == "Darwin" else "Task Scheduler, " + label),
             "  and a note in each of those brands saying this computer does it."]
    if at:
        lines.append("  If the computer is asleep at that time, it runs once after waking. If it is off, that day may be "
                     "missed.")
    for old in earlier:
        lines.append("  It takes the place of a job that is there already, which is turned off." + _whose(pc, name, old))
    lines.extend("  " + w for w in _warnings(pc, verb))
    if not confirm:
        return lines + ["Nothing was added. Run this again with --confirm to add it."]

    content = _plist(label, command, at, log) if pc.system == "Darwin" else _task_xml(command, at, pc.windows_user)
    note = {"job": name, "computer": pc.name, "computer_id": pc.id, "label": label, "when": at or "always",
            "added_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
    for old_label in old_labels:                # changing it: the old one goes before the new one comes
        if not _stop(pc, old_label):
            raise TimerError("The computer would not let go of the job as it was, or did not answer, so no new one was added.")
        old = _definition_path(pc, name, old_label)
        if os.path.isfile(old):
            os.unlink(old)
    # Written down first, so a job can never be running that nothing here knows about.
    for brand in covered:
        with _notes(brand).edit() as data:
            data["jobs"][_key(pc, verb)] = note
    S._write_atomic(_record_path(pc, name), (json.dumps(dict(note, command=command), indent=2,
                                                        ensure_ascii=False) + "\n").encode("utf-8"))
    S._write_atomic(definition, content)
    for start in _start_commands(pc, label, definition, at is None):
        rc, said = pc.run(start)
        if rc != 0:
            _stop(pc, label)
            _forget(pc, verb, name, covered, definition)
            raise TimerError("The computer refused to add the job, so nothing will run by itself. It said: %s"
                             % (" ".join(keys.redact(said).split())[:300] or "nothing"))
    if os.path.isfile(_turned_off(pc, name)):
        os.unlink(_turned_off(pc, name))
    return lines


def remove(verb, brand_id=None, confirm=False, other_computer_is_gone=False, pc=None):
    """Take the job away again. A preview unless confirm=True."""
    pc = pc or Computer()
    covered, unread = _covered_to_turn_off(verb, brand_id)
    name = _name(verb, brand_id)
    noted = [(b, n) for b, n in ((b, _note(pc, b, verb)) for b in covered) if n and n.get("job") == name]
    notes = [n for _b, n in noted]
    here = _is_here(pc, name)
    if here is None:
        raise TimerError(NO_ANSWER)
    earlier = _from_earlier_folder(pc, verb, name, noted)
    labels = ([_label_in_use(pc, name)] if here else []) + earlier
    whose = "".join(_whose(pc, name, label) for label in earlier)
    here = bool(labels)
    if unread and not here:                     # another computer may hold it, and that note cannot be read
        raise next(iter(unread.values()))
    if not here and not notes and brand_id and _for_everyone(pc, verb):
        raise TimerError("%s is part of the automatic job for every brand, so it cannot be turned off by itself. Turn that "
                         "one off instead." % brands.load(brand_id, allow_invalid=True).name)
    if not here and not notes:
        return ["There is no such automatic job, so there is nothing to turn off."]
    other = next((n.get("computer") for n in notes if n.get("computer_id") != pc.id), None) if not here else None
    if other and not other_computer_is_gone:
        raise TimerError("That job is on another computer, %s, and can only be turned off there. If nobody uses that "
                         "computer any more, say so and it is forgotten here." % other)
    if not confirm:
        return ["This would %s.%s Nothing was changed. Run this again with --confirm."
                % ("forget the job held by %s; if that computer still runs, so does its job" % other if other
                   else "turn the automatic job off on this computer", whose)]
    for label in labels:
        if not _stop(pc, label):
            raise TimerError("The computer would not turn the job off, or did not answer, so it may still be on. Try again in "
                             "a minute.")
    _forget(pc, verb, name, covered, *[_definition_path(pc, name, label) for label in labels])
    if not brand_id and not other:
        S._write_atomic(_turned_off(pc, name), b"A person turned this job off.\n")
    return ["The job of the other computer was forgotten here." if other else
            "Turned off. It no longer runs by itself." + whose + _another_copy(pc, name)] + (
        ["The note about it could not be read in: %s. It may still say this computer does it. Once that is repaired, "
         "turn the job off again to clear it." % ", ".join(unread)] if unread else [])


def _trouble(pc, verb, brand, note):
    """What is wrong with the job this computer is said to hold, in one sentence, or nothing."""
    name = note.get("job")
    here = _is_here(pc, name)
    if here is None:
        return " But this computer did not answer when it was asked, so it is not known whether it runs. Ask again in a minute."
    label = _label_in_use(pc, name) if here else next(iter(_from_earlier_folder(pc, verb, name, [(brand, note)])), None)
    if not label:
        return " But this computer no longer has the job, so it is NOT running. Add it again." + _another_copy(pc, name)
    folder = _folder(pc, name, label)
    if here and (not folder or os.path.normcase(os.path.realpath(folder)) == os.path.normcase(os.path.realpath(bootstrap.ROOT))):
        return ""
    if not folder or os.path.isdir(folder):
        return " But it runs from the Factory's earlier folder, on the files in there%s. Add it again to move it here." % (
            ": " + folder if folder else "")
    return (" But the folder it starts is no longer there, so it is NOT running: %s. If that is on a drive, plug it in; if it "
            "was the folder you had before, add the job again here." % folder)


def show(verb, brand_id=None, pc=None):
    pc = pc or Computer()
    lines, everyone = [], _for_everyone(pc, verb)
    for brand in _covered(verb, brand_id):
        held = (brand, _note(pc, brand, verb))
        if not held[1]:
            held = everyone
        if not held:
            lines.append("%s: off." % brand.name)
            continue
        note = held[1]
        lines.append("%s: %s, on %s, since %s%s.%s" % (
            brand.name, "all the time" if note.get("when") == "always" else "every day at %s" % note.get("when"),
            note.get("computer"), note.get("added_at"), "" if held[0] is brand else " (the job for every brand)",
            _trouble(pc, verb, *held) if note.get("computer_id") == pc.id else ""))
    return lines


def cli(verb, brand_id, what, confirm, other_computer_is_gone=False, pc=None):
    """The `--daily HH:MM|off|show` option of a verb. (A tool that keeps running calls add itself.)"""
    try:
        if what == "show":
            lines = show(verb, brand_id, pc)
        elif what == "off":
            lines = remove(verb, brand_id, confirm, other_computer_is_gone, pc)
        else:
            lines = add(verb, brand_id, what, confirm, pc)
        print("\n".join(lines))
        return 0
    except (TimerError, brands.BrandError, S.StateError, LedgerError) as e:
        print(str(e))
    except OSError as e:
        print("A file could not be written (%s). Look with --daily show whether the job is there." % type(e).__name__)
    return 1
