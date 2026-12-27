"""Local WebKit window. The packaged controller owns all game and settings access."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

folder = Path(__file__).resolve().parent
bundle = os.getenv("NLMACRO_BUNDLE_DIR")
launcher = Path(bundle) / "AppRun" if bundle else folder.parent / "mmacro"
page = (folder / "index.html").as_uri()

try:
    import gi

    try:
        gi.require_version("WebKit", "6.0")
    except ValueError:
        gi.require_version("Gtk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import Gtk, WebKit2 as WebKit, GLib
    else:
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk, WebKit, GLib
except (ImportError, ValueError):
    print("WebKitGTK unavailable, opening the Tk interface.", file=sys.stderr)
    os.environ["NLMACRO_UI"] = "tk"
    os.execv(launcher, [str(launcher), "gui"])

sys.path.insert(0, str(Path(bundle) / "usr/lib/nlmacro.pyz" if bundle else folder.parent))
from runtime_paths import VERSION

gtk4 = Gtk.get_major_version() == 4


def restrict_navigation(view, decision, kind):
    if kind == WebKit.PolicyDecisionType.RESPONSE:
        return False
    if kind == WebKit.PolicyDecisionType.NAVIGATION_ACTION:
        if decision.get_navigation_action().get_request().get_uri() == page:
            return False
    decision.ignore()
    return True


def activate(app):
    if app.get_active_window():
        app.get_active_window().present()
        return
    window = Gtk.ApplicationWindow(application=app, title=f"NLMacro {VERSION}")
    window.set_default_size(1024, 780)
    window.set_size_request(420, 400)
    channel = WebKit.UserContentManager()
    if gtk4:
        view = WebKit.WebView(user_content_manager=channel,
                              network_session=WebKit.NetworkSession.new_ephemeral())
    else:
        view = WebKit.WebView.new_with_user_content_manager(channel)
    view.connect("decide-policy", restrict_navigation)
    view.connect("context-menu", lambda *_: True)

    def set_child(widget):
        if gtk4:
            window.set_child(widget)
        else:
            if window.get_child():
                window.remove(window.get_child())
            window.add(widget)
            widget.show()

    set_child(view)
    proc = subprocess.Popen([launcher, "--ui-controller"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True, encoding="utf-8")

    def send(_, message):
        value = message if gtk4 else message.get_js_value()
        if value.is_string() and proc.poll() is None and not proc.stdin.closed:
            try:
                proc.stdin.write(value.to_string() + "\n")
                proc.stdin.flush()
            except BrokenPipeError:
                pass  # The listener reports controller exit.

    def deliver(line):
        if not proc.stdin.closed:
            script = "window.receive(JSON.parse(" + json.dumps(line) + "))"
            view.evaluate_javascript(script, -1, None, None, None, None)

    def finished(code):
        if code and not proc.stdin.closed:
            set_child(Gtk.Label(label="Controller failed. Run from a terminal for details."))
        else:
            window.destroy()

    def listen():
        for line in proc.stdout:
            GLib.idle_add(deliver, line)
        GLib.idle_add(finished, proc.wait())

    def close(*_):
        if proc.poll() is None:
            if not proc.stdin.closed:
                proc.stdin.close()
            window.set_visible(False)
            return True  # Wait for the controller to finish stopping the runner.
        return False

    channel.connect("script-message-received::nlmacro", send)
    if gtk4:
        channel.register_script_message_handler("nlmacro", None)
    else:
        channel.register_script_message_handler("nlmacro")
    window.connect("close-request" if gtk4 else "delete-event", close)
    view.connect("web-process-terminated", close)
    threading.Thread(target=listen, daemon=True).start()
    view.load_uri(page)
    window.present()


GLib.set_application_name("NLMacro")
GLib.set_prgname("nlmacro")
app = Gtk.Application(application_id="io.nlmacro.Stable")
app.connect("activate", activate)
sys.exit(app.run([]))
