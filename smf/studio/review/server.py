"""server.py - the review page's local web server.

    from smf.studio.review.server import create_app, serve
    app = create_app(brand, ["Client/maple-and-main/Output/batches/week 1.json"])
    serve(brand, batch_paths)            # picks a free port, opens the browser, runs until stopped

It is started for ONE brand and will not open a batch that belongs to another. It listens on this
computer only (127.0.0.1; there is no setting to change that), and it never asks the internet for
anything: no fonts, no scripts, no tracking. A browser security policy on every answer enforces
that, so even a link inside a post cannot make the page fetch something.

What it answers:
    GET  /                        the page
    GET  /api/batch               every post, checked against this brand's rules, plus what the page needs
    GET  /api/post/<id>           one post, fresh from disk
    POST /api/post/<id>/edit      {rev, text?, thread?, alt_text?, first_comment?, media_order?}
    POST /api/post/<id>/approve   {rev, content_sha, acknowledge_unverified?}
    POST /api/post/<id>/reject    {rev, note?}
    POST /api/post/<id>/remake    {rev, note?, kind?: "words" | "image"}
    POST /api/post/<id>/undo      {rev}
    POST /api/post/<id>/seen      {content_sha}
    POST /api/approve-all         {posts: [{id, rev, content_sha}]}
    GET  /media/<id>/<n>          the n-th media file of that post, only from inside the brand's folder

The board, everything the brand is making on one page (the rules live in board.py):
    GET  /board                                   Mission Control for this brand (smf/board_all/mission.py)
    GET  /board-details                           every part of every piece of work, to read and change part by part
    GET  /api/board                               every piece of work, by stage, with the one next step
    GET  /api/board/script/<batch>/<id>           one script's exact words and its teleprompter text
    POST /api/board/script/<batch>/<id>/decide    {rev, decision}: a yes, a no, "I filmed this" or an undo
    POST /api/board/script/<batch>/<id>/edit      {rev, changes: {part: {field: words}}}
    POST /api/board/script/<batch>/<id>/note      {rev, reasons: [...], note}: send it back

    GET  /api/board/earlier?id=...                one item brought in from another system, with its exact words
    POST /api/board/earlier                       {id, rev, action, words?, note?}: approve, edit, send_back,
                                                  filmed, drop or undo (the rules are in smf/studio/earlier.py)

Every change carries the `rev` the person was looking at. If the post has moved on, the answer is
409 with a plain sentence and the fresh post, and nothing is written. All the rules live in store.py.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
import re
import socket
import threading
import traceback
import webbrowser
from urllib.parse import urlsplit

from flask import Flask, Response, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

from smf.board_all import door
from smf.studio import earlier as E
from smf.studio.files import StudioError
from smf.studio.review import board as B
from smf.studio.review.store import BatchStore, Refusal, now_iso, open_brand

HOST = "127.0.0.1"                      # this computer only. Deliberately not a setting.
DEFAULT_PORT = 8642
LOCAL_NAMES = frozenset({"127.0.0.1", "localhost"})
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

# The page may load from itself and nowhere else: Mission Control's stylesheet and its font, pictures and data. Its
# own styles are inline in the one file, so those are allowed inline. No script runs unless `own_page` names it.
CONTENT_POLICY = ("default-src 'none'; img-src 'self' data:; media-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
                  "script-src 'none'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                  "frame-ancestors 'none'")
SCRIPT = re.compile(r"<script\b[^>]*>(.*?)</script\s*>", re.S | re.I)


def allow(*scripts):
    """The policy for a page that may run exactly these inline scripts, known to the browser by their fingerprints."""
    marks = ("'sha256-%s'" % base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode("ascii") for s in scripts)
    return CONTENT_POLICY.replace("script-src 'none'", "script-src " + " ".join(marks))


def own_page(page):
    """One of the Factory's own page files, sent with a policy that runs the scripts written in it and no other. Only
    for a page with nobody's words in it yet: a script inside those words would be allowed too."""
    return Response(page, mimetype="text/html", headers={"Content-Security-Policy": allow(*SCRIPT.findall(page))})


def turn_away_outsiders():
    """For before_request. A web page elsewhere can aim a browser at 127.0.0.1. Turn away anything that did not
    come from this page: a foreign Host name, a foreign Origin, or a change that is not JSON. A change must name this
    very address in Origin, port and all, as every browser does: another program's page on this computer is foreign too.
    And that address must be the server's own: the port it really listens on, not only what Host says.
    The page for every brand (smf/board_all) uses the same checks."""
    host = (request.host or "").rsplit(":", 1)[0].strip("[]").lower()
    if host not in LOCAL_NAMES:
        raise Refusal("The review page only answers on this computer.", 403)
    origin = request.headers.get("Origin")
    if request.method in ("GET", "HEAD"):
        ours = not origin or (urlsplit(origin).hostname or "").lower() in LOCAL_NAMES
    else:
        ours = origin == request.host_url.rstrip("/") and \
            (request.host.rpartition(":")[2] if ":" in request.host else "80") == request.environ.get("SERVER_PORT")
    if not ours:
        raise Refusal("The review page only answers to itself.", 403)
    if request.method == "POST" and not request.is_json:
        raise Refusal("That change did not arrive in the shape the review page sends.", 415)


def lock_down(resp):
    """For after_request: the page asks nobody else for anything, and nothing is kept by the browser."""
    if resp.mimetype in ("text/html", "application/json"):      # a PDF still opens in the browser's viewer
        resp.headers.setdefault("Content-Security-Policy", CONTENT_POLICY)      # a page with scripts sets its own
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    return resp


def page_file(name):
    """One of this page's own files. Inside Mission Control it carries Mission Control's top bar; alone it has none."""
    with open(os.path.join(STATIC_DIR, name), "r", encoding="utf-8") as f:
        text = f.read()
    return own_page(door.with_bar(text, "pipeline") if request.script_root else text)


def create_app(brand, batch_paths, board=False):
    """The Flask app for one brand's review. `brand` is a Brand or a brand id; there is no default.
    Raises BrandError (no such brand) or Refusal (no batch, or a batch that belongs to someone
    else) before anything is served.

    `board=True` is for opening the board: a brand with no posts yet, or with a batch that cannot
    be opened, still gets its board. The review page beside it then opens every batch if they open
    together, else the newest one that opens, else answers with the reason it could not open."""
    from smf.board_all import mission                    # late: it reads the board, which reads this page's store

    brand = open_brand(brand)
    paths = list(batch_paths or [])
    store, closed = None, None
    for tried in ([paths] + [[p] for p in reversed(paths)] if board else [paths]):
        try:
            store = BatchStore(brand, tried)
            break
        except Refusal as e:
            closed = closed or e
    if store is None and not board:
        raise closed
    app = Flask(__name__, static_folder=None)
    app.config["REVIEW_STORE"] = store

    # --- who may talk to it ---------------------------------------------------------------
    @app.before_request
    def only_this_computer():
        turn_away_outsiders()
        if store is None and not (request.path.startswith(("/board", "/api/board", "/mc")) or request.path in mission.PATHS):
            raise closed                                  # the board is open; the review page says why it is not

    app.after_request(lock_down)

    @app.errorhandler(Refusal)
    def refused(e):
        body = {"error": e.message}
        body.update(e.extra)
        return jsonify(body), e.status

    @app.errorhandler(HTTPException)
    def plain_http_error(e):
        words = {404: "There is nothing at that address on the review page.",
                 405: "The review page does not do that."}
        return jsonify({"error": words.get(e.code, "The review page could not make sense of that.")}), e.code or 400

    @app.errorhandler(Exception)
    def unexpected(_e):
        # The person gets a sentence. The detail goes to a file in the brand's own state folder,
        # where the AI can read it, and never scrolls past them as a stack trace.
        try:
            os.makedirs(brand.state_dir, exist_ok=True)
            with open(os.path.join(brand.state_dir, "review-page-errors.txt"), "a", encoding="utf-8") as f:
                f.write("%s %s %s\n%s\n" % (now_iso(), request.method, request.path, traceback.format_exc()))
        except OSError:
            pass
        return jsonify({"error": "Something went wrong on the review page. Nothing was changed. "
                                 "Reload the page; if it happens again, tell your AI what you clicked."}), 500

    # --- helpers --------------------------------------------------------------------------
    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise Refusal("That change did not arrive in the shape the review page sends.")
        return data

    def rev_of(data):
        rev = data.get("rev")
        if not isinstance(rev, int) or isinstance(rev, bool):
            raise Refusal("The page did not say which version of the post it was looking at. Nothing was "
                          "changed. Reload the page and try again.")
        return rev

    def sha_of(data):
        sha = data.get("content_sha")
        if not isinstance(sha, str) or not sha:
            raise Refusal("The page did not say which version of the post it was showing. Nothing was "
                          "changed. Reload the page and try again.")
        return sha

    # --- reading --------------------------------------------------------------------------
    @app.get("/")
    def index():
        return page_file("index.html")

    @app.get("/api/batch")
    def api_batch():
        return jsonify(store.overview())

    @app.get("/api/post/<path:post_id>")
    def api_post(post_id):
        return jsonify({"post": store.one(post_id)})

    @app.get("/media/<path:post_id>/<int:index>")
    def media(post_id, index):
        return send_file(store.media_file(post_id, index), max_age=0)

    # --- changing -------------------------------------------------------------------------
    @app.post("/api/post/<path:post_id>/edit")
    def api_edit(post_id):
        data = body()
        post = store.edit(post_id, rev_of(data), text=data.get("text"), thread=data.get("thread"),
                          alt_text=data.get("alt_text"), first_comment=data.get("first_comment"),
                          media_order=data.get("media_order"))
        return jsonify({"post": post})

    @app.post("/api/post/<path:post_id>/approve")
    def api_approve(post_id):
        data = body()
        post = store.approve(post_id, rev_of(data), sha_of(data),
                             acknowledged=data.get("acknowledge_unverified") is True)
        return jsonify({"post": post})

    @app.post("/api/post/<path:post_id>/reject")
    def api_reject(post_id):
        data = body()
        return jsonify({"post": store.reject(post_id, rev_of(data), note=str(data.get("note") or "").strip())})

    @app.post("/api/post/<path:post_id>/remake")
    def api_remake(post_id):
        data = body()
        post = store.remake(post_id, rev_of(data), note=str(data.get("note") or "").strip(),
                            kind=str(data.get("kind") or "words"))
        return jsonify({"post": post})

    @app.post("/api/post/<path:post_id>/undo")
    def api_undo(post_id):
        return jsonify({"post": store.undo(post_id, rev_of(body()))})

    @app.post("/api/post/<path:post_id>/seen")
    def api_seen(post_id):
        return jsonify({"post": store.mark_seen(post_id, sha_of(body()))})

    @app.post("/api/approve-all")
    def api_approve_all():
        items = body().get("posts")
        if not isinstance(items, list) or not items:
            raise Refusal("No posts were named, so nothing was approved.")
        return jsonify(store.approve_many(items))

    # --- the board ------------------------------------------------------------------------
    def from_scripts(work, status):
        try:
            return work()
        except Refusal:
            raise
        except StudioError as e:                          # the scripts tool's own sentence, as a plain answer
            raise Refusal(str(e), status)

    mission.add_routes(app, lambda: [brand.id])

    @app.get("/board")
    def mission_page():
        return mission.page()

    @app.get("/board-details")
    def board_page():
        return page_file("board.html")

    @app.get("/api/board")
    def api_board():
        open_now = {os.path.basename(p) for p in store.files} if store else set()
        data = B.board(brand, in_review=open_now)
        data["review_open"] = store is not None
        return jsonify(data)

    @app.get("/api/board/script/<batch>/<script_id>")
    def api_board_script(batch, script_id):
        return jsonify({"script": from_scripts(lambda: B.script(brand, batch, script_id), 404)})

    @app.post("/api/board/script/<batch>/<script_id>/decide")
    def api_board_decide(batch, script_id):
        data = body()
        return jsonify({"script": from_scripts(lambda: B.decide(brand, batch, script_id, data.get("rev"),
                                                                 data.get("decision")), 409)})

    @app.post("/api/board/script/<batch>/<script_id>/edit")
    def api_board_edit(batch, script_id):
        data = body()
        return jsonify({"script": from_scripts(lambda: B.edit(brand, batch, script_id, data.get("rev"),
                                                               data.get("changes")), 409)})

    @app.post("/api/board/script/<batch>/<script_id>/note")
    def api_board_note(batch, script_id):
        data = body()
        return jsonify({"script": from_scripts(lambda: B.send_back(brand, batch, script_id, data.get("rev"),
                                                                    data.get("reasons") or [], data.get("note") or ""), 409)})

    @app.get("/api/board/earlier")
    def api_earlier():
        one = from_scripts(lambda: E.item(brand, request.args.get("id", "")), 404)
        return jsonify({"item": B.earlier_view(brand, one)})

    @app.post("/api/board/earlier")
    def api_earlier_decide():
        data = body()
        try:
            one = from_scripts(lambda: E.decide(brand, data.get("id"), data.get("rev"), data.get("action"),
                                                words=data.get("words"), note=data.get("note") or ""), 409)
        except Refusal as e:
            if "item" in e.extra:                          # in the page's words, like every other answer
                e.extra["item"] = B.earlier_view(brand, e.extra["item"])
            raise
        return jsonify({"item": B.earlier_view(brand, one)})

    return app


# ----------------------------------------------------------------------------- running it
def _is_free(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((HOST, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def pick_port(preferred=DEFAULT_PORT, tries=20):
    """The preferred port if nothing is using it, otherwise the next free one, otherwise whatever
    the computer hands out. A second review, or another program on the same number, must never
    stop someone from opening their posts."""
    for port in range(preferred, preferred + tries):
        if 0 < port < 65536 and _is_free(port):
            return port
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((HOST, 0))
        return s.getsockname()[1]
    finally:
        s.close()


def serve(brand, batch_paths, port=None, open_browser=True, board=False):
    """Run the review page until it is stopped with Ctrl+C. Always on 127.0.0.1. `board=True`
    opens on the board, and works for a brand with no posts yet."""
    from werkzeug.serving import make_server

    brand = open_brand(brand)
    app = create_app(brand, batch_paths, board=board)
    store = app.config["REVIEW_STORE"]
    port = pick_port(port or DEFAULT_PORT)
    url = "http://%s:%d/%s" % (HOST, port, "board" if board else "")
    logging.getLogger("werkzeug").setLevel(logging.ERROR)     # no request log scrolling past the person
    server = make_server(HOST, port, app, threaded=True)
    # flush: when the AI starts this in the background there is no terminal, and an unflushed
    # line would leave both of them waiting for an address that was never shown.
    print("The %s for %s is open at %s" % ("board" if board else "review page", brand.name, url), flush=True)
    for path in (store.files if store else []):
        print("  reviewing: %s" % os.path.basename(path), flush=True)
    print("It runs on this computer only and sends nothing anywhere. Press Ctrl+C here when you are done.",
          flush=True)
    if open_browser:
        threading.Timer(0.8, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    print("\nThe board is closed. Everything you decided on it is saved." if board else
          "\nThe review page is closed. Everything you approved is saved in the batch.", flush=True)
    return 0
