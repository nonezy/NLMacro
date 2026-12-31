"""Client-relative regions of the Fishing Shop observed on its Sell page.

The tabs, item preview, name and footer stretch with the panel. The item
cards stay square. The Sell tab is visible on the window even when a
different dialog obscures some of its contents. Callers must verify state
before acting on a region.
"""

from numbers import Integral


# Fractions of the client rectangle. Right and bottom are exclusive.
# The shared product-name field was measured on the Sell page only.
_REGIONS = {
    "fishingShopBuyTab": (.3925, .27365, .58085, .3000),
    "fishingShopSellTab": (.5840, .27365, .7726, .3000),
    "fishingShopCurrencyText": (.6480, .2320, .7310, .2625),
    "fishingShopBuyProductName": (.2328, .5770, .3823, .6220),
    "sellsFor": (.2320, .7020, .3040, .7248),
    "fishingShopSellAllButton": (.31135, .7256, .38345, .7639),
}


def price_between(product, sell_all):
    """Suggest a read-only price crop for clients outside the measured sizes.

    The label is left aligned with the product and immediately above the
    footer. An unreadable label must never count as a positive price.
    """
    if product is None or sell_all is None:
        return None
    left, _, right, name_bottom = product
    button_left, button_top, button_right, button_bottom = sell_all
    bottom = button_top - 1
    top = bottom - round(.59 * (button_bottom - button_top))
    end = left + round(.48 * (right - left))
    if (name_bottom >= top or end >= button_left or button_left >= button_right
            or bottom - top < 16 or end - left < 4 * (bottom - top)):
        return None
    return left, top, end, bottom


def bounds(key, width, height):
    """Return local (left, top, right, bottom) or None for unsupported geometry."""
    if not isinstance(width, Integral) or not isinstance(height, Integral):
        return None
    width, height = int(width), int(height)
    if width <= 0 or height <= 0:
        return None

    # At 3:2 the generic footer crop includes the top edge of Sell.
    if key == "sellsFor" and (width, height) == (2496, 1664):
        return 577, 1168, 759, 1206

    # Limit extrapolation to proportions near the laptop and ultrawide
    # captures. Other layouts (including tall, split-screen clients) may
    # reflow the grid and need a separate measurement.
    ratio = width / height
    laptop = 1.74 <= ratio <= 1.87 and 1536 <= width <= 2560
    wide = 2.32 <= ratio <= 2.45 and 1080 <= height <= 1440
    if not (laptop or wide):
        return None

    if key == "fishingShopSellItem[1,1]":
        side = round(.06535 * width)
        x = round(.3991 * width)
        # The vertical inset changes with card size as well as panel height.
        y = round(.31 * height + .0051 * width)
        return x, y, x + side, y + side

    if key == "fishingShopCloseButton":
        # The X moves inwards with the height of the title bar. The
        # laptop samples include 1018/1035/1052/1080, the PC 1424/1440.
        side = round(.039 * height)
        center = .775 * width - .027 * height if laptop else .7631 * width
        x = round(center - side / 2)
        y = round(.2472 * height - side / 2)
        return x, y, x + side, y + side

    region = _REGIONS.get(key)
    if region is None:
        return None
    x1, y1, x2, y2 = region
    return round(x1 * width), round(y1 * height), round(x2 * width), round(y2 * height)
