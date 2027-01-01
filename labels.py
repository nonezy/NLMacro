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
    if "code=403" in compact(text):
        return True
    normalized = re.sub(r"[^a-z]", "", text.casefold())
    return any(token in normalized for token in (
        "unstable", "recharg", "insufficient", "cannot", "notenough", "locked",
        "cooldown", "notready", "unavailable", "alreadyused", "failed", "error",
        "wait", "disconnect", "cantuse", "disabled", "inprogress", "notavailable",
        "sendingrequest", "requestsent", "rejected", "unchanged",
    ))


def names_drive(line, drive):
    """Accept lost OCR spaces between known words, never a partial or repeated name."""
    pattern = r"\s*".join(re.escape(word) for word in drive.casefold().split())
    return len(re.findall(r"(?<![\w-])" + pattern + r"(?![\w-])", line)) == 1


def ready_text(text):
    # Overlapping boxes sometimes read the S at the start of SELECTOR twice.
    # _selector_rows verifies the combined crop before relying on that result.
    return compact(READY) in compact(text.replace("biomes selector", "biome selector"))


def confirmation_text(text, drive):
    """The right-hand log counts available Drives alongside the selected one."""
    # The log's "available." often falls after a line from the dialogue.
    if "available" in text:
        text = re.sub(r"\b(?:[1-9]\s*drives\s*are|1\s*drive\s*is)(?:\s*available)?\b", "", text, count=1)
    words = compact(text)
    return (words.count("drive") == 1 and names_drive(text, drive)
            and words.count("areyousure") == words.count("confirm") == words.count("cancel") == 1
            and (not ready_text(text) or words.count("youhaveselected") == 1))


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


def _selector_rows(img):
    """Join fragments only within one line and only for known menu labels."""
    rows = list(_detected(img))
    choices = {compact(word) for word in DRIVES} | {"areyousure", "areyousure?"}
    i = 0
    while i < len(rows):
        line, box, score = rows[i]
        i += 1
        x, y, r, b = box
        joined, minimum = line, score
        for j in range(i, min(len(rows), i + 6)):
            word, (left, top, right, bottom), confidence = rows[j]
            h = b - y
            if (h <= 0 or not -.6*h <= left-r <= h or right <= r
                    or min(b, bottom) - max(y, top) < .6 * h):
                break
            joined += " " + word
            y, r, b = min(y, top), right, max(b, bottom)
            minimum = min(minimum, confidence)
            if compact(joined).strip("[]") in choices:
                line, box, score, i = joined, (x, y, r, b), minimum, j + 1
                break
            if (ready_text(joined) and 0 < x < r < img.shape[1] and 0 < y < b < img.shape[0]
                    and _word(img[y:b, x:r]).rstrip(".!") == compact(READY)):
                line, box, score, i = READY, (x, y, r, b), minimum, j + 1
                break
        yield line, box, score


def _white(crop):
    # Unknown Void is the only Drive with a white outline. Dim grey is disabled.
    low = crop.min(axis=2)
    neutral = crop.max(axis=2) - low < 25
    if np.mean(neutral & (low >= 215)) < .003:
        return np.zeros_like(low)
    return np.where(neutral & (low >= 175), low, 0)


def _theme(crop, drive):
    """In the selected-Drive dialogue both actions use the selected name's ink."""
    if drive == "Unknown Void Drive":
        return _white if _white(crop).any() else None
    hsv = cv2.cvtColor(crop, cv2.COLOR_RGB2HSV)
    pixels = hsv[(hsv[..., 1] >= 40) & (hsv[..., 2] >= 125)]
    if not len(pixels):
        return None
    hue = int(np.bincount(pixels[:, 0]).argmax())

    def ink(button):
        h, s, v = cv2.split(cv2.cvtColor(button, cv2.COLOR_RGB2HSV))
        delta = np.abs(h.astype(np.int16) - hue)
        return np.where((s >= 40) & (np.minimum(delta, 180 - delta) <= 12), v, 0)

    return ink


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


def selector_close(img, title, expected, origin, detected):
    """Find the single framed X aligned to the moving title and known control."""
    if not expected or not _rgb(img):
        return None
    x, y, r, b = expected
    size = b - y
    if size < 12:
        return None
    ox, oy = origin
    cy = (title[1] + title[3]) // 2
    if abs(cy + oy - (y + b) // 2) > .55*size:
        return None
    left, top = max(0, x - ox - size // 2), max(0, cy - size)
    tile = img[top:cy+size, left:r-ox+size//2]
    if not tile.size:
        return None
    # Whole-frame OCR can skip a single letter. Look for a square border
    # independently, then read the interior at two different margins.
    mask = (tile.max(2) > 105).astype(np.uint8)
    targets = []
    for l, t, w, h, area in cv2.connectedComponentsWithStats(mask)[2][1:]:
        if (min(l, t, tile.shape[1]-l-w, tile.shape[0]-t-h) <= 0
                or not .8*size <= min(w, h) <= max(w, h) <= 1.2*size
                or abs(w-h) > .13*size or not 2.6*size <= area < .42*w*h):
            continue
        x0, y0 = int(left+l), int(top+t)
        if (not x < x0 + ox + w//2 < r or title[2] >= x0
                or abs(y0 + h//2 - cy) > size // 4):
            continue
        if detected:
            dl, dt, dr, db = detected
            if not (x0 < (dl+dr)//2 < x0+w and y0 < (dt+db)//2 < y0+h):
                continue
        edges = mask[t:t+h, l:l+w]
        band = max(2, size // 10)
        if any(side.max(0).mean() < .85 for side in
               (edges[:band], edges[-band:], edges[:, :band].T, edges[:, -band:].T)):
            continue
        if all(_word(tile[t+p:t+h-p, l+p:l+w-p]) == "x" for p in (round(size*.10), round(size*.16))):
            targets.append((x0+ox, y0+oy, int(x0+ox+w), int(y0+oy+h)))
    return targets[0] if len(targets) == 1 else None


def selector(img, W, H, want=None, picked=None):
    """Return local (label, box) pairs for a ready list or one exact confirmation."""
    if (not _rgb(img) or img.shape[0] > H or img.shape[1] > W or
            min(img.shape[:2]) < 48 or want not in DRIVES | {"Confirm", None}):
        return []
    rows = list(_selector_rows(img))
    text = " ".join(line for line, _, _ in rows)
    titles = [(box, score) for line, box, score in rows if compact(line) == compact(TITLE)]
    if len(titles) != 1 or titles[0][1] < .84:
        return []
    title = titles[0][0]
    if not (0 < title[0] < title[2] < img.shape[1] and 0 < title[1] < title[3] < img.shape[0]):
        return []
    result = [(TITLE, title)]
    if blocked(text):
        for line, box, score in rows:
            if line == "x" and score >= .84:
                result.append(("Close", box))
            if "recharg" in line:
                result.append(("RECHARGING...", box))
            if "unstable" in line:
                result.append(("CONNECTION UNSTABLE", box))
        return result

    floor = title[3]
    status = [box for line, box, score in rows
              if compact(line).rstrip(".!") == compact(READY) and score >= .84]
    if want == "Confirm":
        if picked not in DRIVES or not confirmation_text(text, picked):
            return []
        selected = [box for line, box, score in rows if names_drive(line, picked) and score >= .84]
        if len(selected) != 1:
            return []
        x, y, r, b = selected[0]
        if not (0 < x < r < img.shape[1] and floor < y < b < img.shape[0]):
            return []
        crop = img[y:b, x:r]
        if not names_drive(ocr.read_word(crop).casefold(), picked):
            return []
        # The selector keeps its READY footer during confirmation. Older
        # prompts without that footer must still have distinct green/red actions.
        themed = ready_text(text)
        theme = _theme(crop, picked) if themed else None
        if themed:
            questions = [box for line, box, score in rows
                         if compact(line).rstrip("?") == "areyousure" and score >= .84]
            if (len(status) != 1 or theme is None or len(questions) != 1
                    or questions[0][1] < b or not x < (questions[0][0] + questions[0][2]) / 2 < r):
                return []
            floor = questions[0][3]
        actions = {}
        for line, box, score in rows:
            if line in ("confirm", "cancel"):
                ink = theme or (green if line == "confirm" else red)
                if (line in actions or score < .84 or box[1] <= floor or
                        not _button(img, box, line, ink)):
                    return []
                actions[line] = box
        if actions.keys() != {"confirm", "cancel"}:
            return []
        x, y, r, b = actions["confirm"]
        left, top, right, bottom = actions["cancel"]
        if (min(y, top) < selected[0][3] or r >= left or min(b, bottom) <= max(y, top)
                or (themed and (status[0][1] <= max(b, bottom)
                                or not x < (selected[0][0] + selected[0][2]) / 2 < right))):
            return []
        return result + [("Confirm", actions["confirm"])]

    if (picked is not None or len(status) != 1 or status[0][1] <= floor or
            any(term in compact(text) for term in ("confirm", "cancel", "areyousure", "youhaveselected"))):
        return []
    choices = {compact(name): name for name in DRIVES}
    for line, box, score in rows:
        if compact(line) not in choices:
            continue
        name = choices[compact(line)]
        ink = _white if name == "Unknown Void Drive" else None
        if score < .84 or box[1] <= floor or not _button(img, box, line, ink):
            continue
        if not names_drive(text, name):
            return []
        result.append((name, box))
    return result
