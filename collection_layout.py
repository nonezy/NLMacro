"""Client-relative regions of the Aura Collections list and its header."""


SCROLL = "collectionLeftScroll"
EXIT = "collectionLeftExitButton"


def bounds(name, width, height):
    if (name not in (SCROLL, EXIT) or type(width) is not int or type(height) is not int
            or width < 640 or height < 360):
        return None

    # In the laptop and ultrawide captures the panel occupies 2–22% of the
    # width. The top inset contains the same 54 px of Roblox chrome in both.
    # Exit is anchored to the last tenth of the header, not to the mouse.
    top = 54 + round(height / 20)
    header = round(height * .036)
    if name == EXIT:
        cx = round(.20 * width)
        half = min(round(.016 * width), round(.031 * height))
        return cx - half, top + 2, cx + half, top + header - 2
    return (round(.024 * width), top + header + round(.012 * height),
            round(.216 * width), round(.95 * height))
