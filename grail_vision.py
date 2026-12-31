"""Visual checks for the Grail route in the overhead view.

Only the movement controller uses these checks. The matching item and Offer
prompt still need separate confirmation before submitting an offering.
"""
import cv2
import numpy as np


def _overhead(rgb):
    return (rgb is not None and rgb.ndim == 3 and rgb.shape[2] == 3
            and rgb.shape[0] >= 360 and rgb.shape[1] >= 1.1 * rgb.shape[0])


def _tread_gray(rgb):
    """Use the red channel when deep red light obscures the tread in luma."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    if np.median(gray) < 18 and np.median(rgb[..., 0]) > np.median(gray)*1.3:
        return rgb[..., 0].astype(np.float32)
    return gray


def _diamond_ridges(gray, *, small=False):
    """Distinguish both directions of metal tread from rows of square studs."""
    # In HELL the two ridges can differ by only a few grey levels. Preserve
    # those differences through smoothing without amplifying sensor noise
    # in an otherwise featureless black frame.
    if np.median(gray) < 18:
        low, high = np.percentile(gray, (2, 98))
        if high - low < 3:
            return False
        gray = gray.astype(np.float32) * 6
    if small:
        # Beam samples are small enough for a name tag to dominate the contrast.
        gray = np.clip(gray, *np.percentile(gray, (4, 94))).astype(np.float32)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    dx = cv2.Sobel(gray, cv2.CV_32F, 1, 0)
    dy = cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    power = dx*dx + dy*dy
    fraction, minimum, share = (.15, .065, .43) if small else (.16, .07, .5)
    # Keep faint tread visible through dust, with a noise floor for flat areas.
    edges = power > max(6**2, fraction * power.mean())
    # 2xy / (x²+y²) is ±1 on the two diagonals, 0 on square brick edges.
    cross = 2*dx*dy
    rising = np.mean(edges & (cross > .8 * power))
    falling = np.mean(edges & (-cross > .8 * power))
    return bool(min(rising, falling) > minimum and rising + falling > share * edges.mean())


def grail_ledge(rgb, second=False):
    """Return None if the blue night fog has obscured the landing."""
    if not _overhead(rgb):
        return False
    h, w = rgb.shape[:2]
    # Offsets from centre in a 508 px high view, independent of the HUD scale.
    x, y, width, height = (-231, -75, 76, 51) if second else (-269, -63, 148, 51)
    scale = h / 508
    top, left = round(h/2 + scale*y), round(w/2 + scale*x)
    patch = rgb[top:top+round(height*scale), left:left+round(width*scale)]
    scaled = cv2.resize(patch, (width, height), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(scaled, cv2.COLOR_RGB2GRAY)
    if _diamond_ridges(gray):
        return True
    if second:
        # With the avatar slightly farther left, the outer sample straddles
        # the sky and the landing. Require both inner plates and a clear
        # gap below the right plate. A single patch of tread is insufficient.
        def tread(dx, dy, width, height):
            l, t = round(w / 2 + scale * dx), round(h / 2 + scale * dy)
            tile = rgb[t:t + round(height * scale), l:l + round(width * scale)]
            sample = cv2.resize(tile, (width, height), interpolation=cv2.INTER_AREA)
            return _diamond_ridges(_tread_gray(sample))

        if (tread(-177, -57, 46, 34) and tread(-117, -52, 35, 26)
                and not tread(-112, -3, 44, 32) and not tread(-238, -74, 34, 32)):
            return True
    if np.median(gray) >= 18:
        return False
    # In CORRUPTION the blue channel can be the only one with ridges.
    red, blue = scaled[..., 0], scaled[..., 2]
    if np.median(blue) > 2 * np.median(red) and _diamond_ridges(blue):
        return True
    # In HELL require both dim diagonals and a matching red tread.
    if _diamond_ridges(gray, small=True) and _diamond_ridges(red):
        return True
    # In the darkest part of CORRUPTION the metal and adjacent wall
    # both disappear. Wait for contrast instead of inferring a missed jump.
    if (0 < np.median(gray) <= 3 and np.percentile(gray, 95) <= 5
            and 3 <= np.median(blue) <= 5 and np.ptp(blue) > 0):
        return None
    return False


def _beam_behind(rgb):
    """Measure a continuous section of the beam behind the avatar."""
    h, w = rgb.shape[:2]
    s = h / 508
    height, offset = 48, 148
    crop = rgb[round(h/2 - offset*s):round(h/2 - (offset-height)*s),
               round(w/2 - 60*s):round(w/2 + 60*s)]
    patch = cv2.resize(crop, (120, height), interpolation=cv2.INTER_AREA).astype(np.float32)
    warmth = patch[..., 0] - patch[..., 2]
    # Project each row back to the same centre as the near measurement.
    rows = np.arange(height)[:, None]
    shift = np.rint((offset - 61 - rows)*.075).astype(int)
    profile = np.median(warmth[rows, np.arange(15, 105) + shift], axis=0)
    floor, level = np.percentile(profile, (45, 90))
    if level < 3 or level - floor < (9 if level < 9 else 6):
        return None
    threshold = .7 * level + .3 * (floor if level < 9 else max(0, floor))
    ix = np.flatnonzero(profile > threshold)
    ix = ix[(ix >= 14) & (ix <= 78)]
    if not 23 <= len(ix) <= 29 or np.ptp(ix) > len(ix):
        return None
    return round(float(ix.mean())) - 45, threshold


def beam_position(rgb):
    """Return (lateral offset, remaining length) at reference height 508, or None."""
    if not _overhead(rgb):
        return None
    h, w = rgb.shape[:2]
    s = h / 508
    crop = rgb[round(h/2 - 96*s):round(h/2 + 176*s),
               round(w/2 - 80*s):round(w/2 + 80*s)]
    patch = cv2.resize(crop, (160, 272), interpolation=cv2.INTER_AREA).astype(np.float32)
    gray = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)

    def plate(x, y, width, height):
        # A cool background can hide a red-lit landing in the full crop.
        piece = _tread_gray(patch[96+y:96+y+height, 80+x:80+x+width])
        return _diamond_ridges(piece * 4 if dark else piece, small=True)

    # Behind the avatar, the warm beam is 26 px wide against cooler surfaces.
    # In HEAVEN the tread beside the beam is brighter than the wood,
    # but also redder. Green minus blue separates wood from the shaded
    # vertical face of the same orange platform. The beam covers about
    # 26 of these 90 columns, so its luminance is near the 15th percentile.
    bright = np.median(gray) > 140
    if bright:
        brightness = np.median(gray[16:54, 35:125], axis=0)
        warmth = patch[..., 1] - patch[..., 2]
        warmth[gray >= np.percentile(brightness, 15) + 30] = 0
    else:
        warmth = patch[..., 0] - patch[..., 2]
    line = np.median(warmth[16:54, 35:125], axis=0)
    floor, level = np.percentile(line, (45, 90))
    # RAINY at night shifts the whole view towards blue. Accept a dim exit
    # only if the beam ends here and three pieces of the landing are visible.
    title = not bright and np.count_nonzero(patch[16:54, 65:95, 2] > 180) >= 60
    dark = level < 9 and not title
    if dark:
        if level - floor < 6 or np.median(gray) > 45:
            return None
        warmth = (warmth - floor) * 4
        line = (line - floor) * 4
        level = (level - floor) * 4
        floor = 0
    # In a sand storm the wall also looks red. Measure the beam against it.
    threshold = .7 * level + .3 * max(0, floor)
    ix = np.flatnonzero(line > threshold)
    # The wall can reflect light even outside AURORA. Ignore only columns
    # beyond the full width of a beam at any allowed lateral offset.
    ix = ix[(ix >= 14) & (ix <= 78)]
    # When a glowing title covers the near strip, the farther section
    # can confirm a landing, never justify a forward step.
    obscured = level < 9 or not 21 <= len(ix) <= 31 or np.ptp(ix) > len(ix) + 1
    if obscured:
        if not title:
            return None
        distant = _beam_behind(rgb)
        if distant is None:
            return None
        center, threshold = distant
    else:
        center = round(float(ix.mean())) - 45
    # A full half-width offset is safe only when already on metal.
    # The forward correction below still requires much closer alignment.
    if not -13 <= center <= 16:
        return None
    # Perspective tilts this beam left by about 7.5 px per 100 px.
    y = np.arange(32, 150)
    x = np.rint(center - .075*(y + 61)).astype(int)
    strip = (96+y[:, None], 80+x[:, None]+np.arange(-6, 7))
    warm = np.median(warmth[strip], axis=1) > threshold
    tip = np.flatnonzero(~warm)
    if not len(tip):
        return None
    end = int(y[tip[0]])
    # When standing on the landing, a second brown wall is visible beyond it.
    # Check only the first 32 pixels of metal in this case.
    after = warm[tip[0]:]
    if (after[:32] if end <= 44 else after).sum() > 5:
        return None
    if dark:
        if (end <= 44 and plate(-34, 24, 33, 40)
                and plate(25, 16, 38, 42) and plate(34, -26, 22, 38)):
            return center, 0
        return None
    if obscured:
        if (end <= 44 and (plate(-52, 16, 29, 30)
                           or (center > 0 and plate(-44, 18, 30, 25)))
                and (plate(30, -19, 20, 36)
                     # Gift boxes can hide the right edge. Check both
                     # the lower tread and its separate tab to the right.
                     or (plate(-34, 26, 40, 24) and plate(18, 32, 34, 24)))):
            return center, 0
        return None
    if end <= 44:
        # A right-shifted exit puts the outside corner across the left sample.
        if (plate(32, -19, 18, 36)
                and (plate(-52, 16, 29, 30) or (center > 0 and plate(-44, 18, 30, 25)))):
            return center, 0
    elif (-6 <= center <= 10 and end <= 140 and plate(-52, end-10, 29, 36)
          and plate(18, end-40, 32, 48)):
        return center, end
    return None


def _near_vip_ladder(wood):
    # When the character falls closer to the ladder, the two rails meet
    # at a steeper angle and only three clear gaps remain before the wall.
    x = np.arange(54, 170)
    top = 72 + np.rint(.65 * x).astype(int)
    end = x[-34:]
    bottom = 376 - np.rint(.78 * end).astype(int)
    if (wood[top, x].mean() < .85 or wood[bottom, end].mean() < .85
            or wood[top - 30, x].mean() > .1 or wood[192:230, 185:201].mean() > .1
            or wood[192:230, 8:39].mean() > .1):
        return False
    rungs = wood[195:222, :162].mean(axis=0) > .5
    starts = np.flatnonzero(rungs[1:] & ~rungs[:-1]) + 1
    if not 3 <= len(starts) <= 6 or not 44 <= starts[0] <= 65:
        return False
    a, b = np.diff(starts[:3])
    return bool(33 <= a <= 45 and 19 <= b <= 30 and b + 6 < a)


def _vip_ladder_side(view):
    """Check the two rails and receding rungs when dark ground hides the studs."""
    red, green, blue = cv2.split(view[:, :201].astype(np.int16))
    wood = (red >= 32) & (red >= green + 10) & (green >= blue + 6) & (red > 1.3 * green)
    if _near_vip_ladder(wood):
        return True
    # From the foot of the ladder the upper rail slopes down towards
    # the centre of the frame. Only part of the lower rail is in view.
    x = np.arange(12, 134)
    top = 125 + np.rint(.39 * x).astype(int)
    end = x[-36:]
    bottom = 316 - np.rint(.50 * end).astype(int)
    if (wood[top, x].mean() < .85 or wood[bottom, end].mean() < .85
            or wood[top - 33, x].mean() > .1 or wood[192:230, 148:168].mean() > .1):
        return False
    # A solid wall, the UI and parallel, equally spaced bars are not a ladder.
    rungs = wood[194:226, :147].mean(axis=0) > .5
    # The first partial rung may start just inside the crop after scaling.
    starts = np.flatnonzero(rungs[9:] & ~rungs[8:-1]) + 9
    if not 4 <= len(starts) <= 6 or not 19 <= starts[0] <= 40:
        return False
    a, b, c = np.diff(starts[:4])
    return bool(28 <= a <= 43 and 20 <= b < a and 12 <= c < b)


def below_vip_ladder(rgb):
    """At the first rest, the ground beside the tower is still at foot level."""
    if not _overhead(rgb) or rgb.shape[1] < 1.5 * rgb.shape[0]:
        return False
    h, w = rgb.shape[:2]
    half = round(.55*h)
    crop = rgb[round(.15*h):round(.84*h), w//2-half:w//2+half]
    scaled = cv2.resize(crop, (440, 280), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(scaled, cv2.COLOR_RGB2GRAY).astype(np.float32)
    left, right = gray[:, 10:130], gray[:, 302:420]
    # Look past the name tag. The darker wall and uninterrupted strip of
    # ground must be side by side at all four heights, even in a sand storm.
    wall, floor = (np.median(part.reshape(4, 70, -1), axis=(1, 2)) for part in (left, right))
    if max(floor) < 24 and _vip_ladder_side(scaled):
        return True
    if min(floor - wall) < 5 or np.ptp(floor) > .22 * np.median(floor):
        return False
    # The pitch is 11 px from ground level and 9 px from the low step.
    # Require the same grid in both axes, allowing for perspective.
    detail = right - cv2.GaussianBlur(right, (11, 11), 2.5)
    # A thin, dark platform edge can carry more energy than the entire
    # stud pattern in snow. Limit its contrast before correlating the grid.
    detail = np.clip(detail, *np.percentile(detail, (2.5, 97.5)))
    power = np.mean(detail * detail)
    if power <= 2.25:
        return False
    return any(np.mean(detail[:, n:] * detail[:, :-n]) > .6 * power
               and any(np.mean(detail[m:] * detail[:-m]) > .2 * power for m in (n, n+1))
               for n in (9, 10, 11))


def _bench_detail(rgb):
    h, w = rgb.shape[:2]
    half = round(.75*h)
    crop = rgb[round(.14*h):round(.84*h), w//2-half:w//2+half]
    scaled = cv2.resize(crop, (408, 192), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(scaled, cv2.COLOR_RGB2GRAY).astype(np.float32)
    detail = gray - cv2.GaussianBlur(gray, (9, 9), 1.8)
    # Ignore the avatar, name and aura in the middle four columns.
    tiles = detail.reshape(4, 48, 12, 34).transpose(0, 2, 1, 3)
    return np.concatenate((tiles[:, :4], tiles[:, 8:]), axis=1)


def falling_at_bench(first, middle, last):
    """During the bench pause, require sustained motion of textured scenery."""
    frames = first, middle, last
    if any(not _overhead(frame) or frame.shape[1] < 1.5 * frame.shape[0]
           or frame.shape != first.shape for frame in frames):
        return False
    a, b, c = map(_bench_detail, frames)
    for tiles in (a, b, c):
        # Isolated noise also changes between captures. Require edges
        # spanning adjacent pixels in at least ten textured tiles.
        power = np.mean(tiles * tiles, axis=(2, 3))
        adjacent = np.mean(tiles[..., 1:] * tiles[..., :-1], axis=(2, 3))
        if np.count_nonzero((power > 1.3) & (adjacent > .2 * power)) < 10:
            return False

    def moving(x, y):
        px, py = (np.mean(tile * tile, axis=(2, 3)) for tile in (x, y))
        keep = (px > 1.3) & (py > 1.3)
        correlation = np.mean(x * y, axis=(2, 3)) / np.sqrt(px * py + 1e-6)
        return (np.count_nonzero(keep & (correlation < .37)) >= 10
                and np.count_nonzero(keep & (correlation > .72)) <= 4)

    # A flash or a single bad capture must not cause a respawn.
    return moving(a, b) and moving(b, c) and moving(a, c)


def _vip_pair(first, last):
    return (isinstance(first, np.ndarray) and isinstance(last, np.ndarray)
            and first.shape == last.shape and first.dtype == last.dtype == np.uint8
            and _overhead(first) and first.shape[1] >= 1.5 * first.shape[0])


def _vip_patch(rgb, x, y, width, height):
    """Sample a small region of the fixed overhead camera at a 720p scale."""
    h, w = rgb.shape[:2]
    s = h / 720
    left, top = round(w / 2 + x * s), round(h / 2 + y * s)
    crop = rgb[top:top + round(height * s), left:left + round(width * s)]
    return cv2.resize(crop, (width, height), interpolation=cv2.INTER_AREA)


def _vip_bridge_end(rgb):
    """Project the slanted copper walkway to its near end, relative to centre."""
    strip = _vip_patch(rgb, -163, -297, 325, 268).astype(np.float32)
    warm = strip[..., 0] - strip[..., 2]
    floor, face = np.percentile(warm, (50, 90), axis=1)
    # Sandstorm lighting can leave only seven levels between copper and fog.
    # Keep the width, slope, span and two-view agreement requirements.
    mask = warm > np.maximum(floor + 6, (floor + face) / 2)[:, None]
    left = mask.argmax(axis=1)
    right = mask.shape[1] - 1 - mask[:, ::-1].argmax(axis=1)
    width = right - left + 1
    rows = np.flatnonzero((width >= 55) & (width <= 85) & (mask.sum(axis=1) >= 52))
    if len(rows) < 70:
        return None
    # The centre moves left by a pixel every five rows. A vertical wall,
    # name tag or patch of sky cannot establish the end of the walkway.
    projected = (left[rows] + right[rows]) * .5 + rows * .2
    centre = np.median(projected)
    stable = rows[np.abs(projected - centre) < 4]
    if len(stable) < 65 or np.ptp(stable) < 85 or stable[-1] >= len(mask) - 1:
        return None
    # Check below the reference row as well. At some scales the near end
    # falls exactly on the old crop boundary. Do not extrapolate past it.
    return round(float(centre - .2 * min(stable[-1], 222) - 163))


def vip_bridge_right(first, last):
    """Only steer left if both views place the avatar past the right edge."""
    if not _vip_pair(first, last):
        return False
    a, b = _vip_bridge_end(first), _vip_bridge_end(last)
    return (a is not None and b is not None and abs(a - b) <= 4
            and -70 <= a <= -45 and -70 <= b <= -45)


def _vip_stair_edge(rgb):
    """Lower edge of the wide tread, before stepping forward on the VIP stairs."""
    strip = _vip_patch(rgb, -152, -98, 76, 144)
    red, _, blue = cv2.split(strip.astype(np.float32))
    contrast = (blue - red) / (red + blue + 8)
    # A silver tread is followed by the brown face of the step.
    upper = np.median(contrast[51:76])
    lower = np.median(contrast[116:136])
    if upper < .025 or lower > -.025 or upper - lower < .14:
        return None
    if not _diamond_ridges(_tread_gray(strip[33:82]), small=True):
        return None
    row = np.median(contrast, axis=1)
    warm = row < (upper + lower) / 2
    if warm[51:76].mean() > .15 or warm[116:136].mean() < .85:
        return None
    edge = int(warm[73:117].argmax()) + 73
    if warm[edge:edge+15].mean() < .85:
        return None
    return edge - 98


def vip_stair_shorter(first, last):
    """Only shorten W after two still views of the lower landing edge."""
    if not _vip_pair(first, last):
        return False
    a, b = _vip_stair_edge(first), _vip_stair_edge(last)
    return (a is not None and b is not None and -13 <= a <= 9
            and -13 <= b <= 9 and abs(a - b) <= 3)


def _vip_turn_edge(rgb):
    """Top of the right tread after the first jump beyond the bench."""
    # The far corner can put the tread only 54 px above the avatar.
    # Leave a full texture sample below even the lowest candidate edge.
    strip = _vip_patch(rgb, 164, -130, 39, 134)
    blur = cv2.GaussianBlur(strip, (5, 5), .95)
    edges = cv2.absdiff(blur[2:88], blur[:86])
    profile = np.median(np.maximum(edges[..., 0], edges[..., 2]), axis=1)
    row = int(profile.argmax()) + 1
    if profile[row - 1] < 9:
        # A dim blue tread can differ from the wall by only a few levels.
        # Require a positive step across most columns, then verify its ridges.
        if row < 7 or profile[row - 1] < 2:
            return None
        before = strip[row-7:row-2].mean(axis=0)
        after = strip[row+2:row+7].mean(axis=0)
        gain = np.maximum((after - before)[:, 0], (after - before)[:, 2])
        if (np.median(after) >= 20 or np.median(gain) < 5
                or np.count_nonzero(gain > 2) < 33):
            return None
    if not _diamond_ridges(_tread_gray(strip[row+3:row+47]), small=True):
        return None
    return row - 130


def vip_turn_extension(first, last):
    """Correct a short approach to the corner within the pause before A."""
    if not _vip_pair(first, last):
        return 0.
    a, b = _vip_turn_edge(first), _vip_turn_edge(last)
    if a is None or b is None or abs(a - b) > 3 or not (-91 <= min(a, b) <= max(a, b) <= -49):
        return 0.
    # Aim for the centre of the landing band at ~350 px/s. Even for a
    # 53 px miss the cap leaves 222 ms of rest before A.
    return min(.150, round(((a + b) / 2 + 107) / 350, 3))


def _vip_missed_step(rgb):
    def tread(x, y):
        return _diamond_ridges(_tread_gray(_vip_patch(rgb, x, y, 64, 58)), small=True)

    # A missed turn leaves a single large tread almost under the avatar on
    # the right. A correct landing has a smaller step well to the left.
    if (tread(68, 112) and tread(146, 114) and tread(97, 183)
            and not tread(-195, 153) and not tread(-214, 183)):
        return "corner"
    # The avatar can come to rest below the bench before the motion check.
    # On the lower stairs three steps surround it and the far right is bare.
    if (tread(15, -148) and tread(74, 17) and tread(-143, -42)
            and not tread(248, 48)):
        return "stairs"
    return None


def missed_vip_corner(first, last):
    """Require the wrong landing geometry twice. An unclear view is not a miss."""
    if not _vip_pair(first, last):
        return False
    missed = _vip_missed_step(first)
    return missed is not None and missed == _vip_missed_step(last)


def missed_left_ledge(rgb):
    """The lower wall is flanked by two large plates after a failed A jump."""
    if not _overhead(rgb) or rgb.shape[1] < 1.5 * rgb.shape[0]:
        return False
    h, w = rgb.shape[:2]
    s = h / 508

    def plate(x, y, width, height):
        x0, y0 = round(w/2 + x*s), round(h/2 + y*s)
        patch = rgb[y0:y0+round(height*s), x0:x0+round(width*s)]
        scaled = cv2.resize(patch, (width, height), interpolation=cv2.INTER_AREA)
        return _diamond_ridges(_tread_gray(scaled), small=True)

    # From the upper ledge the left plate is smaller and closer to centre.
    # Only use the main right plate. Its outer tab moves with the step height.
    return (plate(-300, 82, 88, 100) and plate(162, -45, 103, 31)
            and not plate(-112, 60, 49, 67))


def upper_stairs(rgb):
    """Just before the long W jump, locate two upper treads and the lower platform."""
    if not _overhead(rgb):
        return False
    h, w = rgb.shape[:2]
    s = h / 508
    crop = rgb[round(h/2 - 220*s):round(h/2 + 150*s),
               round(w/2 - 80*s):round(w/2 + 130*s)]
    scaled = cv2.resize(crop, (210, 370), interpolation=cv2.INTER_AREA)
    gray = _tread_gray(scaled)
    # Snow beside the upper step can look like tread. Only the gap above
    # the lower platform is a reliable negative check.
    return (_diamond_ridges(gray[21:82, 48:71], small=True)
            and _diamond_ridges(gray[8:39, 94:165], small=True)
            and _diamond_ridges(gray[329:365, 121:198], small=True)
            and not _diamond_ridges(gray[266:299, 34:171], small=True))


def upper_ledge(rgb):
    """Check that the landing is below the avatar before the .81 s step left."""
    if not _overhead(rgb):
        return False
    h, w = rgb.shape[:2]
    s = h / 508
    crop = rgb[round(h/2 - 60*s):round(h/2 + 186*s),
               round(w/2 - 160*s):round(w/2)]
    gray = _tread_gray(cv2.resize(crop, (160, 246), interpolation=cv2.INTER_AREA))
    return (_diamond_ridges(gray[173:204, 32:115], small=True)
            and _diamond_ridges(gray[205:238, 88:142], small=True)
            # Floating aura effects can draw diagonal ribbons over the
            # avatar. Check the same gap farther left and below them.
            and not _diamond_ridges(gray[99:128, 30:92], small=True))


_WATER_MIN = (95, 182, 225)
_WATER_MAX = (172, 225, 255)


def _notched(contour, bounds, *, sidebar=False, flat_ends=False):
    """Check for matching inward corners on opposite sides of the cup."""
    x, y, w, h = bounds
    poly = cv2.approxPolyDP(contour, 4.5 if flat_ends else 3, True).reshape(-1, 2).astype(float)
    # Signed distance from each vertex to the chord joining its neighbours.
    previous = np.roll(poly, 1, axis=0)
    chord = np.roll(poly, -1, axis=0) - previous
    tip = poly - previous
    length = np.maximum(1, np.linalg.norm(chord, axis=1))
    dip = (tip[:, 0]*chord[:, 1] - tip[:, 1]*chord[:, 0]) / length
    inward = (dip > 5) & (dip < 21)
    u, v = (poly[:, 0]-x)/w, (poly[:, 1]-y)/h
    if sidebar:
        # A toolbar button can hide a few pixels of the left notch. Only
        # accept this orientation with a deep opposite notch and metal rim.
        left = (dip > 3.5) & (dip < 18) & (u > .025) & (u < .18) & (abs(v-.51) < .09)
        right = (dip > 10) & (dip < 20) & (u > .79) & (u < .91) & (abs(v-.44) < .09)
        return bool(np.any(left) and np.any(right))
    def opposite(across, along):
        middle = inward & (along > .27) & (along < .69)
        return bool(np.any(middle & (across > .04) & (across < .21))
                    and np.any(middle & (across > .79) & (across < .96)))

    if flat_ends:
        return opposite(u, v) and opposite(v, u)
    return opposite(u, v) or opposite(v, u)


def cup_in_range(dx, dy, *, vip=False):
    """A VIP landing can leave the cup farther left, almost level with the avatar."""
    return ((-.65 <= dx <= .32 and abs(dy) <= .22)
            or (vip and -.72 <= dx < -.65 and -.105 <= dy <= .05))


def _cup_outlines(mask, water, rgb, *, vip):
    for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        bounds = cv2.boundingRect(contour)
        x, y, w, h = bounds
        dx = (x + w/2 - rgb.shape[1]/2)/508
        dy = (y + h/2 - 254)/508
        if not (cup_in_range(dx, dy, vip=vip) and (dx >= -.65 or x > 0)
                and 106 <= w <= 160 and 98 <= h <= 155 and .85 <= w/h <= 1.26):
            continue
        _, (major, minor), angle = cv2.minAreaRect(contour)
        if not (32 < angle % 90 < 58 and major*minor > 0
                and .39 < cv2.contourArea(contour)/(major*minor) < .95):
            continue
        extra = dx < -.70 or (dx < -.65 and dy < -.05)
        if extra:
            cx, cy = round(x+w/2), round(y+h/2)
            rim = rgb[cy-34:cy+32, cx+163:cx+229]
            if not _diamond_ridges(_tread_gray(rim), small=True):
                continue
        if not _notched(contour, bounds, sidebar=extra and x < 55):
            # From below the regular landing, a short flat edge can split
            # one notch into two shallow ones. Require all four after
            # smoothing, and only use this view to steer, never to arrive.
            if (vip or dx > -.26 or dy >= -.115 or at_grail((dx, dy))
                    or not _notched(contour, bounds, flat_ends=True)):
                continue
        # The blue component distinguishes water from dimly lit snow. Only
        # measure the original pixels even when the prompt split the outline.
        blue = rgb[y:y+h, x:x+w, 2][water[y:y+h, x:x+w] != 0]
        if len(blue) >= 1700 and np.median(blue) >= 235:
            yield dx, dy


def _pending_roll_panel(rgb):
    """Recognize the two label colours and the eight tinted corners at 508p."""
    # A pending aura dims the world to 80% brightness. Do not loosen the
    # water thresholds for blue snow, abrupt biome changes or a partial UI.
    strip = cv2.resize(rgb[415:446], (900, 31), interpolation=cv2.INTER_AREA)
    for x, low, high in ((360, (53, 96, 152), (144, 202, 255)),
                         (540, (143, 39, 41), (255, 122, 126))):
        crop = strip[:, x-70:x+70]
        red, green, blue = cv2.split(crop)
        tint = cv2.subtract(blue, red) if x == 360 else cv2.subtract(red, cv2.max(green, blue))
        mask = cv2.inRange(crop, low, high)
        mask[tint < 73] = 0
        if not 35 <= cv2.countNonZero(mask[8:27, 43:97]) <= 260:
            return False
        # A thin corner can lose pixels when shrinking a 720p capture.
        # Require evidence at all four corners and sufficient total coverage.
        corners = [cv2.countNonZero(mask[row:row+9, col:col+10])
                   for col in (0, 129) for row in (0, 22)]
        if min(corners) < 2 or max(corners) > 40 or sum(corners) < 20:
            return False
    return True


def grail_position(rgb, *, vip=False):
    """Locate a unique cup in viewport heights, relative to the avatar."""
    if rgb is None or rgb.ndim != 3 or rgb.shape[2] != 3:
        return None
    h, w = rgb.shape[:2]
    if h < 240 or w < 1.1*h:
        return None
    rgb = cv2.resize(rgb, (round(508*w/h), 508), interpolation=cv2.INTER_AREA)
    if vip and _pending_roll_panel(rgb):
        rgb = cv2.convertScaleAbs(rgb, alpha=1.25)
    water = cv2.inRange(rgb, _WATER_MIN, _WATER_MAX)
    if cv2.countNonZero(water) < 2200:
        return None
    matches = list(_cup_outlines(water, water, rgb, vip=vip))
    if not matches:
        # The horizontal Offer prompt sometimes covers the entire middle.
        joined = cv2.morphologyEx(water, cv2.MORPH_CLOSE, np.ones((49, 1), np.uint8))
        matches = list(_cup_outlines(joined, water, rgb, vip=vip))
    return matches[0] if len(matches) == 1 else None


def at_grail(position):
    """A close cup confirms position, never permission to submit an item."""
    return position is not None and position[0]**2 + position[1]**2 <= .31**2
