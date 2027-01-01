"""Read the login reward from one RGB sample in window coordinates.

On our 1920 and 3424 captures the reward card is centred, half the client
width, with a 3:1 aspect ratio. Its action row and heading must agree in
the same frame. Only the caller knows which window owns the pixels.
"""

from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

import cv2
import numpy as np

import ocr
import panel_titles


TITLE = "Daily Rewards"
CLAIM = "dailyRewardsClaimButton"
CLOSE = "dailyRewardsCloseButton"
Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    title: Box
    claim: Box
    close: Box

    @property
    def capture(self):
        return (min(self.title[0], self.claim[0]), self.title[1],
                max(self.title[2], self.claim[2]), self.claim[3])

    def crop(self, frame, box):
        x, y = self.capture[:2]
        left, top, right, bottom = box
        return frame[top-y:bottom-y, left-x:right-x]


@lru_cache(maxsize=16)
def layout(width, height):
    """Pixel edges are local to the client. Never cache a screen position."""
    if width < 320 or height < 240:
        return None
    title = panel_titles.region(width, height, only=TITLE)
    panel = width / 2
    top = height / 2 - panel / 6

    def rect(x0, y0, x1, y1):
        return (round(width / 4 + panel * x0), round(top + panel * y0),
                round(width / 4 + panel * x1), round(top + panel * y1))

    claim = rect(.350, .277, .650, .322)
    close = rect(.961, .002, .993, .033)
    if (min(title[1], close[1]) < 0 or max(title[3], claim[3]) > height
            or title[3] <= title[1] or title[3] > claim[1]):
        return None
    return Layout(width, height, title, claim, close)


def _token(text):
    return "".join(c for c in text.casefold() if c.isalnum())


def _has_title(image, size, bright_button):
    if panel_titles.detect_region(image, *size, only=TITLE):
        return True

    # In a scaled or animated title, punctuation and fine strokes can merge.
    # Run the slower OCR fallback only when a plausible caption is present.
    white = cv2.inRange(image, (145, 145, 145), (255, 255, 255))
    if cv2.countNonZero(white) < white.size * .008:
        return False
    # During a bite, grass can mimic the Claim button and sky gradients
    # can fill a whole title row. Even a scaled caption needs a bright
    # stroke against darker pixels in the middle third. A hidden header
    # still goes through the independent rules and brackets veto in read().
    third = white.shape[1] // 3
    middle = image[:, third:-third].min(axis=2)
    contrast = middle - cv2.erode(middle, np.ones((5, 5), np.uint8))
    if not ((middle >= 145) & (contrast >= 24)).any():
        return False
    if not bright_button:
        if white.mean(axis=1).max() < 150:
            return False
        # The story objective “Roll … at the moment …” crosses both edges
        # of this narrow title crop. One line can rule it out without running
        # full text detection on every scroll. Never approve a reward here.
        h, w = white.shape
        band = white[h // 6:2 * h // 3]
        margin = max(1, w // 12)
        full = band[:, :margin].any(axis=1) & band[:, -margin:].any(axis=1)
        if np.count_nonzero(full) >= max(3, h // 12):
            line = _token(ocr.read_word(image[h // 6:2 * h // 3]))
            if len(line) > 20 and "themoment" in line and "daily" not in line and "reward" not in line:
                return False
    words = _token("".join(ocr.read_lines(image)))
    return (len(words) >= 10 and
            SequenceMatcher(None, words, "dailyrewards", autojunk=False).ratio() >= .75)


def _action(button, active):
    # A pointer or the line underneath the letters can confuse a full-row read.
    row = button
    if len(row) < 40:
        row = cv2.resize(row, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    margin = row.shape[1] // 4
    for target in (row, row[:, margin:-margin]):
        word = _token(ocr.read_word(target))
        if active and word == "ciaim":
            # At 1600×900 the lower-case L can look like an I through
            # the translucent panel. Independently read the whole green
            # caption. Do not whitelist the ambiguous first result.
            r, g, b = cv2.split(button)
            ink = (g >= 145) & (cv2.subtract(g, r) > 40) & (cv2.subtract(g, b) > 30)
            glyphs = cv2.cvtColor(ink.astype(np.uint8) * 255, cv2.COLOR_GRAY2RGB)
            if _token(ocr.read_word(glyphs)) in ("claim", "cloim"):
                return "claim"
            break
        # In both of our captured button states RapidOCR reads the font's a as o.
        # Only allow the observed complete tokens. Never match "Claim All".
        if word in ("claimed", "cloimed", "alreadyclaimed", "alreadycloimed"):
            return "claimed"
        if word in ("claim", "cloim"):
            return "claim" if active else "disabled"
        # A retry may recover an empty first read. Never crop an explicit
        # different action (for example "Claim All") down to "Claim".
        if word:
            break
    if active:
        # A white cursor over the middle letter can turn Claim into Clcim.
        # A covered label allows moving the pointer away and reading again.
        # It never authorizes pressing a button.
        h, w = button.shape[:2]
        center = button[h//4:h-h//4, 2*w//5:3*w//5]
        white = cv2.inRange(center, (180, 180, 180), (255, 255, 255))
        if cv2.countNonZero(white) > .02 * white.size:
            return "covered"
    return "unreadable" if active else "inactive"


def read(frame, geometry):
    """Return None only for a valid capture without an identified reward."""
    x0, y0, x1, y1 = geometry.capture
    if (not isinstance(frame, np.ndarray) or frame.dtype != np.uint8
            or frame.shape != (y1-y0, x1-x0, 3) or not frame.size or not frame.any()):
        return "unreadable"
    title = geometry.crop(frame, geometry.title)
    button = geometry.crop(frame, geometry.claim)
    inset = button.shape[1] // 4
    red, green, blue = cv2.split(button)
    mask = ((green >= 145) & (cv2.subtract(green, red) > 40)
            & (cv2.subtract(green, blue) > 30))
    lit = mask[:, inset:-inset]
    active = np.count_nonzero(lit) > .035 * lit.size
    if not _has_title(title, (geometry.width, geometry.height), active):
        # The translucent heading can disappear over an aura. The paired
        # green brackets survive even when the horizontal rules do not.
        # Neither cue alone grants permission to claim or close anything.
        if active:
            rules = (title.min(axis=2) >= 130).mean(axis=1) > .8
            third = len(rules) // 3
            side = max(2, button.shape[1] // 18)
            if rules[:third].any() and rules[-third:].any():
                return "unreadable"
            # A green world background can fill both margins. Require thin
            # bracket strokes and the complete button caption for this veto.
            brackets = all(edge.any(axis=1).mean() >= .75 and edge.mean() < .45
                           for edge in (mask[:, :side], mask[:, -side:]))
            if brackets and _action(button, True) == "claim":
                return "unreadable"
        return None
    return _action(button, active)
