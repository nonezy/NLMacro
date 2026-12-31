"""Optional Memory Match reward identification from color and shape summaries."""

# Mean, high percentile and center RGB, foreground area and dimensions.
# Measured from the MMacro reward references. No artwork is stored here.
REWARDS = {
    "Coins": (159, 159, 159, 249, 249, 249, 148, 148, 148, 119, 136, 127),
    "Fortune Potion I": (171, 186, 161, 220, 244, 218, 220, 244, 218, 108, 120, 124),
    "Fortune Potion II": (114, 152, 102, 133, 190, 126, 127, 190, 123, 99, 112, 124),
    "Fortune Potion III": (86, 128, 50, 121, 155, 71, 83, 154, 45, 98, 112, 124),
    "Godly Potion (Hades)": (127, 23, 25, 234, 37, 40, 134, 26, 30, 48, 92, 80),
    "Godly Potion (Poseidon)": (17, 124, 137, 31, 223, 236, 27, 40, 48, 60, 124, 96),
    "Godly Potion (Zeus)": (149, 146, 26, 254, 251, 52, 227, 222, 15, 46, 88, 88),
    "Haste Potion I": (168, 175, 177, 215, 230, 236, 215, 230, 236, 110, 119, 128),
    "Haste Potion II": (156, 175, 185, 196, 227, 244, 196, 227, 244, 108, 120, 124),
    "Haste Potion III": (139, 162, 178, 175, 211, 238, 175, 211, 238, 106, 120, 124),
    "Heavenly Potion": (190, 170, 177, 246, 227, 239, 246, 227, 239, 108, 116, 124),
    "Lucky Potion": (154, 190, 124, 192, 255, 162, 191, 255, 159, 107, 116, 128),
    "Potion of Bound": (24, 113, 133, 37, 206, 236, 22, 137, 174, 68, 84, 108),
    "Rune of Corruption": (71, 63, 132, 100, 89, 179, 76, 65, 156, 51, 56, 120),
    "Rune of Dust": (164, 156, 113, 218, 208, 155, 208, 197, 138, 52, 60, 120),
    "Rune of Everything": (64, 67, 73, 96, 98, 102, 50, 53, 58, 27, 40, 92),
    "Rune of Frost": (148, 158, 163, 201, 218, 222, 174, 198, 205, 52, 56, 120),
    "Rune of Galaxy": (93, 66, 132, 132, 95, 179, 108, 78, 158, 52, 56, 120),
    "Rune of Heaven": (125, 99, 68, 168, 135, 92, 142, 107, 64, 50, 56, 120),
    "Rune of Hell": (84, 47, 55, 152, 68, 82, 85, 42, 49, 32, 44, 100),
    "Rune of Nothing": (79, 82, 91, 117, 121, 131, 67, 71, 80, 46, 56, 120),
    "Rune of Rainstorm": (40, 63, 81, 60, 106, 120, 38, 64, 79, 40, 48, 112),
    "Rune of Wind": (55, 150, 133, 102, 213, 198, 79, 196, 179, 51, 56, 120),
    "Speed Potion": (147, 167, 187, 180, 218, 255, 179, 218, 255, 110, 116, 132),
    "Void Coin": (50, 46, 82, 71, 63, 120, 39, 39, 60, 71, 100, 93),
}
NAMES = tuple(REWARDS)
RETIRED_REWARDS = {"Blood Pack", "Hallow Point"}
PATTERNS = tuple(REWARDS.values())
WEIGHTS = (1.,) * 3 + (1.25,) * 3 + (.25,) * 3 + (.8, .7, .7)


def parse(value):
    """Validate exclusions before the first visit. Only canonical item titles are accepted."""
    if isinstance(value, str):
        value = [name.strip() for name in value.split(",") if name.strip()]
    if not isinstance(value, (tuple, list, set, frozenset)) or any(
            not isinstance(name, str) or name not in REWARDS for name in value):
        raise ValueError("Memory Match · проверь названия наград / check reward names")
    return frozenset(value)


def features(look):
    """Use a 64×64 stable face. Ignore the border and the quantity at the bottom."""
    import numpy as np

    image = look[6:50].astype(np.float32)
    background = np.median(image[:, [2, 3, 4, -3, -4, -5]], axis=1)
    ink = np.abs(image - background[:, None]).max(axis=2) > 20
    ink[:, :5] = ink[:, 59:] = False
    y, x = np.nonzero(ink)
    if len(x) < 25:
        return None
    colors = image[y, x]
    width, height = (np.percentile(axis, 95) - np.percentile(axis, 5) for axis in (x, y))
    center = np.median(image[22:32, 25:39].reshape(-1, 3), axis=0)
    return np.r_[colors.mean(0), np.percentile(colors, 90, axis=0), center, len(x) / 10, width * 4, height * 4]


def identify(look, *, white=255):
    import numpy as np

    summary = features(look)
    if summary is None:
        return None
    # On a dimmed board white is 242, which makes a blue Speed Potion
    # resemble Haste III. Normalize only the RGB measurements for naming.
    # Shape, pair comparisons and the original pixels stay unchanged.
    if 235 <= white < 255:
        summary = summary.copy()
        summary[:9] = np.minimum(summary[:9] * (255. / white), 255.)
    distance = np.sqrt(np.mean(((np.asarray(PATTERNS, dtype=np.float32) - summary) * WEIGHTS) ** 2, axis=1))
    first, second = np.argsort(distance)[:2]
    # Ambiguous and previously unseen rewards still qualify for normal play.
    if distance[first] <= 12 and distance[second] - distance[first] > 3:
        return NAMES[first]
    return None
