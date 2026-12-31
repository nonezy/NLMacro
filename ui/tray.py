"""Optional Linux status item and silent session notices on the GTK main loop."""
from pathlib import Path

from gi.repository import Gio, GLib


ITEM = "/StatusNotifierItem"
MENU = "/NLMacroMenu"
WATCH = "/StatusNotifierWatcher"
WATCHERS = ("org.kde.StatusNotifierWatcher", "org.freedesktop.StatusNotifierWatcher")
DBUSMENU = "com.canonical.dbusmenu"
NOTIFY = "org.freedesktop.Notifications"
V = GLib.Variant


def interface(name, properties, methods, signals=""):
    xml = f'<node><interface name="{name}">'
    for key, signature in properties.items():
        xml += f'<property name="{key}" type="{signature}" access="read"/>'
    for key, (inputs, outputs) in methods.items():
        xml += f'<method name="{key}">'
        for direction, args in (("in", inputs), ("out", outputs)):
            for arg in args.split():
                xml += f'<arg type="{arg}" direction="{direction}"/>'
        xml += '</method>'
    return Gio.DBusNodeInfo.new_for_xml(xml + signals + '</interface></node>').interfaces[0]


ITEM_INFO = [interface(watcher.replace("Watcher", "Item"), {
    "Id": "s", "Category": "s", "Title": "s", "Status": "s", "WindowId": "u",
    "IconName": "s", "IconPixmap": "a(iiay)", "Menu": "o", "ItemIsMenu": "b",
}, {"Activate": ("i i", ""), "SecondaryActivate": ("i i", ""),
    "ContextMenu": ("i i", ""), "Scroll": ("i s", "")}) for watcher in WATCHERS]

MENU_INFO = interface(DBUSMENU, {"Version": "u", "TextDirection": "s", "Status": "s", "IconThemePath": "as"}, {
    "GetLayout": ("i i as", "u (ia{sv}av)"), "GetGroupProperties": ("ai as", "a(ia{sv})"),
    "GetProperty": ("i s", "v"), "AboutToShow": ("i", "b"), "AboutToShowGroup": ("ai", "ai ai"),
    "Event": ("i s v u", ""), "EventGroup": ("a(isvu)", "ai"),
}, '<signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>')


def _pixmap():
    try:
        from gi.repository import GdkPixbuf
        image = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(Path(__file__).resolve().parents[1] / "mmacro.png"),
                                                       32, 32, False)
        data = image.get_pixels()
        result = bytearray()
        # StatusNotifierItem uses ARGB bytes in network order, including alpha.
        for y in range(32):
            for x in range(32):
                i = y * image.get_rowstride() + x * image.get_n_channels()
                result.append(data[i+3] if image.get_has_alpha() else 255)
                result.extend(data[i:i+3])
        return [(32, 32, bytes(result))]
    except (GLib.Error, ImportError):
        return []


class Desktop:
    def __init__(self, connection, *, hide, show, stop, feedback):
        self.bus = connection
        self.hide, self.show, self.stop, self.feedback = hide, show, stop, feedback
        self.notifications = self.running = self.closed = self.hidden = False
        self.language = "ru"
        self.registrations = []
        self.pending = False
        self.timer = 0
        self.revision = 1

    def text(self, ru, en):
        return en if self.language == "en" else ru

    def set_language(self, language):
        if language in ("ru", "en") and self.language != language:
            self.language = language
            self._update()

    def enable_notifications(self, enabled):
        self.notifications = enabled is True and self.bus is not None and not self.bus.is_closed()
        if enabled and not self.notifications:
            self.feedback(self.text("Нет подключения к D-Bus.", "No session bus available."))
        return self.notifications

    def session(self, running, failed=False):
        if self.closed or running == self.running:
            return
        self.running = running
        self._update()
        if running or not self.notifications:
            return
        # Never forward a log, profile name, Discord message or exception.
        body = (self.text("Сеанс завершился с ошибкой.", "Session ended with an error.") if failed
                else self.text("Сеанс завершён.", "Session finished."))
        args = V("(susssasa{sv}i)", ("NLMacro", 0, "applications-games", "NLMacro", body, [],
                                      {"suppress-sound": V("b", True), "transient": V("b", True)}, 5000))
        self._call(NOTIFY, "/org/freedesktop/Notifications", NOTIFY, "Notify", args,
                   lambda response: None)

    def _menu(self):
        return {
            0: {"children-display": V("s", "submenu")},
            1: {"label": V("s", self.text("Показать NLMacro", "Show NLMacro")), "enabled": V("b", True)},
            2: {"label": V("s", self.text("Стоп", "Stop")), "enabled": V("b", self.running)},
        }

    def _update(self):
        self.revision += 1
        if self.registrations and not self.bus.is_closed():
            self.bus.emit_signal(None, MENU, DBUSMENU, "LayoutUpdated", V("(ui)", (self.revision, 0)))

    def _invoke(self, _, sender, path, interface_name, method, parameters, invocation):
        args = parameters.unpack()
        answer = None
        if path == ITEM:
            if method in ("Activate", "SecondaryActivate"):
                self.reveal(True)
        elif method == "GetLayout":
            parent, depth, keys = args
            menu = self._menu()
            children = ([V("(ia{sv}av)", (n, menu[n], [])) for n in (1, 2)] if parent == 0 and depth else [])
            answer = V("(u(ia{sv}av))", (self.revision, (parent, menu.get(parent, {}), children)))
        elif method == "GetGroupProperties":
            ids, keys = args
            props = [(n, v) for n, v in self._menu().items() if not ids or n in ids]
            answer = V("(a(ia{sv}))", (props,))
        elif method == "GetProperty":
            n, key = args
            answer = V("(v)", (self._menu().get(n, {}).get(key, V("s", "")),))
        elif method == "AboutToShow":
            answer = V("(b)", (False,))
        elif method == "AboutToShowGroup":
            answer = V("(aiai)", ([], []))
        elif method in ("Event", "EventGroup"):
            events = args[0] if method == "EventGroup" else [args]
            selected = {n for n, kind, _, _ in events if kind == "clicked"}
            if selected == {1}:
                self.reveal(True)
            elif selected == {2} and self.running and not self.closed:
                self.stop()
            if method == "EventGroup":
                answer = V("(ai)", ([],))
        invocation.return_value(answer)

    def _export(self):
        if self.registrations:
            return
        icon = _pixmap()
        values = {
            "Id": V("s", "nlmacro"), "Title": V("s", "NLMacro"), "WindowId": V("u", 0),
            "Category": V("s", "ApplicationStatus"), "Status": V("s", "Active"),
            "ItemIsMenu": V("b", False), "Menu": V("o", MENU), "IconPixmap": V("a(iiay)", icon),
            "IconName": V("s", "" if icon else "applications-games"),
            "Version": V("u", 3), "TextDirection": V("s", "ltr"), "IconThemePath": V("as", []),
        }

        def prop(_, sender, path, iface, name):
            if path == MENU and name == "Status":
                return V("s", "normal")
            return values[name]

        for path, info in [(ITEM, spec) for spec in ITEM_INFO] + [(MENU, MENU_INFO)]:
            self.registrations.append(self.bus.register_object(path, info, self._invoke, prop, None))

    def _call(self, name, path, iface, method, args, then):
        def done(bus, result):
            try:
                reply = bus.call_finish(result).unpack()
            except GLib.Error:
                reply = None
            if not self.closed:
                then(reply)

        if not self.bus or self.bus.is_closed():
            then(None)
            return
        self.bus.call(name, path, iface, method, args, None, Gio.DBusCallFlags.NO_AUTO_START, 1500, None, done)

    def minimize(self):
        if self.closed or self.pending or self.hidden:
            return
        self.pending = True
        self._probe(0, register=True)

    def _probe(self, index, register):
        """A watcher alone can exist without a panel. Confirm both host and item."""
        if index == len(WATCHERS) or not self.bus or self.bus.is_closed():
            self.pending = False
            if self.hidden:
                self.reveal(False)
            self.feedback(self.text("Системный трей недоступен. Окно останется на экране.",
                                    "System tray unavailable. The window will stay visible."))
            return
        watcher = WATCHERS[index]

        def checked(reply):
            if not self.pending:
                return
            state = reply[0] if reply and isinstance(reply[0], dict) else {}
            if state.get("IsStatusNotifierHostRegistered") is not True:
                self._probe(index+1, register)
                return
            owner = self.bus.get_unique_name()
            entries = state.get("RegisteredStatusNotifierItems") or []
            if self.registrations and (owner in entries or owner+ITEM in entries):
                self.pending = False
                if not self.hidden and self.hide():
                    self.hidden = True
                    self.timer = GLib.timeout_add_seconds(3, self._monitor)
            elif register:
                try:
                    self._export()
                except GLib.Error:
                    self._unexport()
                    self._probe(len(WATCHERS), False)
                    return
                self._call(watcher, WATCH, watcher, "RegisterStatusNotifierItem", V("(s)", (owner,)),
                           lambda result: self._probe(index if result is not None else index+1, False))
            else:
                self._probe(index+1, False)

        self._call(watcher, WATCH, "org.freedesktop.DBus.Properties", "GetAll", V("(s)", (watcher,)), checked)

    def _monitor(self):
        if not self.pending:
            self.pending = True
            self._probe(0, register=False)
        return self.hidden

    def reveal(self, explicit):
        self.pending = False
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if not self.closed and (self.hidden or explicit):
            self.hidden = False
            self.show(explicit)

    def _unexport(self):
        for handle in self.registrations:
            self.bus.unregister_object(handle)
        self.registrations.clear()

    def close(self):
        self.closed = True
        self.reveal(False)
        self._unexport()
