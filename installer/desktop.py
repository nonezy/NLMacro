"""The setup page in the main GTK window. No installer process or second application."""
from importlib.resources import files
import json
import logging
import threading

import gi

try:
    gi.require_version("WebKit", "6.0")
except ValueError:
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gdk, GLib, Gtk, WebKit2 as WebKit
else:
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk, WebKit

import desktop_config
from . import release
from .system import check

GTK4 = Gtk.get_major_version() == 4
LINKS = {
    "discord": "https://discord.gg/NHNFegSCQz",
    "github": "https://github.com/nonezy/NLMacro",
    "manual": "https://github.com/nonezy/NLMacro#доступ-к-устройствам",
}


def document(appearance, from_macro):
    assets = files("installer")
    image = release.source_image()
    config = json.dumps(dict(version=release.VERSION, size=image.stat().st_size if image else 0,
                             command=release.command(), links=LINKS, fromMacro=from_macro,
                             language=appearance["language"], theme=appearance["theme"]))
    return (assets.joinpath("index.html").read_text(encoding="utf-8")
            .replace("/* styles */", assets.joinpath("ui.css").read_text(encoding="utf-8"))
            .replace("/* application */", assets.joinpath("ui.js").read_text(encoding="utf-8"))
            .replace("/* release */", config.replace("<", r"\u003c")))


def restrict_navigation(view, decision, kind, page):
    if kind == WebKit.PolicyDecisionType.NAVIGATION_ACTION:
        uri = decision.get_navigation_action().get_request().get_uri()
        if uri == page:
            return False
    elif kind == WebKit.PolicyDecisionType.RESPONSE:
        return False
    decision.ignore()
    return True


def web_view(channel, handler, uri):
    manager = WebKit.UserContentManager()
    manager.connect("script-message-received::" + channel, handler)
    if GTK4:
        manager.register_script_message_handler(channel, None)
        view = WebKit.WebView(user_content_manager=manager,
                              network_session=WebKit.NetworkSession.new_ephemeral())
    else:
        manager.register_script_message_handler(channel)
        view = WebKit.WebView.new_with_user_content_manager(manager)
    view.connect("decide-policy", restrict_navigation, uri)
    view.connect("context-menu", lambda *_: True)
    return view


def evaluate(view, script):
    view.evaluate_javascript(script, -1, None, None, None, None)


def payload(message):
    value = message if GTK4 else message.get_js_value()
    return value.to_string() if value.is_string() else ""


class SetupPane:
    def __init__(self, open_macro, finish_close):
        self.open_macro = open_macro
        self.finish_close = finish_close
        self.view = web_view("setup", self.on_message, "about:blank")
        self.busy = False
        self.closing = False
        self.checking = False
        self.awaiting_report = False
        self.active = False
        self.installed = False
        self.cancel = threading.Event()

    def show(self, appearance, from_macro):
        self.active = True
        self.awaiting_report = False
        self.appearance = {k: appearance[k] for k in ("language", "theme")}
        self.view.load_html(document(self.appearance, from_macro), None)

    def send(self, event, data=None):
        if self.active and not self.closing:
            message = json.dumps({"event": event, "data": data})
            evaluate(self.view, f"window.onSetupEvent({message})")
        return GLib.SOURCE_REMOVE

    def on_message(self, manager, message):
        if self.closing or not self.active:
            return
        action = payload(message)
        if action == "check" and not self.busy:
            self.awaiting_report = True
            if not self.checking:
                self.checking = True
                threading.Thread(target=self.scan, daemon=True).start()
        elif action == "install" and not self.busy and not self.checking:
            self.cancel.clear()
            self.busy = True
            threading.Thread(target=self.install).start()
        elif action == "cancel" and self.busy:
            self.cancel.set()
        elif action == "open" and not self.busy:
            self.active = False
            self.open_macro(self.appearance)
        elif action in ("language:ru", "language:en", "theme:dark", "theme:light"):
            key, value = action.split(":")
            self.appearance[key] = value
            try:
                desktop_config.save_appearance(**self.appearance)
            except (OSError, ValueError):
                logging.warning("Could not save the selected language or theme")
        elif action.startswith("copy:"):
            key = action.removeprefix("copy:")
            value = release.command() if key == "install" else LINKS.get(key)
            if value:
                if GTK4:
                    self.view.get_clipboard().set(value)
                else:
                    Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(value, -1)
                self.send("copied", key)

    def scan(self):
        try:
            result = check()
        except Exception:
            logging.exception("System check failed")
            result = None
        GLib.idle_add(self.scanned, result)

    def scanned(self, report):
        self.checking = False
        # A quick return from the macro can load a new document while the old
        # scan is in flight. Its bridge becomes ready only on its own "check".
        if not self.awaiting_report:
            return GLib.SOURCE_REMOVE
        self.awaiting_report = False
        self.installed = bool(report and report.get("installation") == "installed")
        return self.send("report", report)

    def install(self):
        def progress(stage, percent):
            GLib.idle_add(self.send, "progress", dict(stage=stage, percent=percent))

        try:
            release.install(progress, self.cancel)
            result = "success"
        except release.Cancelled:
            result = "cancelled"
        except release.InstallError as exc:
            result = exc.code
        except Exception:
            logging.exception("Installation failed")
            result = "install"
        GLib.idle_add(self.finished, result)

    def finished(self, result):
        self.busy = False
        self.installed = result == "success"
        if self.closing:
            self.finish_close()
        else:
            self.send("finished", result)
        return GLib.SOURCE_REMOVE

    def close(self):
        self.closing = True
        self.cancel.set()
        return self.busy
