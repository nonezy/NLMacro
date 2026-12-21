from unittest import TestCase
from unittest.mock import patch

import app
import desktop_config
import game
from linux_desktop import Desktop
from nested_desktop import NestedDesktop
from xwayland_desktop import XWaylandDesktop


class KeyboardLayoutTests(TestCase):
    def test_inventory_text(self):
        for backend in (Desktop, XWaylandDesktop, NestedDesktop):
            for layout in desktop_config.KEYBOARD_LAYOUTS:
                desktop = backend()
                desktop.keyboard_layout = layout
                with self.subTest(backend=backend, layout=layout), patch.object(game, "desktop", desktop), \
                        patch.object(game, "tap") as tap:
                    game.type_term("Biome Randomizer YZ", clear=False)
                    keys = "".join(call.args[0] for call in tap.call_args_list)
                    expected = ("biome randomiyer zy" if layout == "QWERTZ" and backend != NestedDesktop
                                else "biome randomizer yz")
                    self.assertEqual(keys, expected)

    def test_saved_layout_and_cli_override(self):
        for extra, expected in (([], "QWERTZ"), (["--keyboard-layout", "qwerty"], "QWERTY")):
            with (patch.object(app.sys, "argv", ["mmacro", "run", *extra]),
                  patch.object(desktop_config, "load", return_value=dict(desktop_config.DEFAULTS, keyboard_layout="QWERTZ")),
                  patch.object(game.desktop, "keyboard_layout", "QWERTY"),
                  patch.object(game.desktop, "commands", ()), patch.object(game.desktop, "close"),
                  patch.object(app.signal, "signal"), patch.object(app, "run_instance", return_value=0),
                  patch.object(game, "ABORT", False), patch.object(app, "say")):
                self.assertEqual(app.main(), 0)
                self.assertEqual(game.desktop.keyboard_layout, expected)
