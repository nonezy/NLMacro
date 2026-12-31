"""Client-pixel fishing regions measured on local, offline frames.

The resting prompt, expanded reel and result are different panels. In particular
the idle diamond is a *pre-bite* sample. Keep the prompt's optional vertical
translation in the caller and never translate the result with it.

Rows are (left, top, right, bottom), right and bottom exclusive. The result
label includes the clear margins around the text for reading the frame. The X
has a padded recognition crop and a conservative centre target, not a claim
about the invisible extent of the button's hit area.
"""
from __future__ import annotations

Box = tuple[int, int, int, int]

# Medians of stable border, colour and diamond measurements. In the first
# frames of a bite the bars may still be moving towards their final rows.
_REGIONS: dict[tuple[int, int], dict[str, Box]] = {
    # Nightcap 3:2. The idle diamond's bright tip can pulse up to row
    # 1295. Sample the dark centre above it, including during a cast.
    (2496, 1664): {
        "PromptWindowRoot": (997, 1159, 1499, 1327),
        "FishButton": (1022, 1279, 1218, 1312),
        "Icon": (1450, 1280, 1474, 1304),
        "BarOuter": (1012, 1211, 1484, 1236),
        "CatchBarOuter": (1038, 1261, 1458, 1277),
        "ResultHeaderLabel": (1046, 575, 1450, 635),
        "ResultCloseIcon": (1427, 576, 1447, 596),
        "ResultCloseButton": (1429, 578, 1445, 594),
    },
    (3440, 1440): {
        "PromptWindowRoot": (1408, 939, 2032, 1149),
        "FishButton": (1439, 1089, 1683, 1129),
        "Icon": (1971, 1097, 2001, 1127),
        "BarOuter": (1431, 1007, 2009, 1037),
        "CatchBarOuter": (1463, 1069, 1977, 1087),
        "ResultHeaderLabel": (1533, 483, 1907, 537),
        "ResultCloseIcon": (1883, 480, 1907, 504),
        "ResultCloseButton": (1886, 483, 1904, 501),
    },
    (3424, 1424): {
        "PromptWindowRoot": (1401, 927, 2023, 1136),
        "FishButton": (1432, 1077, 1676, 1117),
        "Icon": (1962, 1085, 1992, 1115),
        "BarOuter": (1424, 994, 2000, 1024),
        "CatchBarOuter": (1456, 1056, 1968, 1074),
        "ResultHeaderLabel": (1526, 476, 1898, 530),
        "ResultCloseIcon": (1874, 474, 1898, 498),
        "ResultCloseButton": (1877, 477, 1895, 495),
    },
    # Laptop atlas crops, projected back into their recorded client rectangles.
    (1920, 1052): {
        "PromptWindowRoot": (740, 691, 1180, 839),
        "FishButton": (762, 797, 934, 826),
        "Icon": (1137, 802, 1159, 824),
        "BarOuter": (757, 740, 1163, 761),
        "CatchBarOuter": (780, 783, 1140, 796),
        "ResultHeaderLabel": (800, 322, 1120, 368),
        "ResultCloseIcon": (1101, 310, 1121, 330),
        "ResultCloseButton": (1103, 312, 1119, 328),
    },
    # At full height the button and lower corner in both control crops
    # move down 22 px, with unchanged horizontal alignment. The result here
    # is constrained by the 1080p animated-result test, not a native capture.
    (1920, 1080): {
        "PromptWindowRoot": (740, 713, 1180, 861),
        "FishButton": (762, 819, 934, 848),
        "Icon": (1137, 824, 1159, 846),
        "BarOuter": (757, 762, 1163, 783),
        "CatchBarOuter": (780, 805, 1140, 818),
        "ResultHeaderLabel": (798, 331, 1122, 377),
        "ResultCloseIcon": (1103, 332, 1123, 352),
        "ResultCloseButton": (1105, 334, 1121, 350),
    },
    # Native laptop crops. The X moves during the result animation, while
    # the title and both vertical borders have already settled.
    (1840, 1035): {
        "PromptWindowRoot": (705, 681, 1135, 826),
        "FishButton": (726, 784, 895, 812),
        "Icon": (1093, 790, 1114, 811),
        "BarOuter": (722, 727, 1118, 749),
        "CatchBarOuter": (744, 770, 1096, 784),
        "ResultHeaderLabel": (761, 315, 1079, 361),
        "ResultCloseIcon": (1063, 309, 1077, 323),
        "ResultCloseButton": (1064, 310, 1076, 322),
    },
    # During entrance the rare-catch X can be 13 px above the stationary X
    # in the dim failure fixture. Keep just the stationary stroke envelope:
    # the trailing tips alone would pass a larger crop's brightness test.
    (1808, 1018): {
        "PromptWindowRoot": (691, 669, 1117, 812),
        "FishButton": (712, 771, 879, 799),
        # Sample just above the bright lower tip of the resting diamond.
        "Icon": (1075, 776, 1096, 797),
        "BarOuter": (708, 714, 1100, 736),
        "CatchBarOuter": (729, 756, 1079, 771),
        "ResultHeaderLabel": (745, 308, 1063, 354),
        "ResultCloseIcon": (1046, 308, 1060, 322),
        "ResultCloseButton": (1047, 309, 1059, 321),
    },
}


def bounds(key: str, width: int, height: int) -> Box | None:
    """Return an unshifted client rectangle only for a supported observation."""
    prefix = "fishingMinigame"
    if not isinstance(key, str) or not key.startswith(prefix):
        return None
    return _REGIONS.get((width, height), {}).get(key[len(prefix):])
