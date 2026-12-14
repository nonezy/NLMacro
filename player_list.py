"""Read the Sol's RNG player list before resuming an interrupted session."""
import re

import cv2

import game
import ocr

# The list is anchored to the top right. Coordinates describe the last
# 500 pixels of a 1080p game window, including its collapsed toggle.
WIDTH, HEIGHT = 500, 208
_EXPAND = (475, 23)
_ROLLS = re.compile(r"\d+(?:[.,]\d+)?[kmbt]?", re.IGNORECASE)


def _edge(white, x, y):
    return white[y - 3:y + 4, x:x + 10].mean(axis=1).max()


def _corners(white, top, bottom):
    return tuple(_edge(white, x, y) for y in (top, bottom) for x in (80, 486))


def _word(image, box):
    left, top, right, bottom = box
    return ocr.read_word(cv2.resize(image[top:bottom, left:right], None, fx=3, fy=3)).strip()


def read_panel(image):
    """Return 1 for solo, 2 for a visible additional row, or None if uncertain."""
    if image.shape != (HEIGHT, WIDTH, 3):
        return None
    white = image.min(axis=2) > 145
    if sum(value >= 0.45 for value in _corners(white, 9, 36)) < 3:
        return None
    if (game.fold(_word(image, (209, 14, 291, 34))) != game.fold("Player")
            or game.fold(_word(image, (380, 14, 458, 34))) != game.fold("Rolls")):
        return None
    if sum(value >= 0.30 for value in _corners(white, 42, 85)) < 2:
        return None
    if not _ROLLS.fullmatch(_word(image, (380, 50, 469, 78))):
        return None

    uncertain = False
    for offset in (0, 56):
        top_left, top_right, bottom_left, bottom_right = _corners(white, 97 + offset, 140 + offset)
        if sum(value >= 0.45 for value in (top_left, top_right, bottom_left, bottom_right)) >= 3:
            return 2
        if _ROLLS.fullmatch(_word(image, (380, 104 + offset, 469, 133 + offset))):
            return 2
        # A weak border on both sides, or the two right corners, can be
        # a partially rendered row. Keep waiting rather than count it as empty.
        if (min(top_right, bottom_right) >= 0.30 or
                min(max(top_left, bottom_left), max(top_right, bottom_right)) >= 0.30):
            uncertain = True
    return None if uncertain else 1


def collapsed(image):
    """Identify the left-facing expand arrow inside its corner-marked frame."""
    if image.shape != (HEIGHT, WIDTH, 3):
        return False
    white = image.min(axis=2) > 145
    if sum(_edge(white, x, y) >= 0.40 for x in (462, 480) for y in (9, 36)) < 3:
        return False
    # The right edge of the chevron is vertical, with a point to its left.
    return (white[20:27, 477].mean() > 0.65 and white[22:25, 474].mean() > 0.65
            and white[18:22, 471:475].mean() < 0.25 and white[20:27, 479:482].mean() < 0.25)


def inspect(window):
    """Return the verified roster status and, if closed, the expand point."""
    scale = min(window.width / 1920, window.height / 1080)
    right = window.x + window.width
    left = right - round(WIDTH * scale)
    top = window.y
    image = game.grab((left, top, right, top + round(HEIGHT * scale)))
    if not image.size:
        return None, None
    image = cv2.resize(image, (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)
    count = read_panel(image)
    if count is not None or not collapsed(image):
        return count, None
    x, y = _EXPAND
    return None, (round(left + x * scale), round(top + y * scale))
