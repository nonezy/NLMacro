import subprocess
import unittest
from unittest.mock import patch

import linux_desktop
import localization


class DesktopCommandTests(unittest.TestCase):
    def test_command_error_keeps_original_reason_in_both_languages(self):
        reason = 'HYPRLAND_INSTANCE_SIGNATURE not set!'
        error = subprocess.CalledProcessError(1, ['hyprctl'], stderr=reason.encode())
        for language in ('ru', 'en'):
            with self.subTest(language=language), \
                    patch.object(localization, 'language', return_value=language), \
                    patch.object(linux_desktop.subprocess, 'run', side_effect=error):
                with self.assertRaises(RuntimeError) as caught:
                    linux_desktop.command('hyprctl', '-j', 'activewindow')
                self.assertIn(reason, str(caught.exception))
                self.assertIn('hyprctl', str(caught.exception))
                self.assertIs(caught.exception.__cause__, error)
