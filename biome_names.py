"""Known Sol’s RNG biome labels shared by the runner and the desktop report."""
import re

from desktop_config import BIOME_HOLDS

PROTECTED = {
    "GLITCHED", "DREAMSPACE", "CYBERSPACE", "THE RADIANT FOREST", "SINGULARITY",
    "BLOOD RAIN", "GRAVEYARD", "PUMPKIN MOON", "THE RED FULL MOON", "LOST FOREST",
    "THE HYPERSPACE REALM", "THE NULL'S EXISTENCE", "赤い満月",
    "うっせぇわ", "唱", "踊", "ビバリウム", "モンストロ",
}

# The titles Parham's Linux macro recognizes, plus the event biomes MMacro knows.
KNOWN_BIOMES = PROTECTED | set(BIOME_HOLDS)
_NAMES = {name.replace(" ", ""): name for name in KNOWN_BIOMES}


def base_biome(name):
    name = re.sub(r"^\W*EVENT\W*", "", name.upper()).strip(" []")
    return _NAMES.get(re.sub(r"[\s_-]", "", name), name)
