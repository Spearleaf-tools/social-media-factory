"""Optional add-on: a short vertical video that answers one question people really ask, spoken by a made voice.

script.py  the script file, and everything that can be checked before anything is drawn or paid for
make.py    voices and permission, cost, preview, approval, the voice itself, captions, the finished video
cli.py     the `answer-video` verb

It stands on tools the Factory already has: `montage` voices the lines and cuts the film, the free
design frames draw the pictures, and the clip captions are used as they are.
"""


class AnswerVideoError(Exception):
    """A problem worded for the person. `findings` holds the separate things to fix, if there are any."""

    def __init__(self, message, findings=()):
        Exception.__init__(self, message)
        self.findings = list(findings)
