"""dm_funnel_sheets.py - the papers made from an approved plan: how to build it, how to test it, what must be true first.

Written so a person, or an AI that can use that person's signed-in browser, can follow them one step at a
time. The words to paste come from the plan and nowhere else. Every step that changes something people can
see is marked LIVE CHANGE and waits for its own yes. No code here signs in to anything.

The names of screens and settings come from the two tools' own help pages and, where marked, from
building it by hand. What nobody could confirm is listed at the end of each sheet instead of being passed off as known.
"""
from __future__ import annotations

from smf.addons import dm_funnel as F

HOURS_23 = 1380                 # minutes: inside the 24 hours, with room to spare


class _Sheet(object):
    def __init__(self, brand, plan):
        self.brand, self.plan, self.lines, self.n, self.live_n = brand, plan, [], 0, 0
        self.by_key = {p["key"]: p for p in F.pieces(brand, plan)}

    def head(self, text):
        self.lines += ["## %s" % text, ""]

    def say(self, text):
        self.lines += [text, ""]

    def step(self, text, *keys):
        self.n += 1
        self.lines += ["%d. %s" % (self.n, text), ""]
        for k in keys:
            p = self.by_key[k]
            self.lines += ["Exact words, \"%s\" (copy them, change nothing):" % p["title"], "", F.shown(p, self.brand), ""]

    def live(self, text):
        self.live_n += 1
        self.lines += ["> **LIVE CHANGE %d. Stop and ask first:** \"%s\"" % (self.live_n, text), ">",
                       "> Yes given by: ____________  When: ____________", ""]

    def keys(self, start):
        return [k for k in self.by_key if k.startswith(start)]

    def text(self):
        return "\n".join(self.lines).rstrip() + "\n"


def _spellings(word):
    return "`%s`, `%s`, `%s`" % (word, word.capitalize(), word.lower())


def _open(brand, plan, code, tool):
    s = _Sheet(brand, plan)
    who = plan["replies"]
    s.lines += ["# %s: build the message funnel in %s" % (brand.name, tool), "",
                "Made from the approved words, page code **%s**. If the plan changes, this sheet is out of date: make it again." % code, "",
                "Account: %s. Replies go to %s%s. Time to answer: %s." % (plan["account"], who["person"],
                " (or %s)" % who["backup"] if who["backup"] else "", who["within"]), ""]
    s.head("How to use this sheet")
    s.say("- One step at a time, in order. Build everything switched off (draft) first.\n"
          "- Copy the words exactly. If something does not fit or a screen looks different, stop and say so. Never shorten or reword.\n"
          "- **Signing in is always the person's own job.** Never ask for a password, and never type one.\n"
          "- Work only in %s's account. Check the account name on the screen before the first change and after every sign-in.\n"
          "- Every LIVE CHANGE needs its own yes, at that moment. A yes to one is not a yes to the next.\n"
          "- Leave everything else in the account alone." % brand.name)
    files = [g for g in plan["giveaways"] if g["file"]]
    if files:
        s.head("Before you start: the files")
        for g in files:
            s.step("Upload `%s` (inside the brand's folder) to %s's own file storage. Open the link it gives you in a private "
                   "window and check it is the right file. That link goes on the button for %s wherever this sheet says "
                   "\"the file\". Anyone with the link can open it." % (g["file"], tool, g["code"]))
    return s


def _silences(s):
    s.head("What must never be added")
    s.say("\n".join("- **%s:** %s" % r for r in F.SILENT_RULES) +
          "\n- No reminder, no \"still interested?\", no follow check, no tag that says anything about a person.")


def _tags(plan):
    return ", ".join("`%s`" % t for t in plan["tags"] + [g["code"] for g in plan["giveaways"]])


# ----------------------------------------------------------------------------- GoHighLevel
def _ghl(brand, plan, code):
    s, words = _open(brand, plan, code, F.TOOLS["gohighlevel"]), plan["words"]
    stops = ", ".join("`%s`" % w for w in words["stop"])
    public, choices = s.keys("public-reply"), s.keys("choice-")
    labels = ", ".join("`%s`" % x for x in s.by_key["opener"]["buttons"] + s.by_key["next-step"]["quick"])
    to_person = "tag `dm-needs-person`, and an internal notification to %s" % plan["replies"]["person"]

    s.head("A. Set up")
    s.step("Contact fields (Settings, Custom Fields), single line each: `DM Stage`, `DM Giveaway`, `DM Tries`, `DM Consent`. They hold "
           "only the plain codes in this sheet, never anything about the person.")
    s.step("Tags: %s." % _tags(plan))
    s.step("Contact settings: duplicate contacts are not allowed, so someone who gives an email we already have stays one contact.")
    s.live("I am about to switch on messaging and automation for %s in GoHighLevel's Instagram settings. OK?" % plan["account"])
    s.step("Settings, Integrations, Instagram: switch on messaging and automation for this account, and save.")

    s.head("B. Automation 1, \"Funnel: stop and people\" (draft)")
    s.say("It has no waits in it, so it always hears someone who says stop, whatever else is running.")
    s.step("Trigger: Customer Replied, reply channel Instagram. Allow re-entry: on. Stop on response: off.")
    s.step("First check: the whole message is one of %s, in any capitals. Then: take the contact out of automations 2 and 3, set `DM Stage` "
           "to `closed`, send the message below, add the tag `dm-stopped`, switch on Do Not Disturb for Instagram, end." % stops, "stop")
    s.step("Second check: the contact has the tag `dm-stopped`. Then: %s, end. Nothing automatic is sent." % to_person)
    s.step("Third check: the message is `%s`, in any capitals. Then: take them out of automations 2 and 3, set `DM Stage` to `closed`, send "
           "the message below, %s, end." % (words["person"], to_person), "person")
    s.step("Fourth check: the message is exactly one of the button labels (%s), or `DM Stage` is `waiting`. Then: end. Automations 2 and 3 "
           "deal with those." % labels)
    s.step("Everything else: %s. No automatic answer." % to_person)

    s.head("C. The giveaway steps, used in both automation 2 and automation 3")
    s.say("Build them once in automation 2 and copy them. In every one, the reply type is **Reply to DM**. Only the very first message "
          "is a reply to the comment. Each of these actions asks for a wait step; use 1 minute where nothing is being waited for, and lead "
          "both its branches to the same next step.")
    for g in plan["giveaways"]:
        s.step("If `DM Giveaway` is `%s`: Instagram Interactive Messenger, one button of the kind that opens a website. Add the tag `%s`."
               % (g["code"], g["code"]), "giveaway-%s" % g["code"])
    if "follow-ask" in s.by_key:
        s.step("Then the follow ask. Nothing waits for it and nothing depends on it.", "follow-ask")
    s.step("Then what comes next: Instagram Interactive Messenger with **quick replies**, not buttons. Wait %d minutes (23 hours). "
           "If they tap nothing: end, and send nothing." % HOURS_23, "next-step")
    for k in choices:
        s.step("Its branch \"%s\": one button that opens a website, then end." % (s.by_key[k]["title"].split(": ", 1)[1]), k)
    s.step("Its branch \"%s\": send the message below, %s, end." % (plan["person_choice"], to_person), "person")

    s.head("D. Automation 2, \"Funnel: emails\" (draft)")
    s.step("Trigger: Customer Replied, reply channel Instagram, `DM Stage` is `waiting`. Allow re-entry: on. Stop on response: off.")
    s.step("First check: the message is one of %s or `%s`. Then: end. Automation 1 has it." % (stops, words["person"]))
    s.step("If the message is `%s`, in any capitals: set `DM Stage` to `done`, then the giveaway steps." % words["skip"])
    s.step("If the message contains `@` and no space: put the message (`{{message.body}}`) in the contact's Email field, set `DM Consent` to "
           "`%s` and today's date (that code stands for the exact consent wording they saw), set `DM Stage` to `done`, then the giveaway steps."
           % F.consent_code(brand, plan))
    s.step("After that address is saved, start the emails the message promised, and only those. A promised copy has to really go out.")
    s.step("Anything else, the first time (`DM Tries` is `0`): set `DM Tries` to `1`, send the message below, end.", "email-wrong")
    s.step("Anything else, the second time: set `DM Stage` to `done`, %s, then the giveaway steps. They get what they were promised." % to_person)

    s.head("E. Automation 3, \"Funnel: comment\" (draft), one copy for each giveaway")
    for g in plan["giveaways"]:
        got = [k["word"] for k in plan["keywords"] if k["giveaway"] == g["code"] and k["state"] != "retired"]
        s.say("- Copy for `%s` (%s): %s" % (g["code"], g["name"], "; ".join("%s as %s" % (w, _spellings(w)) for w in got) or "no word yet"))
    s.step("Trigger: Instagram Comment(s) On A Post. The page is %s, the post is the quiet test post for now, the comment is an **exact match** "
           "on each spelling above, and only first-level comments count. Allow re-entry: on. Stop on response: off." % plan["account"])
    s.step("If the contact has the tag `dm-stopped`: end.")
    s.step("Reply In Comments, with these versions taking turns:", *public)
    s.step("Instagram Interactive Messenger, reply type **Reply to Comment via DM**, one button that performs an action (not one that opens a "
           "website). Wait %d minutes (23 hours). If they do not tap: end. Nothing more is sent, ever." % HOURS_23, "opener")
    s.step("After the tap: add the tag `dm-funnel`, set `DM Giveaway` to this copy's code.")
    s.step("If the contact's Email field is filled: send the message below, then the giveaway steps for this copy's giveaway.", "already-subscriber")
    s.step("If it is empty: set `DM Tries` to `0` and `DM Stage` to `waiting` **before** the message, so a quick answer is not missed. Send the "
           "message below as Reply to DM with no button, then end.", "email-ask")

    s.head("F. Check before anything is switched on")
    s.step("Open every message step again. Only the first message is \"Reply to Comment via DM\". Every other is \"Reply to DM\" (new steps start "
           "on the wrong one).")
    s.step("Read every wait: 23 hours is %d, in minutes. Read every link by opening it." % HOURS_23)
    s.step("No other tool may answer the same comments: Instagram allows one private message per comment, from all tools together.")

    s.head("G. Switch on for the test post only")
    s.live("I am about to switch on automation 1, then 2, then 3, on one quiet post that nobody is being sent to. From then on, anyone who "
           "comments the word there gets these messages. OK?")
    s.step("Publish automation 1, then 2, then 3. In that order, so whatever catches a reply is ready before anyone is asked for one.")
    s.step("Run the test script. If anything fails, switch automation 3 off first, then fix it.")
    _per_post(s, plan, "add this post as another trigger on automation 3 for its giveaway (GoHighLevel can only pick a post that is already "
                       "published; a post can also be given by its link)")
    s.head("I. To pause everything")
    s.live("I am about to switch the funnel off. People who comment will get nothing until it is back on. OK?")
    s.step("Switch automation 3 off first, then 2. Leave automation 1 on, so STOP is still heard.")
    _silences(s)
    s.head("Not confirmed anywhere official: watch these in the test")
    s.say("- GoHighLevel shows 2 buttons at most on an Instagram message. This comes from its users and from building it, not from a help page. "
          "This flow never needs more than one.\n"
          "- Whether an exact match cares about capitals. All three spellings are listed to be safe.\n"
          "- What happens to a tap that comes after the 23 hours.\n"
          "- Whether \"contains no space\" can be checked in one step. If not, check after saving that the Email field really holds an address.\n"
          "- Whether a tap on a button also counts as a reply. The fourth check in automation 1 is there in case it does.")
    return s.text()


# ----------------------------------------------------------------------------- ManyChat
def _manychat(brand, plan, code):
    s, words = _open(brand, plan, code, F.TOOLS["manychat"]), plan["words"]
    stops = ", ".join("`%s`" % w for w in words["stop"])
    person = "tag `dm-needs-person`, and a notification to %s" % plan["replies"]["person"]

    s.head("A. Set up")
    s.step("Tags: %s. One text field, `DM Consent`. Nothing else is stored about the person." % _tags(plan))
    s.live("I am about to connect %s to ManyChat, if it is not connected yet. You sign in yourself. OK?" % plan["account"])
    s.step("Connect the Instagram account. The person signs in and allows it.")

    s.head("B. Automation 1, \"Funnel: stop and people\" (draft)")
    s.step("Keywords trigger for Instagram: the message is %s. Then: add the tag `dm-stopped`, send the message below, and unsubscribe the "
           "contact from Instagram messages if ManyChat offers that action." % stops, "stop")
    s.step("Keywords trigger for Instagram: the message is `%s`. Then: send the message below, %s." % (words["person"], person), "person")
    s.step("The reply for anything not recognised (Default Reply) sends no message. It only does this: %s." % person)

    s.head("C. Automation 2, \"Funnel: comment\" (draft), one copy for each giveaway")
    for g in plan["giveaways"]:
        got = [k["word"] for k in plan["keywords"] if k["giveaway"] == g["code"] and k["state"] != "retired"]
        s.say("- Copy for `%s` (%s): %s" % (g["code"], g["name"], ", ".join("`%s`" % w for w in got) or "no word yet"))
    s.step("Trigger: Instagram Post and Reel Comments, on **a specific post or reel** (the quiet test post for now), only comments with the words "
           "above. Not \"all posts\", or old posts start answering too.")
    s.step("Public replies under the comment, taking turns:", *s.keys("public-reply"))
    s.step("If the contact has the tag `dm-stopped`: stop here.")
    s.step("The first message: choose **Send as a Private Reply**. It may hold one text block and its button, and nothing else: no question block, no "
           "delay, no next step except from the button. The button leads to the next step here; it does not open a website.", "opener")
    s.step("After the tap: add the tag `dm-funnel`. If the contact already has an email, send this and go to the giveaway:", "already-subscriber")
    s.step("If not, ask with a Data Collection block, reply type Email, saved in the contact's email:", "email-ask")
    s.step("When a good address comes in: set `DM Consent` to `%s` and today's date (that code stands for the exact consent wording they saw), then the "
           "giveaway." % F.consent_code(brand, plan))
    s.step("After that address is saved, start the emails the message promised, and only those. If another service sends them, the address "
           "has to reach it by itself.")
    s.step("When it is not an address: send this once. After a second wrong one, %s, and go to the giveaway anyway." % person, "email-wrong")
    s.step("When they type `%s`: go to the giveaway with no email saved. If the block has a skip button, its words must be `%s` too." % (words["skip"], words["skip"]))
    for g in plan["giveaways"]:
        s.step("The giveaway, in the copy for `%s`: a text block with one button that opens a website. Add the tag `%s`." % (g["code"], g["code"]),
               "giveaway-%s" % g["code"])
    if "follow-ask" in s.by_key:
        s.step("Then the follow ask. No condition, no follower check, nothing depends on it.", "follow-ask")
    s.step("Then what comes next: a text block with **quick replies**. One block cannot have both quick replies and buttons. If they tap nothing: "
           "nothing is sent.", "next-step")
    for k in s.keys("choice-"):
        s.step("The quick reply \"%s\" leads to this, with one button that opens a website:" % s.by_key[k]["title"].split(": ", 1)[1], k)
    s.step("The quick reply \"%s\" leads to the message for a person, then: %s." % (plan["person_choice"], person), "person")

    s.head("D. Check before anything is switched on")
    s.step("Preview every message on a phone. Open every link.")
    s.step("No other tool may answer the same comments: Instagram allows one private message per comment, from all tools together.")
    s.head("E. Switch on for the test post only")
    s.live("I am about to set automation 1 live, then 2, on one quiet post that nobody is being sent to. From then on, anyone who comments the "
           "word there gets these messages. OK?")
    s.step("Set automation 1 live, then 2.")
    s.step("Run the test script. If anything fails, switch automation 2 off first, then fix it.")
    _per_post(s, plan, "add this post to automation 2 for its giveaway, as another trigger on a specific post")
    s.head("G. To pause everything")
    s.live("I am about to switch the funnel off. People who comment will get nothing until it is back on. OK?")
    s.step("Switch automation 2 off. Leave automation 1 on, so STOP is still heard.")
    _silences(s)
    s.head("Not confirmed: watch these in the test")
    s.say("- How the Data Collection block behaves on Instagram: its own retry message, its skip button, and whether a typed STOP or `%s` gets "
          "through while it waits. If STOP does not get through, this cannot go live as it is.\n"
          "- Whether ManyChat stops a contact on Instagram by itself when they type STOP. The tag `dm-stopped` is the safeguard.\n"
          "- Which plan includes each of these blocks. Look at the price page before paying." % words["skip"])
    return s.text()


def _per_post(s, plan, how):
    s.head("%s. Each new post" % ("H" if plan["tool"] == "gohighlevel" else "F"))
    s.say("Only after the test script and every gate have passed. A post gets many of its comments early, and the automation answers only "
          "comments made after it starts watching. So do this within minutes of publishing.")
    s.live("I am about to make the automation answer the word on this new post: (link). OK?")
    s.step("In the tool, %s. Check the word and the giveaway match what the post promises." % how)
    s.step("Write down two times: when the post went out, and when the automation started watching it.")
    s.step("Comments with the word from between those two times got nothing. Answer each by hand: a public reply, and one private message with "
           "the approved first message. Instagram allows a private message for 7 days after the comment.")
    s.step("Look at the first real comments within the hour: each has a public reply and got its message.")


def build_sheet(brand, plan, code):
    return {"gohighlevel": _ghl, "manychat": _manychat}[plan["tool"]](brand, plan, code)


# ----------------------------------------------------------------------------- the test
def tests(brand, plan):
    """[(id, what to do, what must happen)], one for every branch of the flow."""
    w, p = plan["words"], {x["key"]: x for x in F.pieces(brand, plan)}
    word = next((k["word"] for k in plan["keywords"] if k["state"] != "retired"), "the word")
    person, tap = plan["replies"]["person"], p["opener"]["buttons"][0]
    rows = [
        ("comment", "From the test account, comment %s on the test post." % word,
         "A public reply appears. One message arrives, with the approved words and a button and no link. Look in message requests too."),
        ("small-letters", "From another test account, comment %s in small letters." % word.lower(), "The same as above."),
        ("no-tap", "From an account that got the first message, do not tap. Look again after a day.", "Nothing more ever arrives."),
        ("tap", "Tap \"%s\"." % tap, "The email message arrives, word for word, with the reason, the consent line and %s." % w["skip"]),
        ("good-email", "Type a real test email address.", "The giveaway arrives. The address is in the contact's email field, not only in the chat."),
        ("wrong-email", "On a fresh run, type abc, then abc again.", "First the \"not an email\" message. The second time the giveaway arrives anyway."),
        ("skip", "On a fresh run, type %s." % w["skip"], "The giveaway arrives. No email is saved."),
        ("already-subscriber", "Comment on another post from an account whose email is saved.", "No email question. The giveaway arrives."),
    ]
    rows += [("open-%s" % g["code"], "Open the giveaway \"%s\" on a phone, signed out of everything." % g["name"],
              "The right thing opens, complete, and is what the post promised.") for g in plan["giveaways"]]
    if "follow-ask" in p:
        rows.append(("follow", "Ignore the follow ask.", "The next message arrives all the same."))
    rows += [("choice-%s" % c["offer"], "Tap \"%s\"." % c["label"], "Its message arrives and the button opens the right page.") for c in plan["choices"]]
    return rows + [
        ("person", "Type %s, and on another run tap \"%s\"." % (w["person"], plan["person_choice"]),
         "The person message arrives. %s is told, and answers from the inbox." % person),
        ("question", "Type an ordinary question.", "No automatic answer. %s is told." % person),
        ("stop-early", "On a fresh run, type %s when asked for the email." % w["stop"][0], "One confirmation. Then nothing, not even after typing an email."),
        ("stop-late", "On a fresh run, type %s after the giveaway, then comment the word on another post." % w["stop"][0],
         "One confirmation, and no private message after the new comment."),
        ("after-24-hours", "Leave a finished chat alone for more than a day.", "Nothing automatic arrives."),
    ]


def gates(brand, plan):
    """What has to be true besides the tests. Same sheet, same "pass"."""
    who = plan["replies"]["person"]
    rows = [
        ("gate-person", "%s can open the inbox, gets the notification, and has agreed to answer %s." % (who, plan["replies"]["within"]), "Seen, not assumed."),
        ("gate-one-tool", "No other tool or built-in auto-reply answers comments on this account.", "Checked in the account's settings."),
        ("gate-email", "The emails people are promised exist, with an unsubscribe link and the business's postal address.", "A test email arrived."),
        ("gate-privacy", "The website has a privacy page that covers collecting emails by message.", "Opened."),
        ("gate-pause", "Somebody besides the builder knows how to switch it off.", "They did it once."),
        ("gate-yes", "The owner has seen the whole test and says it can go live.", "Their name is in the notes."),
    ]
    if (brand.data.get("business") or {}).get("regulated") not in (None, "", "none"):
        rows.insert(5, ("gate-regulated", "%s has read the messages and the giveaway, and has checked the platform's own rules for this field."
                        % ((brand.data.get("compliance") or {}).get("sign_off_by") or "The person who signs off"), "Their name is in the notes."))
    return rows


def test_script(brand, plan, code):
    out = ["# %s: test the message funnel" % brand.name, "", "For page code **%s**. If any message changes, the tests start again." % code, "",
           "## Before you start", "",
           "- Use an account with no role on %s, that has never written to it. Friends' accounts are fine, if they know." % plan["account"],
           "- The trigger works on an account's first comment on a post. A **fresh run** below means another account, or another quiet post.",
           "- Use a phone. Instagram does not show the tap choices on a computer.",
           "- Fill in `%s` as you go: `pass` or `fail`, the account, the date. A test nobody ran stays empty. An empty one is not a pass."
           % ("test-results-%s.csv" % code), "", "## The tests", ""]
    for i, do, must in tests(brand, plan):
        out += ["### %s" % i, "", "**Do:** %s" % do, "", "**Must happen:** %s" % must, ""]
    out += ["## The gates before anyone is told to comment", ""] + ["- `%s`: %s %s" % r for r in gates(brand, plan)]
    return "\n".join(out) + "\n"
