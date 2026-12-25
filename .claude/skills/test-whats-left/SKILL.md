---
name: test-whats-left
description: Walk the person through every part of the Social Media Factory that has not been tried on something real yet - a real post, a real calendar, YouTube, a phone, a shared folder, a job that runs by itself - one at a time, write down what they saw, and fix or note what failed. Use when they say "let's test what's left", "what haven't we tested", "test it on my real account", "does this really work", "try it for real", "what still needs testing", "that test passed", "that didn't work, write it down", or before they rely on posting for the first time. Says the cost and the live effect first, and does nothing live without a yes to that one step.
---

# Test what's left

The automatic tests use made-up accounts. This is the other half: each part run once on something real, with the
person looking at the result. You run the commands. They look, and they say whether it worked.

## The rules of this conversation

- **One test at a time.** Finish it and write it down before you name the next one.
- **Cost and live effect first,** in one or two sentences, before you do anything. "This books one real post for
  Thursday. It costs nothing. We take it back in the test after next. Shall I?"
- **A yes covers one step.** Every command ending in `--confirm` needs its own yes, after they have heard what the
  preview says. "Let's test everything" is not a yes to any of them.
- **Only the person decides that it passed.** Never record a pass from a command's own message, and never because
  they stopped answering. Ask what they saw.
- **Not looked at is not passed.** If they cannot look now, leave the test as it is and say when to look.
- **Always name the brand.** Results for one brand say nothing about another.

## 1. Where things stand

`factory.py live-tests --brand <id>` lists every test in order, with its result, the day and the note, and names the
next one. Tell them how many are left and what the next one is. Do not read out the whole list unless they ask.

Keep the order: what the public could see first, then YouTube, then the tools on this computer, then add-ons, and
jobs that run by themselves last. They may pick another. If that one needs an earlier test, say so.

A test for something they do not have or never use (no Mac, no Edits app, no message funnel) is offered once, then
written down as skipped with their reason.

## 2. One test

1. `factory.py live-tests --brand <id> <test>` shows it in full. Read it yourself. Never paste it.
2. Tell them why it matters, what it costs, what it changes on a live account, and how it is undone.
3. Check what it needs. For keys use `factory.py status`; for everything else ask. If something is missing, say
   what, and offer to set it up or go on to the next test.
4. Ask for the yes. Then follow the steps in order. The skill that owns the work has the detail (**post**,
   **youtube-video**, **make-clips** and so on): follow its rules too. Words in `<...>` are yours to fill in.
5. Stop at every preview, say what it would do, and wait.
6. **Look at the real result together:** the post on the calendar, the video on the phone, the file in the other
   person's folder. Open pictures yourself as well when you can. Say what a pass looks like, then ask what they see.

Some tests take a day or more. Say what to look at and when, and offer the next test that does not depend on it.
Leave the first one untested until somebody has looked.

## 3. Write it down

`factory.py live-tests --brand <id> <test> --record passed --note "<what they saw>"`

Or `failed`, or `skipped`. The note is their words, with the numbers and times the test asks for. Never put a key,
a password or a customer's details in it. Results stay on this computer. Earlier ones are kept, so a pass after a
failure still shows the failure.

## 4. When it fails

1. **Make it safe first.** If something wrong is public or about to be, undo it now, with their yes: "To undo it" in
   the test says how. If a send or a move came back unclear, never send again: follow the **post** skill.
2. Record it as failed, with exactly what happened.
3. Find the cause. The test names the files and skills to look in first. Read the real message, and separate the
   three kinds:
   - **A setting, a key or a sign-in.** Put it right with them and run the same test again.
   - **The outside service changed or refused.** Say so plainly and use the way that does not need it, such as the
     ready-to-post folder.
   - **A fault in the Social Media Factory.** Tell them in one sentence. If they want it fixed here, follow the part
     of `AGENTS.md` about changing the Social Media Factory itself: a test that shows the fault, the smallest fix, and
     the usual review. Otherwise write it down and follow `HELP.md` to report it. Never weaken a safety check to get a pass.
4. Until it passes, say which feature not to rely on, and what to use instead.
5. After a fix, run the whole test again. A fix is not a pass.

## 5. Jobs that run by themselves

Last, and only if they want the job at all. **The same job must never run in two places:** ask about their other
computers, and about any other tool or system that already does it, and turn that one off first. The next day, look
whether it really ran. If they do not want to keep it, turn it off again.

## When you stop

Say in a few lines what passed, what failed and what you did about it, what is waiting for a day to pass, and the next
test. If a test left something behind, such as a booked post, a job or a shortcut, name it and ask whether it stays.
