"""Recognize equipped auras from Sol's RNG presence events, without reading chat."""
import re
import time

from aura_data import AURAS
from biome_names import base_biome
from presence import creator_record


_EQUIPPED = re.compile(r'Equipped\s+(?:"([^"\r\n]{1,120})"|(\S{1,120}))')
_IDS = {name.casefold(): index for index, (name, _, _) in enumerate(AURAS, 1)}
REPEAT_INTERVAL = 300


def equipped_id(state):
    """None is not a reading. Zero clears an empty or unknown aura without echoing raw text."""
    if not isinstance(state, str) or not (match := _EQUIPPED.fullmatch(state)):
        return None
    return _IDS.get((match[1] or match[2]).casefold(), 0)


def details(index, biome):
    if type(index) is not int or not 1 <= index <= len(AURAS):
        return None, 0
    name, base, overrides = AURAS[index - 1]
    key = re.sub("[^a-z]", "", base_biome(biome or "").casefold())
    if key == "glitched" and overrides and key not in overrides:
        return name, min(overrides.values())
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
        if restored or not fresh or previous is None or not index:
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
