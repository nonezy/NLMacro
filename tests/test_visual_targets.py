"""Client-local predictions and live-only fields must not load a legacy target."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np

import collection_layout
import control_layout as layout
import dialogue_layout
import fishing
import game
import legacy_layout
from linux_desktop import Window
import merchant_layout
import points
import purchase_panel
from tests.test_shop_confirmation_layout import _frame as sale


def response(client, count=1, header="Captain Flarg", *, horizontal=None):
    w, h = client.width, client.height
    frame = np.zeros((h, w, 3), np.uint8)
    x, y, r, b = layout.dialogue("dialogueChoicesFrame", w, h)
    span, height = r-x, b-y
    top = round(.625*h)
    cv2.putText(frame, header, (x + round(.25*span), top + round(.057*span)),
                cv2.FONT_HERSHEY_SIMPLEX, span/825, (250, 250, 250), 2, cv2.LINE_AA)
    for slot in range(count):
        middle = x+round((slot+.5)*span/count)
        half = round(.15*span)
        left, right = middle-half, middle+half
        color = [(53, 166, 255), (40, 245, 40), (252, 25, 28)][slot]
        tile = frame[y:b, left:right]
        arm = height//4
        for corner in (tile, tile[::-1], tile[:, ::-1], tile[::-1, ::-1]):
            corner[:2, :horizontal or arm] = color
            corner[:arm, :2] = color
        cv2.putText(frame, "Talk", (middle-height//2, y + round(.69*height)),
                    cv2.FONT_HERSHEY_SIMPLEX, height/49, color, 2, cv2.LINE_AA)
    return frame


class OwnTargets(TestCase):
    def setUp(self):
        self.window = Window("sample", -2014, -26, 1920, 1080, "nightcap")
        self.current = self.enterContext(patch.object(game, "roblox_window", return_value=self.window))
        self.focus = self.enterContext(patch.object(game.desktop, "foreground", return_value=self.window))
        self.enterContext(patch.object(game, "take_foreground", return_value=self.window))
        self.enterContext(patch.object(game, "load_points", return_value={}))
        self.enterContext(patch.object(game.desktop, "click_at", side_effect=AssertionError))
        self.enterContext(patch.object(legacy_layout, "bounds", side_effect=AssertionError))
        self.enterContext(patch.object(game, "grab", side_effect=self.crop))
        self.rgb = np.zeros((1080, 1920, 3), np.uint8)

    def crop(self, region):
        x, y, r, b = region
        win = self.window
        self.assertTrue(win.contains(x, y) and win.contains(r-1, b-1))
        return self.rgb[y-win.y:b-win.y, x-win.x:r-win.x]

    def test_19_names_do_not_exist_in_the_compatibility_profiles(self):
        keys = ({collection_layout.EXIT, collection_layout.SCROLL, dialogue_layout.SINGLE,
                 layout.PLAY, layout.SELL_CONFIRM} | layout.BUY_CONTROLS | merchant_layout.NAMES)
        self.assertEqual(len(keys), 19)
        for size, data in legacy_layout._profiles().items():
            self.assertFalse(keys.intersection(data))
            for key in keys:
                self.assertEqual(layout.bounds(key, *size), layout.local_bounds(key, *size))
        with patch.object(game.desktop, "point_on_screen", return_value=True), \
                patch.object(game.desktop, "grab", side_effect=self.crop):
            for key in keys - {collection_layout.EXIT, collection_layout.SCROLL}:
                with self.subTest(key=key):
                    self.assertIsNone(points.rule_box(key))
                    self.assertIsNone(points.box(key))
                    self.assertIsNone(points.centre(key))
                    self.assertIsNone(points.grab(key))

    def test_six_capture_sizes_cover_the_74_current_controls_without_the_table(self):
        fixed = {f"auraStorageAuraCell[{row},{col}]" for row in (1, 2) for col in range(1, 9)}
        fixed.update("""
            auraStorageAuraCloseButton auraStorageAuraEquipButton auraStorageAuraInfoPanel
            auraStorageAuraRegularTab auraStorageAuraSelectedPreview collectionLeftExitButton
            collectionLeftScroll dailyRewardsClaimButton dailyRewardsCloseButton dialogueChoicesFrame
            dialogueSkipDialogue fishingMinigameBarOuter fishingMinigameCatchBarOuter
            fishingMinigameFishButton fishingMinigameIcon fishingMinigamePromptWindowRoot
            fishingMinigameResultCloseButton fishingMinigameResultCloseIcon fishingMinigameResultHeaderLabel
            fishingShopBuyProductName fishingShopBuyTab fishingShopCloseButton fishingShopCurrencyText
            fishingShopSellAllButton fishingShopSellItem[1,1] fishingShopSellTab inventoryInvClose
            inventoryInvItem[1,1] inventoryInvItem[1,2] inventoryInvItem[1,3] inventoryItemsTab inventorySearchContent
            inventoryUseAmount inventoryUseButton mainInterfaceAuraStorage mainInterfaceCollection
            mainInterfaceInventory
        """.split())
        live = ({layout.PLAY, dialogue_layout.SINGLE, layout.SELL_CONFIRM} | layout.BUY_CONTROLS
                | merchant_layout.NAMES | purchase_panel.NAMES)
        self.assertEqual((len(fixed), len(live), len(fixed | live)), (53, 22, 75))
        for width, height in ((1808, 1018), (1840, 1035), (1920, 1052), (1920, 1080),
                              (3424, 1424), (3440, 1440)):
            for name in fixed:
                with self.subTest(size=(width, height), name=name):
                    self.assertIsNotNone(layout.bounds(name, width, height))

    def test_list_and_exit_match_both_widths_and_tall_tiles(self):
        for size, cx, cy, first in (((1920, 1080), 384, 128, 158), ((3424, 1424), 685, 151, 193),
                                    ((3440, 1440), 688, 152, 195), ((1714, 1428), 343, 151, 194)):
            with self.subTest(size=size):
                l, t, r, b = layout.bounds(collection_layout.EXIT, *size)
                self.assertTrue(l < cx < r and t < cy < b)
                x, y, right, bottom = layout.bounds(collection_layout.SCROLL, *size)
                self.assertLess(b, y)
                self.assertTrue(x < l < r <= right)
                self.assertAlmostEqual(y, first, delta=3)
                self.assertLess(bottom, size[1])

    def test_list_is_not_present_on_blank_or_short_separator_pattern(self):
        self.assertIsNone(game.collection_open())
        x, y, r, b = layout.local_bounds(collection_layout.SCROLL, 1920, 1080)
        self.rgb[y:b,x:r] = 18
        self.rgb[b-84:b-20:32,x:r] = 209
        self.assertFalse(game.collection_open())
        self.rgb[y:b:42,x:r] = 212
        self.assertTrue(game.collection_open())

    def test_one_response_must_have_a_matching_speaker_in_the_same_frame(self):
        for count, title in ((0, "Captain Flarg"), (1, "Quest Board"), (1, ""),
                             (2, "Captain Flarg"), (3, "Captain Flarg")):
            with self.subTest(count=count, title=title):
                self.rgb = response(self.window, count, title)
                self.assertIsNone(points.box(dialogue_layout.SINGLE))
        self.rgb = response(self.window)
        x, y, r, b = layout.dialogue("dialogueChoicesFrame", 1920, 1080)
        self.assertEqual(points.centre(dialogue_layout.SINGLE),
                         (self.window.x+(x+r)//2, self.window.y+(y+b)//2))
        self.focus.return_value = None
        self.assertIsNone(points.box(dialogue_layout.SINGLE))

    def test_one_choice_rejects_stripes_and_neighbouring_ink(self):
        self.rgb = response(self.window)
        x, y, r, b = layout.dialogue("dialogueChoicesFrame", 1920, 1080)
        self.rgb[y:b, x+4:x+110] = (240, 32, 33)
        self.assertIsNone(points.box(dialogue_layout.SINGLE))
        for bad in (None, np.zeros(2), np.ones((24, 97, 3)), np.full((30, 600, 3), 255, np.uint8)):
            self.assertIsNone(dialogue_layout.locate(bad))

    def test_short_inner_corners_are_still_multiple_answers(self):
        for count in (1, 2, 3):
            with self.subTest(count=count):
                self.rgb = response(self.window, count, horizontal=6)
                self.assertEqual(points.box(dialogue_layout.SINGLE) is not None, count == 1)

    def test_no_sell_when_title_or_cancel_cannot_be_read(self):
        self.rgb = sale()
        for words in (["Buy Confirm"], ["Sell Confirm", ""], ["Sell Confirm", "Cancel", "Buy"]):
            with patch.object(fishing.ocr, "read_word", side_effect=words):
                self.assertIsNone(fishing.sell_confirmation()[0])
        with patch.object(fishing.ocr, "read_word", side_effect=["Sell Confirm", "Cancel", "Sell"]):
            sell, cancel = fishing.sell_confirmation()
        self.assertTrue(sell[0] < self.window.x+960 < cancel[0])
        self.assertEqual(sell[1], cancel[1])
        self.current.side_effect = [self.window, replace(self.window, x=42)]
        self.assertIsNone(points.sale_prompt())
