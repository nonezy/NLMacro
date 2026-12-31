"""An overlay may appear after we have already identified the window behind it."""
from unittest import TestCase
from unittest.mock import Mock, patch

import event_inventory
import fishing
import game
from linux_desktop import Window


def running():
    return False


class FlargOverlayTests(TestCase):
    def test_overlay_arrives_while_reading_sell_all_on_the_existing_tab(self):
        with (patch.object(game, 'daily_state', side_effect=[None, 'claim']),
              patch.object(fishing, 'sell_page', return_value=True),
              patch.object(fishing, 'click_with_hover') as click):
            self.assertFalse(fishing.enter_sell_tab(running, Mock()))
            click.assert_not_called()

    def test_tab_is_not_available_through_any_reward_state(self):
        for state in ('claim', 'claimed', 'disabled', 'inactive', 'unreadable', 'covered'):
            for sale_visible in (False, True):
                with (self.subTest(state=state, sale_visible=sale_visible),
                      patch.object(game, 'daily_state', return_value=state),
                      patch.object(fishing, 'sell_page', return_value=sale_visible),
                      patch.object(fishing, 'fishing_shop_open', return_value=True),
                      patch.object(fishing.points, 'centre', return_value=(150, 100)),
                      patch.object(fishing, 'click_with_hover') as click):
                    self.assertFalse(fishing.enter_sell_tab(running, Mock()))
                    click.assert_not_called()

    def test_tab_is_rechecked_after_switch(self):
        with (patch.object(game, 'daily_state', side_effect=[None, 'unreadable']),
              patch.object(fishing, 'sell_page', return_value=False),
              patch.object(fishing, 'fishing_shop_open', return_value=True),
              patch.object(fishing.points, 'centre', return_value=(150, 100)),
              patch.object(fishing, 'click_with_hover', return_value=True) as click,
              patch.object(fishing, '_until', return_value=True)):
            self.assertFalse(fishing.enter_sell_tab(running, Mock()))
            click.assert_called_once()

    def test_sale_does_not_inspect_or_select_through_unresolved_overlay(self):
        with (patch.object(game, 'handle_daily_rewards', return_value=False),
              patch.object(fishing, 'enter_sell_tab') as enter,
              patch.object(fishing, 'to_sell') as select):
            self.assertEqual(fishing.sell_groups(running, 1, Mock(), True), (0, False))
            enter.assert_not_called()
            select.assert_not_called()

    def test_cancel_before_any_read(self):
        with patch.object(game, 'daily_state') as state, patch.object(game, 'handle_daily_rewards') as resolve:
            self.assertFalse(fishing.enter_sell_tab(lambda: True, Mock()))
            self.assertEqual(fishing.sell_groups(lambda: True, 1, Mock(), True), (0, False))
            state.assert_not_called()
            resolve.assert_not_called()


class HoverInterlockTests(TestCase):
    def setUp(self):
        self.window = Window('game', 0, 0, 1920, 1080)
        self.focus = self.enterContext(patch.object(game, 'take_foreground', return_value=self.window))
        self.move = self.enterContext(patch.object(game, 'move_to'))
        self.click = self.enterContext(patch.object(game.desktop, 'click_at', return_value=True))
        self.button = self.enterContext(patch.object(game, 'button', return_value=True))
        self.top = self.enterContext(patch.object(game, 'daily_state', return_value=None))
        self.enterContext(patch.object(fishing, 'nap', return_value=True))

    def variants(self, check):
        yield fishing.click_with_hover((25, 30), running, device_motion=True, verify=check)
        yield fishing.click_with_hover((25, 30), running, verify=check)
        yield event_inventory.click((20, 20, 30, 40), running, check)

    def test_aura_storage_relocated_before_hover(self):
        old_box = (1400, 305, 1430, 335)
        old, fresh = {fishing.AURA_CLOSE: old_box}, {fishing.AURA_CLOSE: (1600, 305, 1630, 335)}
        with patch.object(fishing, 'aura_storage_layout', return_value=fresh):
            self.assertFalse(fishing.click_aura_control(old_box, running))
            self.assertFalse(fishing.click_aura_control(old_box, running, layout=old))
            self.click.assert_not_called()

    def test_sell_all_moves_during_hover(self):
        with (patch.object(game, "handle_daily_rewards", return_value=True),
              patch.object(fishing, "sell_confirmation", return_value=None),
              patch.object(fishing, "sell_page", return_value=True),
              patch.object(fishing.points, "centre", side_effect=[(150, 100), (155, 100)]),
              patch.object(fishing, "confirm_up") as confirm):
            self.assertFalse(fishing.sell_all(running, Mock()))
            self.click.assert_not_called()
            confirm.assert_not_called()

    def test_overlay_arrives_during_price_or_selection_check(self):
        def confirm():
            self.top.return_value = 'claim'
            return True

        for result in self.variants(confirm):
            self.assertFalse(result)
            self.top.return_value = None
        self.click.assert_not_called()
        self.button.assert_not_called()

    def test_window_moves_during_hover(self):
        def move(*a, **kw):
            self.focus.return_value = Window('game', 300, 240, 1920, 1080)
        self.move.side_effect = move
        for result in self.variants(lambda: True):
            self.assertFalse(result)
            self.focus.return_value = self.window
        self.click.assert_not_called()
        self.button.assert_not_called()

    def test_overlay_check_cannot_authorize_another_window(self):
        def obscure():
            self.focus.return_value = Window('other', 0, 0, 1920, 1080)
            return None
        self.top.side_effect = obscure
        for result in self.variants(lambda: True):
            self.assertFalse(result)
            self.focus.return_value = self.window
        self.click.assert_not_called()
        self.button.assert_not_called()

    def test_unobstructed_operations_are_preserved(self):
        self.assertEqual(list(self.variants(lambda: True)), [True] * 3)
        self.assertEqual(self.click.call_count, 2)
        self.assertEqual(self.button.call_count, 2)
