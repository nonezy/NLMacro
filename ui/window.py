"""One GTK window for the offline installer and the NLMacro desktop session."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

# Keep optional Discord credentials out of both WebKit renderers and system checks.
bot_env = {key: os.environ.pop(key) for key in ("NLMACRO_DISCORD_BOT_TOKEN", "NLMACRO_DISCORD_OWNER_ID", "NLMACRO_PAIRED_SESSION")
           if key in os.environ}
folder = Path(__file__).resolve().parent
bundle = os.getenv("NLMACRO_BUNDLE_DIR")
launcher = Path(bundle) / "AppRun" if bundle else folder.parent / "mmacro"
sys.path.insert(0, str(Path(bundle) / "usr/lib/nlmacro.pyz" if bundle else folder.parent))

import desktop_config
from installer import release
from installer.desktop import GLib, Gtk, GTK4, SetupPane, evaluate, payload, web_view
from gi.repository import Gio
from season import APP_ID, VERSION

# The AppImage runs this script with -I and stores the GTK helpers outside its zip.
sys.path.insert(0, str(folder))
from tray import Desktop


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=f"NLMacro {VERSION}", default_width=1024, default_height=780)
        self.set_size_request(420, 400)
        self.pages = Gtk.Stack()
        if GTK4:
            self.set_child(self.pages)
        else:
            self.add(self.pages)
            self.pages.show()
        self.setup_pane = None
        self.proc = None
        self.macro = None
        self.busy = False
        self.closing = False
        self.use_installed = False
        self.native = Desktop(app.get_dbus_connection(), hide=self.hide_to_tray, show=self.restore,
                              stop=lambda: self.send_request({"action": "stop"}),
                              feedback=lambda text: self.deliver(json.dumps({"notice": text})))
        self.connect("close-request" if GTK4 else "delete-event", self.on_close)

    def hide_to_tray(self):
        if (self.closing or self.macro is None or self.pages.get_visible_child() != self.macro
                or not self.proc or self.proc.poll() is not None):
            return False
        self.set_visible(False)
        return True

    def restore(self, explicit):
        if self.closing:
            return
        if explicit:
            self.present()
        else:
            # A vanished panel should not activate the window over the game.
            if not GTK4:
                self.set_focus_on_map(False)
            self.set_visible(True)
            if not GTK4:
                self.set_focus_on_map(True)

    def start(self, mode):
        if mode == "--setup":
            self.show_setup()
        elif mode == "gui" or not release.source_image():
            self.show_macro()
        else:
            # Comparing two large AppImages must not block GTK's event loop.
            def inspect():
                GLib.idle_add(self.first_page, release.installation_state())

            self.add_page(Gtk.Label(label=f"NLMacro {VERSION}"), "loading")
            threading.Thread(target=inspect, daemon=True).start()

    def first_page(self, state):
        if not self.closing and self.setup_pane is None and self.macro is None:
            self.use_installed = state == "installed"
            if self.use_installed:
                self.show_macro()
            else:
                self.show_setup()
        return GLib.SOURCE_REMOVE

    def add_page(self, widget, name):
        self.pages.add_named(widget, name)
        if not GTK4:
            widget.show()

    def show_setup(self, appearance=None):
        if self.closing or self.busy or (self.setup_pane and self.setup_pane.active):
            return
        if not self.setup_pane:
            self.setup_pane = SetupPane(self.show_macro, self.finish_close)
            self.add_page(self.setup_pane.view, "setup")
            self.setup_pane.view.connect("web-process-terminated", self.on_close)
        self.set_title(f"NL Setup · NLMacro {VERSION}")
        self.setup_pane.show(appearance or desktop_config.load(), self.macro is not None)
        self.pages.set_visible_child(self.setup_pane.view)
        self.setup_pane.view.grab_focus()

    def show_macro(self, appearance=None):
        if self.closing:
            return
        self.set_title(f"NLMacro {VERSION}")
        if self.macro is None:
            uri = (folder / "index.html").as_uri()
            if os.environ.pop("NLMACRO_OPEN_PAGE", "") == "scenarios":
                uri += "#scenarios"
            self.macro = web_view("nlmacro", self.on_message, uri)
            self.macro.connect("web-process-terminated", self.on_close)
            self.add_page(self.macro, "macro")
            env = {**os.environ, **bot_env}
            if self.use_installed or (self.setup_pane and self.setup_pane.installed):
                env["APPIMAGE"] = str(release.installed_image())
            try:
                self.proc = subprocess.Popen([launcher, "--ui-controller"], stdin=subprocess.PIPE,
                                             stdout=subprocess.PIPE, text=True, encoding="utf-8", env=env)
            except OSError:
                self.show_failure(1)
                return
            finally:
                bot_env.clear()
            threading.Thread(target=self.listen, daemon=True).start()
            self.macro.load_uri(uri)
        elif appearance:
            self.deliver(json.dumps({"appearance": appearance}))
        self.pages.set_visible_child(self.macro)
        self.macro.grab_focus()

    def on_message(self, _, message):
        if self.closing or not self.proc or self.proc.poll() is not None:
            return
        try:
            request = json.loads(payload(message))
        except ValueError:
            return
        if not isinstance(request, dict):
            return
        if request.get("action") == "tray":
            self.native.set_language(request.get("language"))
            if request.get("op") == "hide":
                self.native.minimize()
            elif request.get("op") == "notify" and type(request.get("enabled")) is bool:
                enabled = self.native.enable_notifications(request["enabled"])
                self.deliver(json.dumps({"native": {"notify": enabled}}))
            return
        if request.get("action") == "setup":
            if request.get("language") in ("ru", "en") and request.get("theme") in ("dark", "light"):
                self.show_setup(request)
            return
        if request.get("action") == "language" and isinstance(request.get("settings"), dict):
            self.native.set_language(request["settings"].get("language"))
        self.send_request(request)

    def send_request(self, request):
        if self.closing or not self.proc or self.proc.poll() is not None or self.proc.stdin.closed:
            return
        try:
            self.proc.stdin.write(json.dumps(request) + "\n")
            self.proc.stdin.flush()
        except BrokenPipeError:
            pass  # The reader observes the exit and reports the failure.

    def deliver(self, line):
        if not self.closing:
            evaluate(self.macro, "window.receive(JSON.parse(" + json.dumps(line) + "))")
        return GLib.SOURCE_REMOVE

    def show_failure(self, code):
        message = "Ошибка контроллера. / Controller failed. Run from a terminal for details."
        if code == 78:
            message = ("NLMacro не видит дисплей X11. Проверь DISPLAY и XWayland.\n"
                       "Для niri нужен xwayland-satellite, для Sway — xwayland enable.\n\n"
                       "NLMacro cannot open the X11 display. Check DISPLAY and XWayland.\n"
                       "Use xwayland-satellite on niri or xwayland enable on Sway.")
        label = Gtk.Label(label=message, wrap=True, selectable=True)
        self.add_page(label, "error")
        self.pages.set_visible_child(label)

    def listen(self):
        for line in self.proc.stdout:
            GLib.idle_add(self.received, line)
        GLib.idle_add(self.exited, self.proc.wait())

    def received(self, line):
        if not self.closing:
            try:
                data = json.loads(line)
            except ValueError:
                return GLib.SOURCE_REMOVE
            if "live" in data:
                self.busy = bool(data["live"].get("running") or data["live"].get("busy"))
                self.native.session(bool(data["live"].get("running")), data["live"].get("failed") is True)
            self.deliver(line)
        return GLib.SOURCE_REMOVE

    def exited(self, code):
        if code and not self.closing:
            self.native.session(False, True)
            self.native.reveal(False)
            self.show_failure(code)
        else:
            self.finish_close()
        return GLib.SOURCE_REMOVE

    def finish_close(self):
        if not (self.setup_pane and self.setup_pane.busy) and (not self.proc or self.proc.poll() is not None):
            self.native.close()
            self.destroy()

    def on_close(self, *_):
        self.closing = True
        self.native.close()
        self.set_visible(False)
        if self.setup_pane:
            self.setup_pane.close()
        if self.proc and not self.proc.stdin.closed:
            try:
                self.proc.stdin.close()
            except BrokenPipeError:
                pass
        self.finish_close()
        return True


def command_line(app, command):
    args = command.get_arguments()[1:]
    mode = args[0] if args else ""
    window = app.get_active_window() or next(iter(app.get_windows()), None)
    if not window:
        window = MainWindow(app)
        window.start(mode)
    elif mode == "--setup":
        window.show_setup()
    window.native.reveal(True)
    return 0


def main():
    app = Gtk.Application(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
    app.connect("command-line", command_line)
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
