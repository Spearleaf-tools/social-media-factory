"""server.py - Mission Control: every brand on this computer on one page.

    python factory.py boards                 open it (or say it is already open)
    python factory.py boards --always on     keep it open from the moment they log in (a preview; --confirm does it)
    python factory.py boards --stop          close it

What it answers, on 127.0.0.1 only:
    GET /                        Mission Control (the page and its addresses are in mission.py)
    *   /api/settings/...        Settings, behind the gear: states of keys, never a key (settings.py)
    GET /api/help, /help/<guide> the Help tab's words, and the two guides (help_view.py)
    GET /api/hello               "this is the page of all brands, of this copy of the Factory"
    *   /b/<id>/...              that brand's own review page (smf/studio/review/server.py, unchanged)
    *   /b/<id>/batch/<names>/   the same page with only the named batches open (several: a | between them)
    *   /setup/<code>/...        onboarding, passed through to its own program (smf/onboarding_page/server.py)
    GET /onboarding              on to the open onboarding page, or home when none is open
    GET /summary/<id>/           that brand's summary, made as it is asked for, and beside it "what can I create"

One server, and no record of its own: a brand added, renamed or removed shows at the next look. Looking
changes nothing; what is saved is what a person pressed. Each brand is read on its own, so one that cannot
be read says so and hides no other.
"""
from __future__ import annotations

import html
import http.client
import logging
import os
import re
import secrets
import threading
import time
import webbrowser
from urllib.parse import quote, urlsplit

from flask import Flask, Response, jsonify, redirect, request
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge

from smf import bootstrap, brands, timers
from smf.board_all import appicon, door, help_view, mission, settings
from smf.board_all.door import APP_NAME, PORT, TAKEN, URL, copy_mark as _copy_mark, who_has
from smf.onboarding_page import session as onboarding, summary as brand_summary, voice, whats_next
from smf.posting.ledger import LedgerError
from smf.posting.state import StateError
from smf.studio.files import StudioError
from smf.studio.review import server as review
from smf.studio.review.store import Refusal
from smf.studio.review_cli import all_batches

WAIT_SECONDS = 30
LISTEN = re.compile(r"/setup/[^/]+/api/listen")
LONGEST_POST = voice.MAX_BYTES + 64 * 1024      # onboarding's own limit: one recorded answer
SETUP_TIMEOUT = 90                              # seconds; a recording may take 60 to come back as words
# The summary pages run the Factory's own script and no other, whatever a brand's words are. They carry
# their styles and font inside them, so they may load neither from an address.
SUMMARY_POLICY = (review.allow(whats_next.SCRIPT, door.THEME)
                  .replace("style-src 'self' ", "style-src ").replace("font-src 'self'", "font-src data:"))


def brand_ids():
    """Every brand folder, and every folder that could not be looked into (it may be a brand, so it is
    listed rather than left out). Raises OSError when the brands' folder itself cannot be read."""
    if not os.path.exists(brands.CLIENT_DIR):
        return []
    out = []
    for name in sorted(os.listdir(brands.CLIENT_DIR)):
        folder = os.path.join(brands.CLIENT_DIR, name)
        if name.startswith(".") or not os.path.isdir(folder):
            continue
        try:
            if brands.MASTER in os.listdir(folder):
                out.append(name)
        except OSError:
            out.append(name)
    return out


def turn_away_outsiders():
    """The review page's checks, with one exception: a recorded answer on its way to onboarding is not JSON. Who is
    asking is checked before the shape is, so only the shape is excused, and only for sound."""
    try:
        review.turn_away_outsiders()
    except Refusal as e:
        if not (e.status == 415 and LISTEN.fullmatch(request.path) and (request.mimetype or "").startswith("audio/")):
            raise


# ----------------------------------------------------------------------------- the server
def create_app():
    app = Flask(__name__, static_folder=None)
    app.before_request(turn_away_outsiders)
    app.after_request(review.lock_down)

    @app.errorhandler(Refusal)
    def refused(e):
        return jsonify({"error": e.message}), e.status

    @app.errorhandler(HTTPException)
    def plain_http_error(e):
        return jsonify({"error": "There is nothing at that address."}), e.code or 400

    @app.errorhandler(Exception)
    def unexpected(_e):
        return jsonify({"error": "That could not be read just now. Nothing was changed. If it happens again, tell "
                                 "your AI what you clicked."}), 500

    @app.get("/")
    def index():
        return mission.page()

    @app.get("/api/hello")
    def hello():
        return jsonify({"app": APP_NAME, "copy": _copy_mark(), "pid": os.getpid()})

    mission.add_routes(app, brand_ids)
    settings.add_routes(app)                            # Settings: /api/settings/..., with a stricter rule of its own
    help_view.add_routes(app)                   # the Help tab: its words, and the two guide pages

    def could_not_open(brand_id, why):
        board = ' · <a href="/b/%s/board">Its board</a>' % html.escape(brand_id) if brand_id in brand_ids() else ""
        return Response('<!DOCTYPE html><meta charset="utf-8"><title>Could not open</title><p>%s</p>'
                        '<p><a href="/">All brands</a>%s</p>' % (html.escape(why), board), 404, mimetype="text/html")

    @app.route("/b/<brand_id>/", defaults={"rest": ""}, methods=["GET", "POST"])
    @app.route("/b/<brand_id>/<path:rest>", methods=["GET", "POST"])
    @app.route("/b/<brand_id>/batch/<names>/", defaults={"rest": ""}, methods=["GET", "POST"])
    @app.route("/b/<brand_id>/batch/<names>/<path:rest>", methods=["GET", "POST"])
    def one_brand(brand_id, rest, names=None):
        if names and rest in ("board", "board-details"):        # the board is the brand's, not one batch's
            return redirect("/b/%s/%s" % (quote(brand_id), rest))
        try:
            if brand_id not in brand_ids():             # also keeps "..", and the like, out of any path
                raise brands.BrandError("that brand is not here any more")
            brand = brands.load(brand_id)
            if names is None:
                inner = review.create_app(brand, all_batches(brand), board=True)
            else:                                       # only by name, only from this brand's own batches, never a path
                files = {os.path.basename(p): p for p in all_batches(brand)}
                if not set(names.split("|")) <= set(files):
                    raise StudioError("that batch is not there any more")
                inner = review.create_app(brand, [files[n] for n in names.split("|")])
        except (brands.BrandError, StudioError) as e:
            why = "This brand could not be opened: %s" % " ".join(str(e).split())
            if rest.startswith("api/"):
                raise Refusal(why, 404)
            return could_not_open(brand_id, why)
        environ = dict(request.environ)
        # WSGI carries paths as bytes read as latin-1.
        as_wsgi = lambda text: text.encode("utf-8").decode("latin-1")
        environ["SCRIPT_NAME"] = environ.get("SCRIPT_NAME", "") + as_wsgi("/b/" + brand_id + ("/batch/" + names if names else ""))
        environ["PATH_INFO"] = as_wsgi("/" + rest)
        answer = Response.from_app(inner, environ)
        if not rest and request.method == "GET" and answer.status_code == 404 and answer.is_json:     # no posts to review yet
            return could_not_open(brand_id, answer.get_json().get("error", ""))
        return answer

    @app.route("/setup/", defaults={"rest": ""}, methods=["GET", "POST"])
    @app.route("/setup/<path:rest>", methods=["GET", "POST"])
    def setup(rest):
        """Onboarding runs as its own program; this passes one request to it and its answer back. Nothing is passed on for
        another code or a stopped session. The exact Origin rule is checked there, on what the browser really sent."""
        gone = Refusal("This onboarding page has been replaced or closed. Go back to the chat.", 503)
        session, code = onboarding.load_session(), rest.split("/")[0]
        if session is None or not onboarding.in_app(session) \
                or not secrets.compare_digest(code.encode("utf-8"), session["code"].encode("utf-8")):
            raise Refusal("There is nothing at that address.", 404)
        if session.get("stop"):
            raise gone
        request.max_content_length = LONGEST_POST
        try:
            sent = request.get_data(cache=False)
        except RequestEntityTooLarge:
            raise Refusal("That recording was too long. Try a shorter answer, or type it.", 413)
        asked = request.query_string.decode("latin-1")

        def pass_on(method, path, sent=None, headers={}):
            conn = http.client.HTTPConnection(review.HOST, int(session["port"]), timeout=SETUP_TIMEOUT)
            try:
                conn.request(method, path, body=sent, headers=headers)
                got = conn.getresponse()
                body = got.read()
            finally:
                conn.close()
            # Onboarding sends pages, data and pictures only. Mission Control's own pages run any script this address
            # serves, so a reply of another kind, or of none, is not onboarding's and goes no further.
            kind = got.headers.get_content_type()
            if onboarding.MARK not in got.headers or not (kind in ("text/html", "application/json") or kind.startswith("image/")):
                raise http.client.HTTPException()       # another program has that number now: none of it is shown here
            return got, body
        try:
            # Whoever has that number now must know this session's code before it is given the person's words.
            # shortcut: the words go on a second connection, so a program that takes the number between the two still
            # gets them; use one connection if onboarding's server ever keeps connections open (Werkzeug's closes them).
            if sent and pass_on("GET", "/%s/api/open" % quote(code))[0].status != 200:
                raise http.client.HTTPException()
            got, body = pass_on(request.method, "/" + quote(rest) + ("?" + asked if asked else ""), sent or None,
                                {k: request.headers[k] for k in ("Host", "Origin", "Content-Type") if k in request.headers})
        except (OSError, http.client.HTTPException):    # 503, not a refusal: the page keeps typing and tries it again
            raise gone
        # The policy names the page's own scripts, so it comes along. A program from before it did allows any script.
        keep = ["Content-Type", "Location", "Content-Security-Policy"]
        if "script-src 'unsafe-inline'" in got.headers.get("Content-Security-Policy", ""):
            if got.status == 200 and got.headers.get_content_type() == "text/html":
                raise Refusal("This onboarding page was opened before the Factory was updated. Go back to the chat and "
                              "ask to open it again. Your saved answers are kept.", 409)
            keep.pop()
        return Response(body, got.status, [(k, got.headers[k]) for k in keep if k in got.headers])

    @app.get("/onboarding")
    def to_onboarding():
        """The page links here, so onboarding's private code is never written into Mission Control's own page."""
        session = mission.open_setup()
        return redirect(urlsplit(session["url"]).path if session else "/")

    @app.get("/summary/<brand_id>/", defaults={"name": "brand-summary.html"})
    @app.get("/summary/<brand_id>/" + whats_next.MENU_NAME, defaults={"name": whats_next.MENU_NAME})
    def summary(brand_id, name):
        try:
            if brand_id not in brand_ids():
                raise brands.BrandError("that brand is not here any more")
            brand = brands.load(brand_id, allow_invalid=True)
            path = brands.own_file(brand.home, name)
            if not path:
                return could_not_open(brand_id, "This brand has no summary page yet. Ask your AI to make it.")
            page = brand_summary.served(brand, path)
        except brands.BrandError as e:
            return could_not_open(brand_id, "This page could not be opened: %s" % " ".join(str(e).split()))
        review_link = '<a href="/b/%s/">Review posts</a>' % html.escape(quote(brand_id))
        page = door.with_bar(page, "home").replace("</nav>", '</nav>\n  <span style="font-weight:600;font-size:13.5px">%s</span>'
                                                   % review_link, 1)
        # In the app that page is part of Help. The saved file keeps its own link, to the page saved beside it.
        page = page.replace('href="%s"' % whats_next.MENU_NAME, 'href="/?client=%s#make"' % html.escape(quote(brand_id)))
        return Response(page, mimetype="text/html", headers={"Content-Security-Policy": SUMMARY_POLICY})

    return app


# ----------------------------------------------------------------------------- running it
def serve(open_browser=True, service=False, port=PORT, at="", what="The page of all brands"):
    """Run until stopped, or say it is already open. `service` is how the computer starts it by itself: never a
    browser, and if the address is busy it waits for it instead of giving up. `at` opens one page inside it, for
    example "b/maple-and-main/board", and `what` names that page."""
    from werkzeug.serving import make_server

    open_browser = open_browser and not service
    url = "http://%s:%d/%s" % (review.HOST, port, at)
    said = None
    while True:
        holder = who_has(port)
        if holder == "nobody":
            try:
                server = make_server(review.HOST, port, create_app(), threaded=True)
                break
            except (OSError, SystemExit):               # werkzeug exits when it cannot have the port
                holder = "other"
        if at and holder == "us":
            holder = door.holder(port)
        if holder != said:
            print("%s is open at %s" % (what, url) if at and holder == "us" else TAKEN[holder], flush=True)
            said = holder
        if not service:
            if holder == "us" and open_browser:
                webbrowser.open(url)
            return 0 if holder == "us" else 1
        time.sleep(WAIT_SECONDS)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    print("%s is open at %s" % (what, url), flush=True)
    print("It runs on this computer only and sends nothing anywhere.%s" % ("" if service else
          " Press Ctrl+C here when you are done."), flush=True)
    if open_browser:
        threading.Timer(0.8, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    print("\nThe page is closed. Everything you decided is saved.", flush=True)
    return 0


USAGE = """python factory.py boards                        open one page for every brand on this computer
python factory.py boards --no-browser           the same, without opening the browser
python factory.py boards --stop                 close it
python factory.py boards --always on            say what keeping it always on would add; changes nothing
python factory.py boards --always on --confirm  keep it on from the moment they log in
python factory.py boards --always off           turn that off (add --confirm)
python factory.py boards --always show          is it on?
python factory.py boards --app                  say what a double-click app (Start menu shortcut) would add
python factory.py boards --app --confirm        add it
python factory.py boards --app off              remove it (add --confirm)"""


def cli_boards(args):
    opts, words, rc = bootstrap.read_options(
        args, "boards", USAGE,
        flags=("--no-browser", "--stop", "--confirm", "--other-computer-is-gone", "--service", "--all", "--app"),
        values=("--always",), words=True)               # --service and --all are how the automatic job runs it
    if rc is not None:
        return rc
    if words and not ("--app" in opts and words == ["off"]):
        print("'%s' is not something boards takes. Nothing was done." % " ".join(words))
        return 2
    if "--stop" in opts:
        code, said = door.close()
        print(said)
        return code
    if "--app" in opts:
        try:
            made = (appicon.remove if words else appicon.add)("--confirm" in opts)
        except appicon.AppError as e:
            print(str(e))
            return 1
        except OSError as e:
            print("A file could not be written or removed (%s)." % type(e).__name__)
            return 1
        print("\n".join(made))
        return 0
    what = opts.get("--always")
    if what is None:
        if "--confirm" in opts or "--other-computer-is-gone" in opts:
            print("That option goes with --always on, off or show. Nothing was done.")
            return 2
        return serve(open_browser="--no-browser" not in opts, service="--service" in opts)
    if what not in ("on", "off", "show"):
        print("Write --always on, --always off or --always show.")
        return 2
    if what != "on":
        return timers.cli("boards", None, what, "--confirm" in opts, "--other-computer-is-gone" in opts)
    try:
        lines = timers.add("boards", None, None, "--confirm" in opts)
    except (timers.TimerError, brands.BrandError, StateError, LedgerError) as e:
        print(str(e))
        return 1
    except OSError as e:
        print("A file could not be written (%s). Look with --always show whether it is on." % type(e).__name__)
        return 1
    holder = who_has()
    print("\n".join(lines + ["  The address would always be %s" % URL if "--confirm" not in opts else
                             "  The address is always %s" % URL]))
    if holder != "nobody":
        print(TAKEN[holder] + (" The automatic one takes over when that one is closed." if holder == "us" else ""))
    return 0
