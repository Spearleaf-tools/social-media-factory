"""cli.py - verbs that run inside (or, for status/doctor, possibly outside) the Social Media Factory's Python."""
from __future__ import annotations

VERBS = {
    "status": ("smf.status", "main", "what is ready and what to do next"),
    "doctor": ("smf.doctor", "main", "prove the installed pieces work"),
    "live-tests": ("smf.live_tests", "cli_live_tests", "what still has to be tried on something real: list, one test in full, record what happened"),
    "guide": ("smf.guide", "main", "write GUIDE.md from the feature table (--check to verify it is current)"),
    "new-brand": ("smf.brands", "cli_new", "create a complete, empty brand"),
    "update-brand": ("smf.brands", "cli_update", "merge changed answers into a brand's settings"),
    "check-brand": ("smf.brands", "cli_check", "is a brand's settings file complete and sane"),
    "onboard-page": ("smf.onboarding_page.cli", "cli_onboard_page", "onboarding on its own page on this computer; --wait, --status, --result, --stop for the hand-off"),
    "backup": ("smf.backup", "main", "a brand's own private home online: which brands have one, save to it, bring a brand from it"),
    "checklist": ("smf.checklist", "main", "the accounts and keys this brand needs, and which are done"),
    "sync-brand": ("smf.brands", "cli_sync", "derive the tools' settings from brand-master.json"),
    "plan": ("smf.studio.writing_cli", "cli_plan", "plan a batch: jobs, hooks, shapes, visuals and calls to action"),
    "topics": ("smf.studio.writing_cli", "cli_topics", "planning inputs and the topic bank: inputs, list, add, approve, cut, revise, check"),
    "contract": ("smf.studio.writing_cli", "cli_contract", "the brief one post is written from"),
    "validate-draft": ("smf.studio.writing_cli", "cli_validate", "check a draft: rules, facts, repeats, takeaway"),
    "facts": ("smf.studio.writing_cli", "cli_facts", "the brand's verified facts: list, add"),
    "journal": ("smf.studio.writing_cli", "cli_journal", "the owner's thinking journal, word for word: add, list, private, public"),
    "posts": ("smf.studio.batch_cli", "main", "put checked drafts into a batch: add, attach, check, schedule, list"),
    "scripts": ("smf.scripts.scripts_cli", "cli_scripts", "short-form video scripts: menu, pitch, approve, check, teleprompter, index, audit"),
    "shoot": ("smf.shoot.cli", "cli_shoot", "the filming sheet for one day: status, make, takes, filmed"),
    "research": ("smf.research.research_cli", "cli_research", "find out what is working and what people are asking for"),
    "library": ("smf.studio.library_cli", "cli_library", "a private shelf of sources to learn from: add, list, search, connect, disconnect"),
    "feedback": ("smf.studio.library_cli", "cli_feedback", "craft feedback on a script or post, every library quote checked: prepare, check"),
    "claims": ("smf.studio.claims_cli", "cli_claims", "does a draft agree with everything the person says elsewhere: record, positions, prepare, check, decide, log"),
    "youtube": ("smf.youtube.youtube_cli", "cli_youtube", "long-form YouTube: titles, thumbnail, structure, description, deck, teleprompter, question slate"),
    "review": ("smf.studio.review_cli", "cli_review", "open the review page for one brand's posts"),
    "bring-in": ("smf.studio.earlier", "cli_bring_in", "scripts, ideas and clips from another system, with their exact words (a preview, unless --confirm)"),
    "board": ("smf.studio.review_cli", "cli_board", "open the board: everything one brand is making, on one page"),
    "boards": ("smf.board_all.server", "cli_boards", "open one page for every brand on this computer, or keep it always on"),
    "pillars": ("smf.board_all.pillars", "cli_pillars", "what a brand wants to be known for, and the topics inside each: show the table, --save, --suggest"),
    "map": ("smf.board_all.map_view", "cli_map", "sort a brand's posts by what they are about, for the Topics map on the Explore page: --to-sort, --save"),
    "export": ("smf.studio.review_cli", "cli_export", "write approved posts to a ready-to-post folder"),
    "deliver": ("smf.addons.deliver", "cli_deliver", "copy approved work into a shared folder (Google Drive or similar): setup, preview, send, check"),
    "visuals": ("smf.studio.render_cli", "cli_visuals", "draw a post's pictures from a spec, or --demo for one of every format"),
    "recordings": ("smf.video.video_cli", "cli_recordings", "list a brand's recordings and whether each has a transcript"),
    "riverside": ("smf.addons.riverside.cli", "cli_riverside", "a Riverside recording into one wide video and several shorts: find, file, plan-check, render, status"),
    "transcribe": ("smf.video.video_cli", "cli_transcribe", "recording to transcript with who said what (shows the cost first; sends only with --confirm)"),
    "find-clips": ("smf.video.video_cli", "cli_find_clips", "flag compliance and lay the transcript out for choosing clips"),
    "check-cut-list": ("smf.video.video_cli", "cli_check_cut_list", "prove every hook and boundary in a cut list is really in the transcript"),
    "rough-cut": ("smf.video.video_cli", "cli_rough_cut", "cut list to stitched rough cuts, snapped to the words"),
    "fine-cut": ("smf.video.video_cli", "cli_fine_cut", "remove fillers and dead air, smoothly; --retakes lists wrong takes too, and cuts them on a yes"),
    "validate-cuts": ("smf.video.video_cli", "cli_validate_cuts", "transcribe every cut back and check heads, joins and tails"),
    "variants": ("smf.video.variants_cli", "cli_variants", "several different-looking versions of each clip, with text, captions and any disclaimer: plan, render, verify, deliver, status"),
    "describe": ("smf.video.variants_cli", "cli_describe", "the words under each video: contract, check"),
    "motion": ("smf.video.motion_cli", "cli_motion", "graphics over talking clips, tied to the words that are said: plan (before filming), contract, check, preview, approve"),
    "sync": ("smf.video.multicam_cli", "cli_sync", "line recordings up by their sound: how far apart, and which way"),
    "multicam": ("smf.video.multicam_cli", "cli_multicam", "two cameras into one video that shows whoever is talking: plan, render, clips, verify"),
    "sounds": ("smf.video.sounds", "cli_sounds", "the music and effects a brand can use: list, add"),
    "reels": ("smf.addons.reels.cli", "cli_reels", "optional, Mac only: one filmed take into a finished Reel inside Instagram's Edits app"),
    "montage": ("smf.video.montage_cli", "cli_montage", "a narrated film cut from many sources: footage, draft, new, check, voice, words, titles, render"),
    "answer-video": ("smf.addons.answer_video.cli", "cli_answer_video", "an add-on: a short video that answers one question in a voice made with AI"),
    "accounts": ("smf.posting.posting_cli", "cli_accounts", "list the scheduling service's brands and connected networks, and link them"),
    "schedule": ("smf.posting.posting_cli", "cli_schedule", "schedule approved posts (a preview that sends nothing, unless --confirm)"),
    "shorts": ("smf.posting.posting_cli", "cli_shorts", "one short a day from a folder of finished videos"),
    "promote": ("smf.posting.posting_cli", "cli_promote", "advanced, off by default: test every version on TikTok, promote the winner"),
    "change-post": ("smf.posting.change", "cli_change_post", "take a scheduled post back, or move it to another time (a preview, unless --confirm)"),
    "first-comment": ("smf.posting.first_comment", "cli_first_comment", "one first comment per platform, added to every new post (a preview, unless --confirm)"),
    "results": ("smf.posting.posting_cli", "cli_results", "did it go out, and how did it do"),
    "channels": ("smf.posting.channels", "cli_channels", "is every channel all right: refused or stuck posts, and how far ahead each one is booked"),
    "history": ("smf.posting.past_posts", "cli_history", "posts that went out before or outside the Factory, so nothing is posted twice"),
    "compliance": ("smf.posting.compliance", "cli_compliance", "the check before publishing: what passed, what is held, who signs off, what was not checked"),
    "funnel": ("smf.addons.dm_funnel", "cli_funnel", "add-on: comment a word, get a message: plan, check, approve, build sheets, tests, posts, numbers"),
    "posting": ("smf.posting.overview", "cli_posting", "where this brand stands and the one next step (reads only this computer)"),
    "x": ("smf.addons.x_growth", "main", "optional: a daily routine for growing one X account"),
    "proof": ("smf.studio.proof", "main", "add to or list the brand's proof library"),
    "study": ("smf.addons.creator_study.cli", "cli_study", "add-on: how one creator's best short videos are built, and that shape for this brand's own scripts"),
}

# These answer --help with the line that lists their sub-commands (each of which has its own --help), as if it were a mistake.
LIST_ONLY = ("variants", "describe", "motion", "multicam", "montage")


def main(argv):
    from smf import bootstrap
    bootstrap.utf8_output()          # a post or a brand name can be in any language; so can a folder
    verb = argv[0] if argv else "help"
    if verb not in VERBS:
        print("Unknown command: %s\n" % verb)
        print("Commands:")
        print("  %-12s %s" % ("setup", "install what this computer needs"))
        for name, (_m, _f, about) in VERBS.items():
            print("  %-12s %s" % (name, about))
        return 2
    module, func, about = VERBS[verb]
    mod = __import__(module, fromlist=[func])
    if verb in LIST_ONLY and argv[1:] in (["--help"], ["-h"]):
        print("python factory.py %s    %s" % (verb, about))
        getattr(mod, func)([])
        return 0
    return getattr(mod, func)(argv[1:])
