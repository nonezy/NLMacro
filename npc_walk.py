"""Guards for repeating a walk from spawn before interacting with an NPC."""
import fishing
import game
import ocr
import points


def can_retry(window, halt):
    """Only respawn from a clear game HUD, with the original client still in front."""
    if window is None or halt() or game.take_foreground() != window:
        return False
    if (game.collection_open() is not False or game.storage_title() or halt()
            or points.merchant_panel() or fishing.skip_visible() or halt()):
        return False
    hud = game.grab(game.client_box((.447, .86, .55, .957)))
    return "Roll" in ocr.read_lines(hud) and game.unobstructed(window, halt)
