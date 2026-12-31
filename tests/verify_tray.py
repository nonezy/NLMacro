"""Run under Xvfb + dbus-run-session with NLMACRO_TRAY_TEST=1 in the offline test sandbox."""
import io
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch


if __name__ != "__main__" or os.environ.get("NLMACRO_TRAY_TEST") != "1" or not os.getenv("DISPLAY", "").startswith(":"):
    raise SystemExit("Use an isolated display and private D-Bus session")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gi

require = gi.require_version


def toolkit(name, version):
    if name == "WebKit" and "--gtk3" in sys.argv:
        raise ValueError("Exercise the WebKit2 fallback")
    require(name, version)


with patch.object(gi, "require_version", toolkit):
    from ui import window

from gi.repository import Gio, GLib, Gtk
import tray


def wait(check, timeout=5):
    context = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        while context.pending():
            context.iteration(False)
        if check():
            return
        time.sleep(.01)
    raise AssertionError("GTK or D-Bus did not deliver the expected change")


bus = Gio.DBusConnection.new_for_address_sync(os.environ["DBUS_SESSION_BUS_ADDRESS"],
    Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)


def own(name):
    reply = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                          "RequestName", GLib.Variant("(su)", (name, 4)), None, Gio.DBusCallFlags.NONE, 1500, None)
    if reply.unpack()[0] != 1:
        raise RuntimeError("The test bus must be private")


def call(path, iface, method, signature, *args):
    results = []

    def done(connection, result):
        results.append(connection.call_finish(result).unpack())

    bus.call(owner, path, iface, method, GLib.Variant(signature, args), None,
             Gio.DBusCallFlags.NO_AUTO_START, 2000, None, done)
    wait(lambda: results)
    return results[0]


registered, notices = [], []
host = accepts = False
watcher = tray.WATCHERS[0]
own(watcher)
own(tray.NOTIFY)


def prop(connection, sender, path, iface, name):
    if name == "IsStatusNotifierHostRegistered":
        return GLib.Variant("b", host)
    return GLib.Variant("as", registered)


def receive(connection, sender, path, iface, method, params, invocation):
    if method == "Notify":
        notices.append(params.unpack())
        invocation.return_value(GLib.Variant("(u)", (1,)))
    elif method == "RegisterStatusNotifierItem":
        assert params.unpack() == (sender,)
        if accepts:
            registered.append(sender + tray.ITEM)
        invocation.return_value(None)


watch = tray.interface(watcher, {"IsStatusNotifierHostRegistered": "b", "RegisteredStatusNotifierItems": "as"},
                       {"RegisterStatusNotifierItem": ("s", "")})
notify = tray.interface(tray.NOTIFY, {}, {"Notify": ("s u s s s as a{sv} i", "u")})
bus.register_object(tray.WATCH, watch, receive, prop, None)
bus.register_object("/org/freedesktop/Notifications", notify, receive, None, None)
app = Gtk.Application(application_id="io.nlmacro.TrayChecks", flags=Gio.ApplicationFlags.NON_UNIQUE)
assert app.register(None)
w = window.MainWindow(app)
owner = w.native.bus.get_unique_name()
w.macro = Gtk.Label(label="Isolated session")
w.add_page(w.macro, "macro")
w.pages.set_visible_child(w.macro)
w.proc = SimpleNamespace(stdin=io.StringIO(), poll=lambda: None)
messages = []
w.deliver = lambda s: messages.append(json.loads(s))
w.present()
wait(w.get_visible)


def request(op, enabled=None):
    data = json.dumps({"action": "tray", "op": op, "enabled": enabled, "language": "en"})
    with patch.object(window, "payload", return_value=data):
        w.on_message(None, None)
    wait(lambda: not w.native.pending)


def session(running, failed=False):
    w.received(json.dumps({"live": {"running": running, "failed": failed, "feedback": "private text",
                                     "logs": ["secret"], "aura": "test"}}))


request("hide")
assert w.get_visible() and "unavailable" in messages[-1]["notice"]
host = True
request("hide")
assert w.get_visible() and not registered
accepts = True
request("hide")
assert not w.get_visible() and registered == [owner + tray.ITEM]
props, = call(tray.ITEM, "org.freedesktop.DBus.Properties", "GetAll", "(s)", "org.kde.StatusNotifierItem")
assert props["Status"] == "Active" and props["Menu"] == tray.MENU
assert props["IconPixmap"] or props["IconName"]
event = lambda n: call(tray.MENU, tray.DBUSMENU, "Event", "(isvu)", n, "clicked", GLib.Variant("i", 0), 0)
revision, layout = call(tray.MENU, tray.DBUSMENU, "GetLayout", "(iias)", 0, -1, [])
assert [child[1]["label"] for child in layout[2]] == ["Show NLMacro", "Stop"]
assert layout[2][1][1]["enabled"] is False
event(2)
assert not w.proc.stdin.getvalue()
session(True)
event(2)
assert w.proc.stdin.getvalue() == '{"action": "stop"}\n' and not w.get_visible()
session(False)
event(1)
wait(w.get_visible)
assert not notices
request("hide")
call(tray.ITEM, "org.kde.StatusNotifierItem", "Activate", "(ii)", 1, 1)
wait(w.get_visible)
assert len(registered) == 1
request("notify", True)
assert messages[-1] == {"native": {"notify": True}}
session(True)
session(False)
session(False)
session(True)
session(False, True)
wait(lambda: len(notices) == 2)
assert [n[4] for n in notices] == ["Session finished.", "Session ended with an error."]
assert all(n[6].get("suppress-sound") and not n[5] for n in notices)
assert "private" not in repr(notices) and "secret" not in repr(notices)
request("notify", False)
session(True)
session(False, True)
request("hide")
host = False
with patch.object(w, "present", side_effect=AssertionError("automatic focus")):
    wait(w.get_visible, 7)
assert len(notices) == 2 and not w.native.hidden
host = True
request("hide")
assert not w.get_visible()
w.on_close()
assert w.closing and w.proc.stdin.closed and not w.native.registrations and not w.native.timer
w.proc = None
w.finish_close()
print(f"GTK {Gtk.get_major_version()} · private tray, host loss, stop, silent opt-in and close OK")
