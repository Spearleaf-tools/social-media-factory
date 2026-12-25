"""live_tests.py - what still has to be tried on something real, and what happened when it was.

    python factory.py live-tests --brand maple-and-main                      the list, and the next one
    python factory.py live-tests --brand maple-and-main book-one-post        one test in full

The tests themselves are in smf/live_tests.json. This NEVER runs one: the live step is an ordinary command
with its own preview, its own --confirm and the person's own yes. It also never decides a result. A result is
what a person saw, in the note they are asked for.

Results go in .factory/live-tests.jsonl, which only ever grows, so a pass after a failure keeps the failure.
They stay on this computer on purpose: a brand's folder can travel to another one (save-brand), and a pass on
this computer says nothing about that one. `scope` in the data file says whether a result also belongs to one brand.
"""
from __future__ import annotations

import json
import os
from datetime import datetime

from smf import bootstrap, brands, keys
from smf.posting import state
from smf.posting.ledger import LedgerError

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "live_tests.json")
LOG = os.path.join(bootstrap.STATE_DIR, "live-tests.jsonl")
RESULTS = ("passed", "failed", "skipped")
NOT_TESTED = "not tested"

USAGE = """python factory.py live-tests --brand <id>                 every test on something real, and where each one stands
python factory.py live-tests --brand <id> <test>          one test in full: the cost, the steps, how to undo it
python factory.py live-tests --brand <id> <test> --record passed --note "what the person saw"
                                                          write down a result: passed, failed or skipped

It never runs a test and never decides a result. Results stay on this computer, and earlier ones are kept."""


def load():
    with open(DATA, "r", encoding="utf-8") as f:
        return json.load(f)


def history(item, brand_id, rows):
    """This item's results on this computer, oldest first. A brand's results never count for another brand."""
    return [r for r in rows if r.get("item") == item["id"] and r.get("result") in RESULTS
            and (item["scope"] == "computer" or r.get("brand") == brand_id)]


def standing(item, brand_id, rows):
    past = history(item, brand_id, rows)
    return past[-1]["result"] if past else NOT_TESTED


def record(item, brand_id, result, note):
    """Add one result. What was there before stays."""
    row = {"at": datetime.now().strftime("%Y-%m-%d %H:%M"), "item": item["id"], "brand": brand_id, "result": result,
           "note": " ".join(keys.redact(note).split())}
    state.append_lines(LOG, [row])
    return row


def _said(row):
    return "%s on %s: %s" % (row["result"], row.get("at", "a day not written down"), row.get("note") or "no note")


def _list(data, brand, rows):
    found = {i["id"]: standing(i, brand.id, rows) for i in data["items"]}
    count = [sum(1 for s in found.values() if s == want) for want in (NOT_TESTED,) + RESULTS]
    print("Tests on something real, for %s on this computer: %d not tested, %d passed, %d failed, %d skipped."
          % ((brand.name,) + tuple(count)))
    for group in data["groups"]:
        print("\n%s" % group["name"])
        for i in data["items"]:
            if i["group"] == group["id"]:
                print("  [%s] %s (%s)" % (found[i["id"]], i["name"], i["id"]))
                past = history(i, brand.id, rows)
                if past:
                    print("      %s" % _said(past[-1]))
    for want, words in ((NOT_TESTED, "Next"), ("failed", "Everything else is done. Still failing")):
        left = [i for i in data["items"] if found[i["id"]] == want]
        if left:
            print("\n%s: %s (%s)" % (words, left[0]["name"], left[0]["id"]))
            return
    print("\nNothing is left to test.")


def _show(item, brand, rows):
    def here(text):
        return text.replace("--brand <id>", "--brand " + brand.id)

    print("%s (%s)\nWhere it stands: %s" % (item["name"], item["id"], standing(item, brand.id, rows)))
    print("\nWhy it matters: %s\nWhat it costs: %s\nWhat it changes: %s" % (item["why"], item["cost"], item["changes"]))
    print("\nWhat it needs:")
    for need in item["needs"]:
        print("  - %s" % need)
    print("\nSteps:")
    for n, step in enumerate(item["steps"], 1):
        print("  %d. %s: %s" % (n, "The person" if "person" in step else "Your AI", step.get("person") or step["ai"]))
        if step.get("run"):
            print("     %s%s" % ("ONLY AFTER THEIR YES TO THIS ONE: " if "--confirm" in step["run"] else "",
                                 here(step["run"])))
    print("\nIt passed when: %s\nTo undo it: %s" % (item["pass"], here(item["undo"])))
    print("\nIf it fails: %s\nLook first in: %s" % (here(item["if_fails"]["say"]), ", ".join(item["if_fails"]["look"])))
    past = history(item, brand.id, rows)
    if past:
        print("\nWhat happened before:")
        for row in past:
            print("  %s" % _said(row))


def cli_live_tests(args):
    opts, words, rc = bootstrap.read_options(args, "live-tests", USAGE, values=("--brand", "--record", "--note"), words=True)
    if rc is not None:
        return rc
    result, note = opts.get("--record"), (opts.get("--note") or "").strip()
    try:
        brand = brands.load(opts.get("--brand"), allow_invalid=True)
        data = load()
        item = next((i for i in data["items"] if words == [i["id"]]), None)
        if words and not item:
            print("There is no test called '%s'. Nothing was written down. The tests are: %s."
                  % (" ".join(words), ", ".join(i["id"] for i in data["items"])))
            return 2
        if (result or note) and not (item and result in RESULTS and note):
            print("Nothing was written down. To record a result, name one test, add --record with passed, failed or "
                  "skipped, and --note with what the person saw (or why it was skipped).")
            return 2
        if result:
            print("Written down for %s, %s." % (item["name"], _said(record(item, brand.id, result, note))))
            return 0
        rows, unreadable = state.read_lines(LOG)
    except (brands.BrandError, state.StateError, LedgerError) as e:
        print(str(e))
        return 1
    except OSError as e:
        print("The record of these tests could not be read or written (%s). Nothing was changed." % type(e).__name__)
        return 1
    if unreadable:
        print("%d line(s) in the record of results could not be read, so a test below may have a result that is not "
              "shown.\n" % unreadable)
    if item:
        _show(item, brand, rows)
    else:
        _list(data, brand, rows)
    return 0
