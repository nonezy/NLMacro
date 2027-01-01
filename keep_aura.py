"""Return to one verified Regular aura without typing into Roblox or searching other slots."""
import time

import cv2

import biome
import fishing
import game
import ocr
import points
from aura_data import AURAS
from aura_watch import UNKNOWN
from localization import tr


def slot_key(number):
    if type(number) is not int or not 1 <= number <= 16:
        raise ValueError
    row, col = divmod(number - 1, 8)
    return f"auraStorageAuraCell[{row + 1},{col + 1}]"


def shifted(layout, key):
    origin = points.rule_box(fishing.AURA_REGULAR)
    box = points.rule_box(key)
    if not origin or not box:
        return None
    x, y = layout[fishing.AURA_REGULAR][:2]
    return tuple(value + offset for value, offset in zip(box, (x - origin[0], y - origin[1]) * 2))


def normalized(text):
    return "".join(char for char in text.casefold() if char.isalnum())


def supported(index):
    if type(index) is not int or not 1 <= index <= len(AURAS):
        return False
    name, base, _ = AURAS[index - 1]
    return bool(base and normalized(name))


def matches(lines, name):
    """Compare the complete displayed name and rarity with one catalog entry."""
    key = normalized(name)
    if not key:
        return False
    title = normalized("".join(lines))
    for label, base, overrides in AURAS:
        if label == name and base:
            return any(title == f"{key}1in{n}" for n in (base, *overrides.values()))
    return False


def read_label(rgb):
    """Split the two lines to keep the narrow '1 in' from merging with the denominator."""
    h, w = rgb.shape[:2]
    # Keep descenders in the title. A small overlap gives the rarity an upper
    # margin without including the horizontal divider beneath it.
    top = rgb[:round(h * .59)]
    bottom = rgb[round(h * .58):round(h * .86)]
    # A long rarity can extend into either margin in just one bright RGB channel.
    margin = round(w * .24)
    if margin and bottom[:, :margin].max() < 140 and bottom[:, -margin:].max() < 140:
        bottom = bottom[:, margin:-margin]

    def word(part):
        scale = 56 / len(part)
        return ocr.read_word(cv2.resize(part, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC))

    return word(top), word(bottom)


def _compact_rarity(rgb, name, key, lines):
    """900p storage can omit a dim second line or merge an italic 'in'."""
    if not lines or normalized(lines[0]) != normalized(name):
        return False
    if len(lines) == 1 and key == normalized(name):
        # Dark colored text needs the original channels. Require two complete
        # crops to agree, including the denominator, under two exact titles.
        if max(rgb[29:45, :42].max(), rgb[29:45, 188:].max()) >= 140:
            return False
        readings = []
        for section in (rgb[28:45, 42:188], rgb[28:48, 40:190]):
            larger = cv2.resize(section, None, fx=2, fy=3, interpolation=cv2.INTER_CUBIC)
            readings.append(normalized(ocr.read_word(larger)))
        return readings[0] == readings[1] and matches((name, readings[0]), name)
    if (len(lines) != 2 or not any(char.isdigit() for char in lines[1])
            or any(normalized(label) == key and label != name for label, _, _ in AURAS)):
        return False
    band = rgb[28:44].min(axis=2)
    if max(band[:, :40].max(), band[:, 190:].max()) >= 140:
        return False
    light = cv2.cvtColor(band[:, 40:190], cv2.COLOR_GRAY2RGB)
    native = ocr.read_word(light)
    if normalized(native).startswith("1in") and normalized(native)[3:].isdecimal():
        return matches((name, native), name)
    larger = cv2.resize(light, None, fx=3.5, fy=3.5, interpolation=cv2.INTER_CUBIC)
    return matches((name, ocr.read_word(larger)), name)


def _preview_matches(rgb, name):
    title, rarity = read_label(rgb)
    if matches((title, rarity), name):
        return True
    # A long title can occupy both lines, so read the whole preview too.
    lines = ocr.read_lines(rgb)
    if matches(lines, name):
        return True
    # At 900p the glow around italic lettering can join "in" to the
    # denominator. Keep the full name and read the white strokes separately.
    # A conflicting name or an already legible rarity blocks this fallback.
    key = normalized(title)
    # A vertical shadow through the transparent panel can add an extra
    # stroke. The detector sometimes splits "1 in 10,000" into two boxes
    # sharing the first digit. Require the same full number from both views.
    if rgb.shape[:2] == (49, 230) and len(lines) == 3 and key == "l" + normalized(name):
        digits = normalized(lines[2])
        if (digits.isdecimal() and normalized(lines[0]) == normalized(name)
                and normalized(lines[1]) == "1in" + digits[0]
                and normalized(rarity) == "1in" + digits and matches((name, rarity), name)
                and not any(normalized(label) == key for label, _, _ in AURAS)):
            clean = read_label(cv2.subtract(rgb, (44, 44, 44)))
            return normalized(clean[1]) == normalized(rarity) and matches(clean, name)
    if (rgb.shape[:2] == (49, 230)
            and all(not text.startswith("1in") or text.startswith("1in0")
                    for text in map(normalized, (rarity, *lines[1:])))
            and _compact_rarity(rgb, name, key, lines)):
        return True
    # Wide lettering can make OCR read a g as q. Retry only an unknown
    # title of the same length and keep the original rarity from this frame.
    if (not key or len(key) != len(normalized(name))
            or not matches((name, rarity), name)
            or any(normalized(label) == key for label, _, _ in AURAS)):
        return False
    top = rgb[:round(rgb.shape[0] * .59)]
    width = max(1, round(top.shape[1] * 56 * 2 / (3 * len(top))))
    compact = cv2.resize(top, (width, 56), interpolation=cv2.INTER_CUBIC)
    return matches((ocr.read_word(compact), rarity), name)


def selected(layout, name):
    preview = shifted(layout, "auraStorageAuraSelectedPreview")
    if not preview:
        return False
    rgb = game.grab(preview)
    if not rgb.size or min(rgb.shape[:2]) < 10:
        return False
    if not _preview_matches(rgb, name):
        return False
    panel = layout[fishing.AURA_INFO]
    info = "".join(word for word, _, _ in fishing.located_text(game.grab(panel), panel, scale=2))
    return game.fuzzy_has(info, "rolled at", cutoff=.9) or game.fuzzy_has(info, "time discovered", cutoff=.9)


class Keeper:
    def __init__(self, index, slot, client, job):
        if not supported(index):
            raise ValueError
        self.index, self.client, self.job = index, client, job
        self.name = AURAS[index - 1][0]
        self.cell = slot_key(slot)
        self.pending = None
        self.ready = self.cooldown = 0.
        self.disabled = False

    def due(self, log):
        current = log.auras.current
        if self.disabled or current in (None, UNKNOWN, self.index) or log.session.job != self.job:
            self.pending = None
            return False
        now = time.monotonic()
        if current != self.pending:
            self.pending, self.ready = current, now + 2
        return now >= max(self.ready, self.cooldown) and bool(biome.live_game(log, self.client))

    def restore(self, log, halt, report):
        target = biome.live_game(log, self.client)
        if not target or not self.due(log) or halt():
            return

        def changed():
            return halt() or biome.live_game(log, self.client) != target

        self.cooldown = time.monotonic() + 60
        layout = fishing.open_aura_storage(changed, report)
        if halt():
            return
        if not layout:
            raise RuntimeError(tr("Не удалось подтвердить открытие Aura Storage."))

        def invalid():
            return changed() or log.auras.current != self.pending

        def activate():
            cell = shifted(layout, self.cell)
            if not cell or not fishing.click_aura_control(layout[fishing.AURA_REGULAR], invalid):
                return False
            if not fishing.nap(.5, invalid) or fishing.aura_storage_layout() != layout:
                return False
            if not fishing.click_aura_control(cell, invalid, layout=layout) or not fishing.nap(.6, invalid):
                return False

            def button():
                if (invalid() or fishing.aura_storage_layout() != layout or not selected(layout, self.name)
                        or invalid()):
                    return None
                return fishing.aura_equip_target(layout[fishing.AURA_EQUIP])

            first = button()
            if not first or first[0] != "equip" or invalid():
                return False
            game.move_to(*first[1], settle=.25, device_motion=True)
            second = button()
            if (not second or second[0] != "equip" or max(abs(a - b) for a, b in zip(first[1], second[1])) > 3
                    or invalid()):
                return False
            # The next matching Equipped event acknowledges our own click.
            # Keep the watcher's current aura up to date without a clip or ping.
            log.auras.restoring = self.index
            try:
                if game.cutscene_blocked() or invalid() or not game.desktop.click_at(*first[1]):
                    return False
                return fishing._until(lambda: log.auras.current == self.index, 8, changed)
            finally:
                log.auras.restoring = None

        restored = activate()
        if halt():
            return
        if (changed() or fishing.aura_storage_layout() != layout
                or not fishing.close_aura_storage(changed, layout)):
            if halt():
                return
            raise RuntimeError(tr("Не удалось подтвердить закрытие Aura Storage."))
        if log.auras.current == self.index:
            if restored:
                report(tr("Вернул ауру {name}.", name=self.name))
        else:
            self.disabled = True
            report(tr("Возврат ауры выключен. Проверь ячейку и название ауры в Regular."))
