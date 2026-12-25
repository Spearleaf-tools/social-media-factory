"""One look: every page inside Mission Control wears Mission Control's stylesheet, bar and choice of light or dark."""
import re
import unittest
from pathlib import Path

from tests.test_board_all import PageCase, needs_flask
from smf.board_all import door

PAGES = ("/b/maple-and-main/", "/b/maple-and-main/board-details")


@needs_flask
class TestOneLook(PageCase):
    def page(self, path):
        with self.client.get(path) as r:
            self.assertEqual(r.status_code, 200, path)
            return r.get_data(as_text=True), r.headers["Content-Security-Policy"]

    def test_the_review_page_and_the_board_wear_mission_controls_stylesheet_and_bar(self):
        nav = re.compile(r'<nav aria-label="Main">.*?</nav>', re.S)
        words = lambda html: [w for w in re.findall(r'<a href="/?#(\w+)"', html)]
        home = words(self.page("/")[0].split("<nav")[1].split("</nav>")[0])
        self.assertIn("pipeline", home)
        for path in PAGES:
            html, policy = self.page(path)
            self.assertIn('<link rel="stylesheet" href="mc/app.css">', html)
            with self.client.get(path.rsplit("/", 1)[0] + "/mc/app.css") as css:
                self.assertEqual(css.mimetype, "text/css")
            bar = nav.search(html).group(0)
            self.assertEqual(words(bar), home)                          # the same links, whatever Mission Control has today
            self.assertEqual(re.findall(r'href="/#(\w+)" aria-current="page"', bar), ["pipeline"])
            self.assertIn('href="/#settings" aria-label="Settings"', html)      # the gear is a link, so it comes along
            self.assertIn('<script id="theme">%s</script>' % door.THEME, html)
            self.assertIn("style-src 'self' 'unsafe-inline';", policy)
            self.assertIn("font-src 'self';", policy)
            self.assertNotIn("script-src 'self'", policy)               # still only its own inline script

    def test_opened_alone_the_review_page_has_no_bar(self):
        from smf.studio.review import server as review
        from smf.studio.review_cli import all_batches
        from smf import brands
        brand = brands.load("maple-and-main")
        with review.create_app(brand, all_batches(brand), board=True).test_client().get("/") as r:
            self.assertNotIn('class="appbar"', r.get_data(as_text=True))


@needs_flask
class TestOnboardingsLook(unittest.TestCase):
    def test_the_steps_page_wears_the_stylesheet_and_bar_and_the_other_layouts_keep_their_own(self):
        from smf.onboarding_page import server
        html = server.page_html("steps")
        self.assertIn('<link rel="stylesheet" href="/mc/app.css">', html)
        self.assertIn('<script id="theme">%s</script>' % door.THEME, html)
        self.assertEqual(re.findall(r'href="/#(\w+)" aria-current="page"', html), ["home"])
        self.assertNotIn(door.BAR_HERE, html)
        for layout in (None, "one-page"):
            self.assertNotIn("mc/app.css", server.page_html(layout))


@needs_flask
class TestTheSavedPages(PageCase):
    def test_they_carry_the_look_inside_them_and_get_the_bar_only_when_mission_control_shows_them(self):
        import base64
        import hashlib
        from smf.onboarding_page import summary, whats_next
        saved = Path(summary.build(self.bakery, ready={}))
        for file, path in ((saved, ""), (saved.with_name(whats_next.MENU_NAME), whats_next.MENU_NAME)):
            alone = file.read_text(encoding="utf-8")
            self.assertNotIn('class="appbar"', alone)
            self.assertIn("url(data:font/woff2;base64,", alone)
            self.assertEqual(re.findall(r"<link|url\((?!data:)", alone), [])      # opened from the folder, it loads nothing
            with self.client.get("/summary/maple-and-main/" + path) as r:
                html, policy = r.get_data(as_text=True), r.headers["Content-Security-Policy"]
            self.assertEqual(re.findall(r'href="/#(\w+)" aria-current="page"[^>]*>(\w+)', html), [("home", "Home")])
            scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
            self.assertEqual(len(scripts), 2)
            for script in scripts:                                               # both run, and nothing else may
                mark = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
                self.assertIn("'sha256-%s'" % mark, policy)
            self.assertIn("style-src 'unsafe-inline'; font-src data:;", policy)
            self.assertNotIn("'unsafe-inline' 'sha256", policy)


if __name__ == "__main__":
    unittest.main()
