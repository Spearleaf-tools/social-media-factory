"""earlier.py - a brand's scripts, ideas and clips made in some other system, brought in with their exact words.

    python factory.py bring-in --brand <id> --work FILE [--history FILE]             a preview; writes nothing
    python factory.py bring-in --brand <id> --work FILE [--history FILE] --confirm

    from smf.studio import earlier
    earlier.items(brand)     every item as it stands now
    earlier.events(brand)    what happened to them, newest first

THE FILES (in the brand's _state folder)
    earlier-work.jsonl              the items, as they were brought in
    earlier-work-history.jsonl      what the earlier system recorded; read, never changed
    earlier-work-decisions.jsonl    what a person decided here, one line added per click

An item as it stands now is the brought-in item with its decisions applied. A decision is never written
into the item, so undo is exact, and an item somebody has decided on is never refreshed by a later file.
Nothing here posts, sends or schedules, and the Factory's posting tools never read these files.

A decision is a person's click on the board. No command makes one.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone

from smf import bootstrap, brands
from smf.scripts import manifest as SM
from smf.studio import edits
from smf.studio.files import StudioError, as_brand
from smf.studio.review.store import Refusal

WORK, HISTORY, DECISIONS = "earlier-work.jsonl", "earlier-work-history.jsonl", "earlier-work-decisions.jsonl"
KINDS = ("script", "youtube", "clips", "post", "topic")
STAGES = ("idea", "draft", "approved", "recorded", "finished", "scheduled", "posted")
READ = ("id", "kind", "title", "batch", "stage", "words", "opening", "notes", "made", "updated", "approved_at",
        "sent_back", "from", "search", "searches", "check", "dropped")      # what an item's line may say
WHATS = ("approve", "send_back", "filmed", "undo", "edit", "note", "other", "reopen", "drop", "ok", "added", "detected")
BY = ("person", "chat", "tool", "editor")
ACTIONS = ("approve", "reopen", "send_back", "filmed", "edit", "drop", "undo", "restore")


# ----------------------------------------------------------------------------- one line
def _is_time(value):
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _text(row, key, required=False):
    if key not in row:
        return "has no '%s'" % key if required else ""
    return "" if isinstance(row[key], str) else "'%s' is not text" % key


def _item_problem(row):
    for key in ("id", "kind", "title", "batch", "stage", "words"):
        found = _text(row, key, required=True)
        if found:
            return found
    for key in ("opening", "notes", "made", "updated", "approved_at", "sent_back", "from", "search", "searches", "check"):
        found = _text(row, key)
        if found:
            return found
    if not row["id"].strip():
        return "its 'id' is empty"
    if row["kind"] not in KINDS:
        return "'kind' must be one of: %s" % ", ".join(KINDS)
    if not isinstance(row.get("dropped", False), bool):
        return "'dropped' must be true or false"
    if row["stage"] not in STAGES:
        return "'stage' must be one of: %s" % ", ".join(STAGES)
    for key in ("updated", "approved_at"):
        if row.get(key) and not _is_time(row[key]):
            return "'%s' is not a date and time" % key
    return ""


def _event_problem(row):
    for key in ("id", "at", "what"):
        found = _text(row, key, required=True)
        if found:
            return found
    for key in ("who", "note", "by", "undoes"):
        found = _text(row, key)
        if found:
            return found
    if not row["id"].strip():
        return "its 'id' is empty"
    if not _is_time(row["at"]):
        return "'at' is not a date and time"
    if row["what"] not in WHATS:
        return "'what' must be one of: %s" % ", ".join(WHATS)
    if row.get("by") and row["by"] not in BY:
        return "'by' must be one of: %s" % ", ".join(BY)
    if not isinstance(row.get("items"), list) or not all(isinstance(i, str) for i in row["items"]):
        return "'items' must be a list of ids"
    return ""


def _parse(path, problem, unique=True):
    """(rows as [(line number, row)], problems as [(line number, why)]). Raises OSError or UnicodeError."""
    with open(path, "r", encoding="utf-8-sig") as f:
        text = f.read()
    rows, bad, seen = [], [], {}
    for n, line in enumerate(text.split("\n"), 1):          # not splitlines(): words may hold other line breaks
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            json.dumps(row, ensure_ascii=False).encode("utf-8")
        except (ValueError, RecursionError):
            bad.append((n, "is not a readable JSON line"))
            continue
        why = "is not a JSON object" if not isinstance(row, dict) else problem(row)
        if not why and unique:
            if row["id"] in seen:
                why = "has the same 'id' as line %d" % seen[row["id"]]
            seen[row["id"]] = n
        if why:
            bad.append((n, why))
        else:
            rows.append((n, row))
    return rows, bad


# ----------------------------------------------------------------------------- the records
def _decision_problem(row):
    ok = isinstance(row.get("item"), str) and row.get("action") in ACTIONS and isinstance(row.get("at"), str) \
        and all(isinstance(row.get(k), str) for k in ("before", "after", "note")) \
        and (row["action"] != "restore" or isinstance(row.get("to"), dict))
    return "" if ok else "is not a decision"


def _record(brand, name, problem, unique=True):
    """The rows of one of the three files. A missing file is no rows; a damaged one is an error, never no rows."""
    path = os.path.join(brand.state_dir, name)
    if not os.path.lexists(path):
        return []
    try:
        rows, bad = _parse(path, problem, unique)
    except (OSError, UnicodeError):
        rows, bad = [], [(0, "")]
    if bad:
        raise StudioError("The work brought in from before could not be read: the file %s in the brand's _state "
                          "folder is damaged%s. Nothing was changed. Ask your AI to repair it."
                          % (name, " at line %d" % bad[0][0] if bad[0][0] else ""))
    return [row for _n, row in rows]


def _lines(rows):
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def _save(brand, name, rows):
    brands.write_text_atomic(os.path.join(brand.state_dir, name), _lines(rows), newline="\n")


class _Lock(object):
    def __init__(self, brand):
        os.makedirs(brand.state_dir, exist_ok=True)
        self.lock = SM.Lock(brand.state_dir)

    def __enter__(self):
        try:
            self.lock.__enter__()
        except SM.ManifestBusy:
            raise StudioError("Something else is saving this brand's work right now. Wait a moment and try again. "
                              "Nothing was changed.")

    def __exit__(self, *exc):
        self.lock.__exit__(*exc)


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ----------------------------------------------------------------------------- an item as it stands
def _standing(decisions):
    """The decisions still in force: an undo takes away the one before it."""
    out = []
    for d in decisions:
        if d["action"] != "undo":
            out.append(d)
        elif out:
            out.pop()
    return out


def _state(base, decisions):
    now = dict(base, sent_back=base.get("sent_back", ""), approved_at=base.get("approved_at", ""),
               dropped=base.get("dropped", False))
    standing = _standing(decisions)
    for d in standing:
        action = d["action"]
        if action == "approve":
            now.update(stage="approved", sent_back="", approved_at=d["at"])
        elif action == "reopen":                             # the yes taken back: waiting to be read again
            now.update(stage="draft", approved_at="")
        elif action == "send_back":
            now.update(stage="draft", sent_back=d["note"], approved_at="")
        elif action == "filmed":
            now["stage"] = "recorded"
        elif action == "edit":
            now["words"] = d["after"]
            now["opening"] = d.get("opening", now.get("opening", ""))
            if now["stage"] == "approved":                  # the yes was to other words
                now.update(stage="draft", approved_at="")
        elif action == "drop":
            now["dropped"] = True
        elif action == "restore":                            # something from before the move, undone
            now.update(d["to"])
    sent = bool(now["sent_back"]) and now["stage"] in ("idea", "draft")
    can = []
    if now["dropped"]:
        can = []
    else:
        if now["stage"] == "draft":
            can.append("approve")
        if now["stage"] == "approved":
            can += ["filmed", "reopen"]
        if now["stage"] in ("idea", "draft", "approved", "recorded"):
            can.append("edit")
        if now["stage"] in ("draft", "approved") and not sent:
            can.append("send_back")
        can.append("drop")
    if standing:
        can.append("undo")
    seen = json.dumps([base, len(decisions)], sort_keys=True, ensure_ascii=True)
    now.update(rev=hashlib.sha256(seen.encode("ascii")).hexdigest()[:16], can=can, is_sent_back=sent,
               last=standing[-1]["action"] if standing else "")
    return now


def _by_item(decisions):
    out = {}
    for d in decisions:
        out.setdefault(d["item"], []).append(d)
    return out


def items(brand):
    """Every brought-in item as it stands now, in the order it was brought in. Dropped ones are included,
    with "dropped" true. Raises StudioError when the record cannot be read."""
    brand = as_brand(brand)
    mine = _by_item(_record(brand, DECISIONS, _decision_problem, unique=False))
    return [_state(row, mine.get(row["id"], [])) for row in _record(brand, WORK, _item_problem)]


def item(brand, item_id):
    for one in items(brand):
        if one["id"] == item_id:
            return one
    raise StudioError("That item is not among the work brought in from before.")


def events(brand):
    """What happened to brought-in work, here and before, newest first: {"at", "what", "title", "who", "note"}.
    One from before also has its own "id", "items", "titles", "by" and "undoes"."""
    brand = as_brand(brand)
    titles = {row["id"]: row["title"] or row["id"] for row in _record(brand, WORK, _item_problem)}

    def title(ids):
        said = ", ".join(titles.get(i, i) for i in ids[:3])
        return said + (" and %d more" % (len(ids) - 3) if len(ids) > 3 else "")

    out = [{"at": e["at"], "what": e["what"], "title": title(e["items"]), "who": e.get("who", ""),
            "note": e.get("note", ""), "id": e["id"], "items": e["items"], "titles": [titles.get(i, i) for i in e["items"]],
            "by": e.get("by", ""), "undoes": e.get("undoes", "")} for e in _record(brand, HISTORY, _event_problem)]
    out += [{"at": d["at"], "what": d["action"], "title": title([d["item"]]), "who": d.get("who", ""),
             "note": d["note"]} for d in _record(brand, DECISIONS, _decision_problem, unique=False)]

    def when(e):
        try:
            t = datetime.fromisoformat(e["at"].replace("Z", "+00:00"))
        except ValueError:
            return datetime.min.replace(tzinfo=timezone.utc)
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)

    return sorted(reversed(out), key=when, reverse=True)    # reversed first: of two at one time, the later line leads


# ----------------------------------------------------------------------------- a person's click
def decide(brand, item_id, rev, action, words=None, note="", opening=None):
    """Record one thing a person pressed and return the item as it now stands. Raises Refusal, with the
    fresh item, when `rev` is not what is on disk or the action is not on offer."""
    brand = as_brand(brand)
    if not isinstance(item_id, str) or not isinstance(note, str) or not isinstance(action, str):
        raise Refusal("That did not arrive in the shape the board sends. Nothing was changed.")
    with _Lock(brand):
        now = item(brand, item_id)
        if rev != now["rev"]:
            raise Refusal("This changed after the page showed it to you, so nothing was saved. "
                          "Here it is as it stands now.", 409, item=now)
        if action == "restore" or action not in now["can"]:
            raise Refusal("That is not something you can do with this one right now. Nothing was changed.",
                          409, item=now)
        after = now["words"]
        if action == "send_back" and not note.strip():
            raise Refusal("Say what should be different, then send it back. Nothing was changed.", item=now)
        if action == "edit":
            same = opening is None or opening == now.get("opening", "")
            if not isinstance(words, str) or not isinstance(opening, (str, type(None))) or (words == now["words"] and same):
                raise Refusal("Nothing was changed.", item=now)
            after = words
        rows = _record(brand, DECISIONS, _decision_problem, unique=False)
        rows.append({"at": _now(), "item": item_id, "action": action, "before": now["words"], "after": after,
                     "note": note.strip() if action == "send_back" else "", "who": "person"})
        if action == "edit" and opening is not None:
            rows[-1]["opening"] = opening
        if action == "undo":                                 # the words go back, and the line says so
            rows[-1]["after"] = _state(next(r for r in _record(brand, WORK, _item_problem) if r["id"] == item_id),
                                       [d for d in rows if d["item"] == item_id])["words"]
        try:
            json.dumps(rows[-1], ensure_ascii=False).encode("utf-8")
        except UnicodeError:
            raise Refusal("Those words hold a character that cannot be saved. Nothing was changed.", item=now)
        _save(brand, DECISIONS, rows)
        if now["kind"] in ("script", "post") and "edit" in (action, now["last"] if action == "undo" else ""):
            edits.record(brand, now["kind"], "from before, %s" % item_id, now["words"], rows[-1]["after"])
        return item(brand, item_id)


def take_back(brand, event_id):
    """Undo one thing the earlier system recorded: each item goes back to how it was before it. Returns the event.
    Raises Refusal when something newer happened to every item it was about."""
    brand = as_brand(brand)
    with _Lock(brand):
        past = _record(brand, HISTORY, _event_problem)
        event = next((e for e in past if e["id"] == event_id and e["what"] != "undo"), None)
        if not event:
            raise Refusal("That is not something that can be undone here. Nothing was changed.", 404)
        undone = {e.get("undoes") for e in past if e.get("undoes")}
        if event_id in undone:
            raise Refusal("That is already undone.", 409)
        yes = {i for e in past if e["what"] == "approve" and e["id"] not in undone for i in e["items"]}
        here, rows, changes = {i["id"]: i for i in items(brand)}, [], True
        for item_id in event["items"]:
            now = here.get(item_id)
            if not now:
                continue
            what = event["what"]
            if what == "approve":
                fits, to = now["stage"] == "approved", {"stage": "draft", "approved_at": ""}
            elif what == "filmed":
                fits, to = now["stage"] == "recorded", {"stage": "approved" if item_id in yes else "draft"}
            elif what == "reopen":
                fits, to = now["stage"] == "draft", {"stage": "approved", "sent_back": ""}
            elif what == "send_back":
                fits, to = now["is_sent_back"], {"sent_back": ""}
            elif what == "drop":
                fits, to = now["dropped"], {"dropped": False}
            else:                                            # it changed no item, so only the record of it is undone
                changes = False
                break
            if fits and (what == "drop" or not now["dropped"]):
                rows.append({"at": _now(), "item": item_id, "action": "restore", "to": to, "before": now["words"],
                             "after": now["words"], "note": "", "who": "person"})
        if changes and not rows:
            raise Refusal("Something newer happened to this one, so there is nothing to put back. Nothing was changed.", 409)
        if rows:
            _save(brand, DECISIONS, _record(brand, DECISIONS, _decision_problem, unique=False) + rows)
        return event


# ----------------------------------------------------------------------------- bringing in
def _sort(have, given, keep):
    """given rows against the ones already here: {"new": [...], "same": [...], "changed": [...], "kept": [...]}."""
    old = {r["id"]: r for r in have}
    out = {"new": [], "same": [], "changed": [], "kept": []}
    for n, row in given:
        was = old.get(row["id"])
        key = "new" if was is None else "same" if was == row else "kept" if row["id"] in keep else "changed"
        out[key].append((n, row))
    return out


def _merged(have, sorted_rows):
    """Nothing already here is ever taken out."""
    changed = {r["id"]: r for _n, r in sorted_rows["changed"]}
    return [changed.get(r["id"], r) for r in have] + [r for _n, r in sorted_rows["new"]]


def bring_in(brand, work, history=None, confirm=False):
    """What bringing these files in would do, and with confirm=True, do it. Any bad line in either file
    refuses both. Returns {"refused": [(file, line, why)], "work": sorted rows, "history": ..., "wrote": bool}."""
    brand = as_brand(brand)
    refused, given = [], {}
    for name, path, problem in (("work", work, _item_problem), ("history", history, _event_problem)):
        if path is None:
            given[name] = []
            continue
        try:
            given[name], bad = _parse(path, problem)
        except UnicodeError:
            raise StudioError("The %s file is not saved as UTF-8 text, so nothing was read from it." % name)
        except OSError:
            raise StudioError("The %s file could not be found or opened: %s" % (name, path))
        refused += [(name, n, why) for n, why in bad]
    report = {"refused": refused, "wrote": False}
    if refused:
        return report

    def look():
        have = _record(brand, WORK, _item_problem)
        past = _record(brand, HISTORY, _event_problem)
        decided = _by_item(_record(brand, DECISIONS, _decision_problem, unique=False))
        report["work"] = _sort(have, given["work"], {i for i, d in decided.items() if _standing(d)})
        report["history"] = _sort(past, given["history"], {r["id"] for r in past})     # history is never rewritten
        report["here"] = len(have)
        return have, past

    if not confirm:
        look()
        return report
    with _Lock(brand):
        have, past = look()
        if report["history"]["new"]:
            _save(brand, HISTORY, _merged(past, report["history"]))
        if report["work"]["new"] or report["work"]["changed"]:
            _save(brand, WORK, _merged(have, report["work"]))
        report["wrote"] = True
    return report


# ----------------------------------------------------------------------------- the command
USAGE = """python factory.py bring-in --brand <id> --work FILE [--history FILE]             say what it would do
python factory.py bring-in --brand <id> --work FILE [--history FILE] --confirm   do it"""


def _some(numbers, limit=20):
    said = ", ".join(str(n) for n in numbers[:limit])
    return said + (" and %d more" % (len(numbers) - limit) if len(numbers) > limit else "")


def cli_bring_in(args):
    opts, words, rc = bootstrap.read_options(args, "bring-in", USAGE, flags=("--confirm",),
                                             values=("--brand", "--work", "--history"))
    if rc is not None:
        return rc
    if words or not opts.get("--work"):
        print(USAGE)
        return 2
    try:
        brand = brands.load(opts.get("--brand"))
        report = bring_in(brand, opts["--work"], opts.get("--history"), "--confirm" in opts)
    except (brands.BrandError, StudioError) as e:
        print(str(e))
        return 1
    except OSError as e:
        print("A file could not be written (%s). Run the same command again; nothing is brought in twice."
              % type(e).__name__)
        return 1
    if report["refused"]:
        print("Nothing was brought in. These lines have to be put right first:")
        for name, n, why in report["refused"][:50]:
            print("  %s file, line %d: %s" % (name, n, why))
        if len(report["refused"]) > 50:
            print("  and %d more" % (len(report["refused"]) - 50))
        return 1
    work, history = report["work"], report["history"]
    rows = [r for key in ("new", "same", "changed", "kept") for _n, r in work[key]]
    print("Work for %s: %d in the file." % (brand.name, len(rows)))
    for title, field, known in (("By stage", "stage", STAGES), ("By kind", "kind", KINDS)):
        print("  %s: %s" % (title, ", ".join("%s %d" % (k, sum(r[field] == k for r in rows))
                                             for k in known if any(r[field] == k for r in rows)) or "nothing"))
    print("  New: %d. Already here and the same: %d." % (len(work["new"]), len(work["same"])))
    if work["changed"]:
        print("  Changed, and will take the file's version: %d (lines %s)."
              % (len(work["changed"]), _some([n for n, _r in work["changed"]])))
    if work["kept"]:
        print("  Changed in the file, but decided on or edited here, so left as they are: %d (lines %s)."
              % (len(work["kept"]), _some([n for n, _r in work["kept"]])))
    absent = report["here"] - len(work["same"]) - len(work["changed"]) - len(work["kept"])
    if absent:
        print("  Already here and not in this file: %d. They stay." % absent)
    extra = sorted({k for r in rows for k in r} - set(READ))
    if extra:
        print("  NOT shown here: %s. Only words and dates come across, so pictures and videos stay where they are."
              % ", ".join("'%s'" % k for k in extra))
    if opts.get("--history"):
        print("History: %d new, %d already here." % (len(history["new"]), len(history["same"]) + len(history["kept"])))
        if history["kept"]:
            print("  %d of those differ from what is here and were left as they are (lines %s)."
                  % (len(history["kept"]), _some([n for n, _r in history["kept"]])))
    print("Brought in. It is on the board." if report["wrote"] else
          "This was a preview and nothing was written. Add --confirm to bring it in.")
    return 0
