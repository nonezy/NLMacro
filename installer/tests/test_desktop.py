"""GTK dependency selection must also work on machines with both GDK versions."""
import runpy
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class DesktopImportTests(unittest.TestCase):
    def test_webkit_41_pins_gdk_before_the_first_import(self):
        requested = {}

        def require_version(name, version):
            if name == "WebKit":
                raise ValueError("WebKit 6.0 unavailable")
            requested[name] = version

        class Repository:
            Gtk = SimpleNamespace(get_major_version=lambda: 3)
            GLib = WebKit2 = object()

            @property
            def Gdk(self):
                # PyGObject otherwise picks the newest installed namespace.
                if requested.get("Gdk", "4.0") != "3.0":
                    raise ImportError("Gdk 4 loaded before Gtk 3")
                return object()

        modules = {"gi": SimpleNamespace(require_version=require_version),
                   "gi.repository": Repository()}
        with patch.dict(sys.modules, modules):
            self.assertFalse(runpy.run_module("installer.desktop")["GTK4"])
        self.assertEqual(requested["Gtk"], "3.0")
        self.assertEqual(requested["WebKit2"], "4.1")
