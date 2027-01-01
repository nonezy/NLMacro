"""Recognize equipped auras from Sol's RNG presence events, without reading chat."""
import re
import time

from aura_data import AURAS
from biome_names import base_biome
from presence import creator_record


_EQUIPPED = re.compile(r'Equipped\s+(?:"([^"\r\n]{1,120})"|(\S{1,120}))')
_IDS = {name.casefold(): index for index, (name, _, _) in enumerate(AURAS, 1)}
# CreatorOutput uses internal identifiers for some decorated Collection names.
# Only accept observed spellings. General punctuation stripping also accepts
# unlisted variants and can merge unrelated names.
_PRESENCE_LABELS = {
    "Aquatic_Flame": "Aquatic : Flame",
    "Aegis": "﴾AEGIS﴿",
    "Lost Soul_Styx": "Lost Soul : Styx",
    "Starscourge_Radiant": "STARSCOURGE : RADIANT",
    "Spectraflow": "◇ Spectraflow ◇",
    "Virtual_FULL CONTROL": "VIRTUAL // FULL CONTROL",
    "imaginary": "√_imaginary",
    "Jade_Purity": "Jade // Purity",
    "Arcane_Legacy": "A r c a n e : Legacy",
    "Ruby_Brimstone": "RUBYBRIMSTONE",
    "Aviator": "★ AVIATOR ★",
    "Flora_Florest": "Flora : Florest",
    "Twilight_Iridescent Memory": "Twilight : Iridescent Memory",
    "Virtual_Ultimate": "VIRTUAL//ULTIMATE",
    "Luminosity": "[ LUMINOSITY ]",
    "Hasuen": "蓮苑❀ㅤHasuenㅤ✻",
}
for _raw, _display in _PRESENCE_LABELS.items():
    _IDS.setdefault(_raw.casefold(), _IDS[_display.casefold()])
REPEAT_INTERVAL = 300
UNKNOWN = -1


def equipped_id(state):
    """None means no reading, zero is empty, UNKNOWN is an unlisted equipped aura."""
    if not isinstance(state, str) or not (match := _EQUIPPED.fullmatch(state)):
        return None
    key = (match[1] or match[2]).casefold()
    return 0 if key == "_none_" else _IDS.get(key, UNKNOWN)


def details(index, biome):
    if type(index) is not int or not 1 <= index <= len(AURAS):
        return None, 0
    name, base, overrides = AURAS[index - 1]
    key = re.sub("[^a-z]", "", base_biome(biome or "").casefold())
    if key == "glitched" and overrides and key not in overrides:
        return name, min((n for region, n in overrides.items() if region != "aurora"), default=base)
    return name, overrides.get(key, overrides.get(key.removeprefix("the"), base))


class AuraWatch:
    def __init__(self, threshold, announce, *, on_change=None):
        self.threshold = threshold
        self.announce = announce
        self.on_change = on_change
        self.last = {}
        self.reset()

    def reset(self):
        self.current = None
        self.restoring = None

    def presence(self, line, state, biome, *, fresh):
        if creator_record(line):
            self.read(state, biome, fresh=fresh)

    def read(self, state, biome, *, fresh):
        index = equipped_id(state)
        if index is None or index == self.current:
            return
        # Snapshot before publishing current to the waiting Keep Aura worker.
        restored = index == self.restoring
        previous, self.current = self.current, index
        if restored or not fresh or previous is None or index <= 0:
            return
        if self.on_change:
            self.on_change(index, biome)
        name, odds = details(index, biome)
        if not odds or odds < self.threshold:
            return
        now = time.monotonic()
        if index in self.last and now - self.last[index] < REPEAT_INTERVAL:
            return
        self.last[index] = now
        self.announce(name, odds)
