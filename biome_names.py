"""Known Sol’s RNG biome labels shared by the runner and the desktop report."""
import re

from desktop_config import BIOME_HOLDS

# Visible in the scheduler and used for exact in-game item checks.
DRIVES = {
    "STARFALL": "Radiant Star Drive", "HELL": "Infernal Flame Drive",
    "NULL": "Unknown Void Drive", "CORRUPTION": "Corrupt Ruin Drive",
    "SAND STORM": "Golden Dune Drive", "SNOWY": "Chilling Frost Drive",
    "RAINY": "Abyss Curse Drive", "WINDY": "Raging Gale Drive",
    "HEAVEN": "Angelic Hymn Drive",
}

# Grail data adapted from Manas’ MMacro Linux 913d006f, GPL-3.0.
# Resonance title, single acceptable item, luck %, speed %.
OFFERINGS = {
    "WINDY": ("Wind", "Wind Essence", 2, 1),
    "SNOWY": ("Frost", "Icicle", 2, 1),
    "RAINY": ("Sea", "Rainy Bottle", 2, 1),
    "SAND STORM": ("Sand", "Hour Glass", 3, 1.5),
    "HELL": ("Flame", "Eternal Flame", 5, 2.5),
    "STARFALL": ("Star", "Piece of Star", 5, 2.5),
    "CORRUPTION": ("Corruption", "Curruptaine", 10, 5),
    "NULL": ("Darkness", "NULL", 10, 5),
    "HEAVEN": (None, "Feather Vial", 5, 2.5),
}

DEVELOPER_BIOMES = {"THE HYPERSPACE REALM", "THE NULL'S EXISTENCE", "THE CITADEL OF ORDERS",
                    "THE RED FULL MOON", "赤い満月"}
RETIRED_BIOMES = {"BLOOD RAIN", "GRAVEYARD", "PUMPKIN MOON"}
PROTECTED = DEVELOPER_BIOMES | {
    "GLITCHED", "DREAMSPACE", "CYBERSPACE", "THE RADIANT FOREST", "SINGULARITY",
    "AURORA", "LOST FOREST",
    "うっせぇわ", "唱", "踊", "ビバリウム", "モンストロ",
}

# Retired names are still understood when reading old settings and history.
KNOWN_BIOMES = PROTECTED | set(BIOME_HOLDS)
HISTORICAL_BIOMES = KNOWN_BIOMES | RETIRED_BIOMES
_NAMES = {name.replace(" ", ""): name for name in HISTORICAL_BIOMES}


def base_biome(name):
    # A future biome such as EVENTNORMAL is not an alias for NORMAL.
    name = re.sub(r"^(?:\[EVENT\]|EVENT(?=[\s:–—-]))[\s:–—-]*", "", name.upper().strip()).strip(" []")
    return _NAMES.get(re.sub(r"[\s_-]", "", name.replace("’", "'")), name)
