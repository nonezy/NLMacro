"""Client-relative bounds measured from local Inventory, Aura Storage and HUD captures.

The menu reference is a 3424 × 1424 game client. On 1920 × 1052 the scale
follows half the width. On ultrawide clients it follows the height instead.
The sidebar is independent of both menus. This module does not detect whether
a window is open or whether an action is available.
"""

# Pixel edges from the reference images. The preview excludes the up/down arrows
# and the two horizontal separators so both text lines can be read separately.
_CLOSE = (2365, 331, 2407, 373)
_PANELS = {
    "auraStorageAuraRegularTab": (1433, 390, 1922, 427),
    "auraStorageAuraSelectedPreview": (1008, 418, 1416, 505),
    "auraStorageAuraInfoPanel": (1004, 566, 1420, 780),
    "auraStorageAuraEquipButton": (1025, 833, 1400, 873),
    "auraStorageAuraCloseButton": _CLOSE,
    "inventoryInvClose": _CLOSE,
    "inventoryItemsTab": (1930, 390, 2420, 427),
    "inventorySearchContent": (1433, 436, 2420, 473),
    "inventoryUseAmount": (1046, 745, 1207, 792),
    "inventoryUseButton": (1218, 745, 1379, 792),
    "inventoryInvItem[1,1]": (1480, 551, 1613, 684),
    "inventoryInvItem[1,2]": (1632, 551, 1765, 684),
    "inventoryInvItem[1,3]": (1784, 551, 1917, 684),
}

# The eight centres of an aura row span 844 px. The next row begins 123 px lower.
for _row in range(2):
    for _column in range(8):
        _x, _y = 1454 + _column * (844 / 7), 509 + _row * 123
        _PANELS[f"auraStorageAuraCell[{_row+1},{_column+1}]"] = (_x, _y, _x+96, _y+96)

_ICONS = {
    "mainInterfaceAuraStorage": 0,
    "mainInterfaceCollection": 1,
    "mainInterfaceInventory": 2,
}


def bounds(key: str, width: int, height: int) -> tuple[int, int, int, int] | None:
    """Return left, top, exclusive right and bottom, or None outside the measured layout."""
    # In the recorded 3:2 sidebar, Quests precedes Inventory. The
    # inventory icon still requires two matching visual observations.
    if key == "mainInterfaceInventory" and (width, height) == (2496, 1664):
        return 9, 835, 73, 899
    if (not isinstance(key, str) or type(width) is not int or type(height) is not int
            or width < 1280 or not 720 <= height <= 1440):
        return None
    ratio = width / height
    if not 1.19 <= ratio <= 2.42:
        return None
    if key in _ICONS:
        # Six squares form a vertical column centred on the client. The icon
        # edge follows width, while spacing also changes with client height.
        side = width / 40 + 1
        pitch = side + height / 240 + .5
        cy = height / 2 + (_ICONS[key] - 2.5) * pitch
        return 9, round(cy-side/2), round(9+side), round(cy+side/2)

    # In the narrow 1714 × 1428 captures only the sidebar is documented.
    if ratio < 1.76 or key not in _PANELS:
        return None
    l, t, r, b = _PANELS[key]
    scale = min(width / 2, height) / 1424
    return (round(width/2 + (l-1712) * scale), round(height/2 + (t-712) * scale),
            round(width/2 + (r-1712) * scale), round(height/2 + (b-712) * scale))
