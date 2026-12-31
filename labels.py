"""Read RGB game labels with local OCR and colour checks on the same pixels."""
import re

import cv2
import numpy as np

from biome_names import DRIVES as BIOME_DRIVES
import ocr


DRIVES = frozenset(BIOME_DRIVES.values())
TITLE = "BIOME SELECTOR"
READY = "biome selector is ready to be used"


def _rgb(image):
    return (isinstance(image, np.ndarray) and image.dtype == np.uint8 and
            image.ndim == 3 and image.shape[2] == 3 and image.size > 0)


def _ink(rgb, channel):
    """Brightness of the requested ink, excluding whites and neutral highlights."""
    if not _rgb(rgb):
        return np.empty((0, 0), dtype=np.uint8)
    peak = rgb[..., channel]
    other = np.maximum(rgb[..., 1-channel], rgb[..., 2])
    return np.where(cv2.subtract(peak, other) >= 20, peak, 0).astype(np.uint8)


def green(img):
    return _ink(img, 1)


def red(img):
    return _ink(img, 0)


def compact(text):
    """RapidOCR can omit spaces between capital letters, even in a full phrase."""
    return "".join(text.casefold().split())


def _word(rgb):
    return compact(ocr.read_word(rgb))


def equip_button(rgb):
    """Only a centred, legible verb in the corresponding colour can identify a state."""
    if not _rgb(rgb):
        return None
    h, w = rgb.shape[:2]
    if h < 8 or w < 24:
        return None
    # Exclude the frame corners and the adjacent Remove button.
    center = rgb[h//6:h-h//6, w//5:w-w//5]
    candidates = []
    for name, ink in (("equip", green), ("unequip", red)):
        mask = ink(center) >= 100
        if mask.sum() < 10:
            continue
        x, y, width, height = cv2.boundingRect(mask.astype(np.uint8))
        if (height < 5 or not 1.8 * height < width < 9 * height or
                abs(2*x + width - center.shape[1]) > w / 4 or
                abs(2*y + height - center.shape[0]) > h / 2):
            continue
        x += w // 5
        y += h // 6
        # The small descenders of q and p need some surrounding dark background.
        pad = round(height * .6)
        crop = rgb[max(0, y-pad):y+height+pad, max(0, x-height):x+width+height]
        if _word(crop) == name:
            candidates.append(name)
    return candidates[0] if len(candidates) == 1 else None


def cannot_fish(crop, W, H):
    """Recognize only the red title. The caller must separately verify the reason."""
    if not _rgb(crop) or crop.shape[0] > H or crop.shape[1] > W:
        return False
    ink = red(crop) >= 150
    max_height = max(16, H // 20)
    # The vertical edges of the warning can survive on raw RGB frames but
    # vanish in JPEG logs. Exclude columns taller than a title from the
    # geometry mask only. Both OCR passes still use the original pixels.
    ink[:, np.count_nonzero(ink, axis=0) > max_height] = False
    # Extract horizontal runs of red lettering. Ignore the thin frame and rules.
    active = np.count_nonzero(ink, axis=1) >= 3
    changes = np.flatnonzero(np.diff(np.r_[False, active, False]))
    for top, bottom in changes.reshape(-1, 2):
        height = int(bottom - top)
        if not 5 <= height <= max_height:
            continue
        cols = np.flatnonzero(ink[top:bottom].sum(axis=0) >= 2)
        if not cols.size or not 4 * height < cols[-1] - cols[0] < 15 * height:
            continue
        pad = max(2, height // 3)
        title = crop[max(0, top-pad):bottom+pad, max(0, cols[0]-pad):cols[-1]+1+pad]
        # The square game font's lowercase a is often read as o.
        if _word(title) in {"cannotfish", "connotfish"}:
            return True
    return False


def blocked(text):
    """Veto an unavailable selector even if OCR split the warning across lines."""
    normalized = re.sub(r"[^a-z]", "", text.casefold())
    return any(token in normalized for token in (
        "unstable", "recharg", "insufficient", "cannot", "notenough", "locked",
        "cooldown", "notready", "unavailable", "alreadyused", "failed", "error",
        "wait", "disconnect", "cantuse", "disabled", "inprogress", "notavailable",
    ))


def names_drive(line, drive):
    """Accept lost OCR spaces between known words, never a partial or repeated name."""
    pattern = r"\s*".join(re.escape(word) for word in drive.casefold().split())
    return len(re.findall(r"(?<![\w-])" + pattern + r"(?![\w-])", line)) == 1


def _detected(img):
    rows, _ = ocr.reader()(np.ascontiguousarray(img[..., ::-1]), use_cls=False)
    for corners, raw, score in rows or ():
        xy = np.asarray(corners)
        if xy.shape != (4, 2) or not np.isfinite(xy).all() or not 0 <= score <= 1:
            continue
        l, t = np.floor(xy.min(axis=0)).astype(int)
        r, b = np.ceil(xy.max(axis=0)).astype(int)
        text = " ".join(raw.casefold().split())
        yield text, tuple(map(int, (l, t, r, b))), score


def _button(img, box, word, colour=None):
    """The detected word must also read correctly in its own local crop."""
    x, y, r, b = box
    if not (0 < x < r < img.shape[1] and 0 < y < b < img.shape[0] and b-y >= 7):
        return False
    crop = img[y:b, x:r]
    if colour is not None:
        bright = colour(crop) >= 125
    else:
        peak = crop.max(axis=2)
        bright = (peak >= 125) & (peak - crop.min(axis=2) >= 30)
    # Coloured text over a dark panel. A disabled grey row, panel tint or a
    # lone bright cursor cannot substitute for lettering.
    if not .025 < bright.mean() < .75 or np.count_nonzero(bright.any(axis=0)) < .4 * (r-x):
        return False
    return _word(crop) == compact(word)


def selector(img, W, H, want=None, picked=None):
    """Return local (label, box) pairs for a ready list or one exact confirmation."""
    if (not _rgb(img) or img.shape[0] > H or img.shape[1] > W or
            min(img.shape[:2]) < 48 or want not in DRIVES | {"Confirm", None}):
        return []
    rows = list(_detected(img))
    text = " ".join(line for line, _, _ in rows)
    titles = [(box, score) for line, box, score in rows if compact(line) == compact(TITLE)]
    if len(titles) != 1 or titles[0][1] < .84:
        return []
    title = titles[0][0]
    if not (0 < title[0] < title[2] < img.shape[1] and 0 < title[1] < title[3] < img.shape[0]):
        return []
    result = [(TITLE, title)]
    if blocked(text):
        for line, box, _ in rows:
            if "recharg" in line:
                result.append(("RECHARGING...", box))
            if "unstable" in line:
                result.append(("CONNECTION UNSTABLE", box))
        return result

    floor = title[3]
    if want == "Confirm":
        if (picked not in DRIVES or "are you sure" not in text or compact(READY) in compact(text) or
                text.count("drive") != 1 or not names_drive(text, picked)):
            return []
        selected = [box for line, box, score in rows if names_drive(line, picked) and score >= .84]
        if len(selected) != 1:
            return []
        x, y, r, b = selected[0]
        if not (0 < x < r < img.shape[1] and floor < y < b < img.shape[0]):
            return []
        if not names_drive(ocr.read_word(img[y:b, x:r]).casefold(), picked):
            return []
        actions = {}
        for line, box, score in rows:
            if line in ("confirm", "cancel"):
                ink = green if line == "confirm" else red
                if (line in actions or score < .84 or box[1] <= floor or
                        not _button(img, box, line, ink)):
                    return []
                actions[line] = box
        if actions.keys() != {"confirm", "cancel"}:
            return []
        x, y, r, b = actions["confirm"]
        left, top, right, bottom = actions["cancel"]
        if (min(y, top) < selected[0][3] or not (r < left or right < x)
                or min(b, bottom) <= max(y, top)):
            return []
        return result + [("Confirm", actions["confirm"])]

    status = [box for line, box, score in rows
              if compact(line).rstrip(".!") == compact(READY) and score >= .84]
    if (picked is not None or len(status) != 1 or status[0][1] <= floor or
            any(term in compact(text) for term in ("confirm", "cancel", "areyousure"))):
        return []
    choices = {compact(name): name for name in DRIVES}
    for line, box, score in rows:
        if compact(line) not in choices:
            continue
        if score < .84 or box[1] <= floor or not _button(img, box, line):
            continue
        name = choices[compact(line)]
        if not names_drive(text, name):
            return []
        result.append((name, box))
    return result
