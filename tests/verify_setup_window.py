"""Drive the packaged GTK/WebKit window on private X11 or Wayland displays, without network or game.

Usage: python3 tests/verify_setup_window.py IMAGE [--previous PREVIOUS_APPIMAGE] [--screenshots OUTPUT_DIR | --sway]
Set NLMACRO_XVFB or NLMACRO_WM_TOOLS if Xvfb or the Sway prefix is outside PATH.
No input is sent to the host session.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch


VERSION = os.environ.get("NLMACRO_EXPECTED_VERSION")


def exercise():
    assert Path.home() == Path("/lab/home") and os.environ["DISPLAY"].startswith(":")
    assert os.environ["NLMACRO_WINDOW_TEST"] == "1"
    wayland = os.getenv("GDK_BACKEND") == "wayland"
    bundle = Path(os.environ["NLMACRO_BUNDLE_DIR"])
    source = bundle / "usr/share/nlmacro/ui/window.py"
    spec = importlib.util.spec_from_file_location("packed_window", source)
    ui = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ui)
    from gi.repository import GLib, Gtk, Gio
    from season import REVISION
    assert ui.APP_ID == ("io.nlmacro.NLMacro020" if VERSION == "0.2.2" else "io.nlmacro.Beta016v6")
    app = Gtk.Application(application_id=ui.APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)
    assert app.register(None)
    ctx = GLib.MainContext.default()

    def wait(check, name, seconds=15):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while ctx.pending():
                ctx.iteration(False)
            if check():
                return
            time.sleep(.025)
        raise AssertionError(f"Timeout waiting for {name}")

    def js(view, expression):
        result = []

        def done(obj, task):
            try:
                result.append(obj.evaluate_javascript_finish(task).to_string())
            except Exception as exc:
                result.append(exc)

        view.evaluate_javascript(expression, -1, None, None, None, done)
        wait(lambda: result, expression)
        if isinstance(result[0], Exception):
            raise result[0]
        return result[0]

    def ready(view, expression):
        wait(lambda: js(view, "Boolean(" + expression + ")") == "true", expression)

    def click(view, selector):
        ready(view, f"document.querySelector({selector!r}) && !document.querySelector({selector!r}).disabled")
        js(view, f"document.querySelector({selector!r}).click(); true")

    def snapshot(name):
        if not os.getenv("NL_CAPTURE"):
            return
        from PIL import ImageGrab
        end = time.monotonic() + .55
        wait(lambda: time.monotonic() >= end, "paint")
        image = ImageGrab.grab(bbox=(0, 0, win.get_width(), win.get_height()),
                               xdisplay=os.environ["DISPLAY"])
        image.save(f"/lab/{name}.png")

    def launch(mode):
        win = ui.MainWindow(app)
        expected = os.environ["WAYLAND_DISPLAY"] if wayland else ":91"
        assert win.get_display().get_name().split(".")[0] == expected
        win.start(mode)
        win.present()
        return win

    def close(win):
        win.close()
        wait(lambda: not app.get_windows(), "GTK and runner shutdown")
        if win.proc:
            assert win.proc.poll() == 0
        assert not list(ui.release.install_dir().glob(".setup-*"))

    def setup(win):
        wait(lambda: win.setup_pane and win.setup_pane.active, "NL Setup")
        view = win.setup_pane.view
        ready(view, "document.querySelector('.primary') && !document.querySelector('.primary').disabled")
        return view

    def macro(win):
        wait(lambda: win.macro and win.pages.get_visible_child() == win.macro, "macro")
        ready(win.macro, "document.querySelector('#timerNL') && !document.querySelector('[data-page=Зелья]').hidden")
        assert win.proc.poll() is None and len(app.get_windows()) == 1
        badge = js(win.macro, "getComputedStyle(document.querySelector('#nlm .bottom'), '::after').content")
        assert json.loads(badge) == VERSION + (" · " + REVISION if REVISION else ""), badge
        return win.macro

    image = ui.release.installed_image()
    assert not image.exists()
    previous = Path("/opt/previous.AppImage")
    if previous.is_file():
        subprocess.run([previous, "--appimage-extract-and-run", "--install"], check=True, timeout=60)
        launcher = image.parent / "nlmacro"
        old = subprocess.check_output([launcher, "--version"], text=True).strip().split()[-1]
        assert old in ("0.1.6-beta-2", "0.1.6-beta-3", "0.1.6-beta-4", "0.1.6-beta-5", "0.1.6-beta-6", "0.2.0", "0.2.1"), old
        config = ui.desktop_config.CONFIG
        config.parent.mkdir(parents=True, exist_ok=True)
        original = json.dumps(dict(language="ru", theme="dark", vip=True, grail_vip_checks=True, launch_client="Sober",
                                   auto_chalice=True, chalice_biomes="WINDY"))
        config.write_text(original)
        win = launch("")
        page = setup(win)
        assert "Обновить и открыть" in js(page, "document.querySelector('.primary').textContent")
        snapshot("update")
        click(page, ".primary")
        macro(win)
        assert win.get_title() == f"NLMacro {VERSION}"
        assert ui.release.installation_state() == "installed"
        assert config.read_text() == original
        assert ui.desktop_config.load()["auto_chalice"]
        assert ui.desktop_config.load()["launch_client"] == "Nightcap"
        assert VERSION in subprocess.check_output([launcher, "--version"], text=True)
        entries = list((image.parent.parent / "applications").glob("nlmacro*.desktop"))
        assert len(entries) == 1 and f"Name=NLMacro {VERSION}" in entries[0].read_text()
        snapshot("updated")
        close(win)
        print(f"Update and open from {old} passed with one shortcut and the original settings", flush=True)
        return
    win = launch("")
    page = setup(win)
    assert "Установить и открыть" in js(page, "document.querySelector('.primary').textContent")
    assert win.proc is None
    snapshot("setup")
    click(page, ".secondary")
    click(page, "[data-copy=install]")
    if ui.GTK4:
        clipboard = page.get_clipboard()
        contents = []
        clipboard.read_text_async(None, lambda cb, task: contents.append(cb.read_text_finish(task)))
        wait(lambda: contents, "copied command")
        assert contents == [ui.release.command()]
    click(page, "[data-act=open]")
    macro(win)
    assert not image.exists()
    close(win)
    print("Portable launch from setup passed", flush=True)

    # Hold the first real chunk until the GTK event loop has time to cancel,
    # even on a tmpfs where copying the whole image can finish in one frame.
    stage = ui.release._stage_image

    def wait_for_cancel(src, dst, digest, progress, cancel):
        def delayed(step, percent):
            progress(step, percent)
            if step == "copy":
                assert cancel.wait(10), "Cancel from the window did not reach the copy worker"

        stage(src, dst, digest, delayed, cancel)

    with patch.object(ui.release, "_stage_image", wait_for_cancel):
        win = launch("--setup")
        page = setup(win)
        click(page, ".primary")
        ready(page, "document.querySelector('.step').textContent.includes('Копируем')")
        click(page, "[data-act=cancel]")
        ready(page, "document.querySelector('.live').textContent.includes('отменена')")
        assert not image.exists() and not win.setup_pane.busy
        assert not list(ui.release.install_dir().glob(".setup-*"))
        click(page, ".primary")
        ready(page, "document.querySelector('.step').textContent.includes('Копируем')")
        close(win)
        assert not image.exists() and ui.release.installation_state() == "absent"
    print("Cancel, retry and close during installation passed", flush=True)

    win = launch("")
    page = setup(win)
    click(page, ".language")
    click(page, "[data-lang=en]")
    click(page, ".theme")
    click(page, ".primary")
    view = macro(win)
    ready(view, "document.querySelector('.langNL select').value === 'English'")
    assert js(view, "document.querySelector('#nlm').style.colorScheme") == "light"
    assert image.is_file() and ui.release.installation_state() == "installed"
    controller = win.proc.pid
    snapshot("macro")
    click(view, "[data-page=Макрос]")
    ready(view, "document.querySelector('[data-season=stop_minutes]')")
    ready(view, "document.querySelector('.dev-note')?.innerText.includes('In development')")
    snapshot("development-en")
    js(view, """const el = document.querySelector('[data-season=stop_minutes]');
               el.value = '71'; el.dispatchEvent(new Event('input',{bubbles:true})); true""")
    click(view, "[data-page=Подключение]")
    click(view, "[data-act=setup]")
    page = setup(win)
    ready(page, "document.documentElement.lang === 'en' && document.querySelector('.primary').textContent.includes('Back')")
    click(page, ".language")
    click(page, "[data-lang=ru]")
    click(page, ".theme")
    click(page, ".primary")
    assert win.proc.pid == controller
    ready(view, "document.querySelector('.langNL select').value === 'Русский'")
    ready(view, "document.querySelector('#nlm').style.colorScheme === 'dark'")
    snapshot("connection")
    click(view, "[data-act=calibrate]")
    ready(view, "document.querySelector('#calibration').open && document.querySelectorAll('#cal-key option').length === 7")
    assert len(app.get_windows()) == 1
    snapshot("calibration")
    click(view, "[data-cal=measure]")
    ready(view, "document.querySelector('#calibration [role=status]').textContent.includes('Осталось')")
    click(view, ".cal-head [data-cal=close]")
    ready(view, "!document.querySelector('#calibration').open")
    click(view, "[data-act=calibrate]")
    ready(view, "document.querySelector('#cal-key')?.disabled === false")
    assert js(view, "document.querySelector('[data-cal=save]').disabled") == "true"
    click(view, ".cal-buttons [data-cal=close]")
    assert win.proc.pid == controller
    print("In-window calibration, cancel during measurement and reopen passed", flush=True)
    click(view, "[data-page=Макрос]")
    ready(view, "document.querySelector('[data-season=stop_minutes]')?.value === '71'")
    ready(view, "document.querySelector('.dev-note')?.innerText.includes('В разработке')")
    snapshot("development-ru")
    click(view, "[data-fold=rewards] summary")
    ready(view, "document.querySelectorAll('[data-reward]').length === 25")
    js(view, "document.querySelector('#bodyNL').scrollTop = 5000; true")
    ready(view, "document.querySelector('#bodyNL').scrollTop > 0 && window.scrollY === 0")
    assert js(view, "document.querySelector('header').getBoundingClientRect().top") == "0"
    snapshot("rewards")
    click(view, "[data-page=Зелья]")
    js(view, """document.querySelector('[data-pick=biome]').value = "THE NULL'S EXISTENCE";
               document.querySelector('[data-pick=biome]').dispatchEvent(new Event('change', {bubbles:true})); true""")
    ready(view, "document.querySelector('#bodyNL').textContent.includes('разработчики')")
    click(view, "[data-plan=add]")
    js(view, """document.querySelector('[data-amount]').value = '100';
               document.querySelector('[data-amount]').dispatchEvent(new Event('input',{bubbles:true})); true""")
    click(view, "[data-plan='tab:craft']")
    snapshot("craft")
    click(view, "[data-plan='tab:shop']")
    js(view, """document.querySelector('[data-season=buy_budget]').value = '500';
               document.querySelector('[data-season=buy_budget]').dispatchEvent(new Event('input',{bubbles:true}));
               document.querySelector('[data-price]').value = '100'; true""")
    click(view, "[data-plan=add]")
    click(view, "[data-plan='max:0']")
    assert js(view, "document.querySelector('[data-plan^=max]').getAttribute('aria-pressed')") == "true"
    ready(view, "document.querySelector('.dev-note')?.innerText.includes('чека Jester')")
    ready(view, "document.querySelector('[data-season=merchant_buy]').getAttribute('aria-describedby').includes('dev-note-')")
    snapshot("shop")
    click(view, "[data-plan='max:0']")
    assert js(view, "document.querySelector('[data-amount^=count]').value") == "1"
    click(view, "[data-plan='tab:pop']")
    assert js(view, "document.querySelector('[data-amount]').value") == "100"
    assert js(view, "document.querySelector('[data-season=auto_pop]').checked") == "false"
    snapshot("pop")
    print("Scroll containment, rewards, developer biomes, quantities and Set to Max toggle passed", flush=True)
    assert json.loads(ui.desktop_config.CONFIG.read_text())["stop_minutes"] != 71
    close(win)
    print("Install, handoff, preferences, single controller and unsaved form passed", flush=True)

    win = launch("")
    view = macro(win)
    assert win.setup_pane is None
    ready(view, "document.querySelector('#run kbd')?.textContent === 'F1'")
    if not wayland:
        # Send physical key events only to this private Xvfb display. Use the
        # monitoring preset and a local log so no game client or input is needed.
        assert os.environ["DISPLAY"] == ":91" and Path("/lab/run").is_dir()
        sys.path.append(str(bundle / "usr/lib/nlmacro"))
        from Xlib import X, XK, display
        from Xlib.ext import xtest
        log = Path.home() / ".var/app/io.github.CoderDayton.nightcap/.local/state/mocktail/logs/latest.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text('[BloxstrapRPC] {"command":"SetRichPresence","data":{"largeImage":{"hoverText":"Windy"}}}\n')
        control = Path("/lab/run/mmacro-linux/control.sock")
        click(view, "[data-page=Профили]")
        click(view, "[data-act=preset0]")
        click(view, "[data-page=Сеанс]")
        conn = display.Display()
        try:
            title = conn.intern_atom("_NET_WM_NAME")
            windows = [w for w in conn.screen().root.query_tree().children
                       if (name := w.get_full_property(title, X.AnyPropertyType))
                       and name.value.decode("utf-8", "replace") == win.get_title()]
            assert len(windows) == 1
            windows[0].set_input_focus(X.RevertToParent, X.CurrentTime)
            conn.sync()
            wait(win.is_active, "macro window focus")

            def press(key):
                assert conn.get_input_focus().focus == windows[0]
                code = conn.keysym_to_keycode(XK.string_to_keysym(key))
                xtest.fake_input(conn, X.KeyPress, detail=code)
                xtest.fake_input(conn, X.KeyRelease, detail=code)
                conn.sync()

            snapshot("start")
            press("F1")
            wait(control.is_socket, "F1 start")
            ready(view, "document.querySelector('#run kbd')?.textContent === 'F2'")
            snapshot("stop")
            press("F2")
            wait(lambda: not control.exists(), "F2 stop")
            ready(view, "document.querySelector('#run kbd')?.textContent === 'F1'")
            print("F1 start, F2 stop and visible shortcut changes passed", flush=True)

            # Use only the throwaway home in this private X server. Exercise
            # the real WebKit -> controller -> socket path for both stops.
            database = Path("/lab/home/.local/state/mmacro-linux/stats-016-beta2.sqlite3")
            database.parent.mkdir(parents=True, exist_ok=True)
            for case in ("corrupt", "locked"):
                for suffix in ("", "-wal", "-shm"):
                    database.with_name(database.name + suffix).unlink(missing_ok=True)
                lock = None
                try:
                    if case == "corrupt":
                        database.write_bytes(b"Invalid test database" * 50)
                    else:
                        lock = sqlite3.connect(database)
                        lock.execute("CREATE TABLE runs(id INTEGER PRIMARY KEY)")
                        lock.execute("BEGIN EXCLUSIVE")
                    click(view, "[data-page=Сеанс]")
                    press("F1")
                    wait(control.is_socket, f"{case} start")
                    ready(view, "document.querySelector('#run kbd')?.textContent === 'F2'")
                    click(view, "[data-page=Статистика]")
                    ready(view, "/Could not read statistics|Не удалось прочитать статистику/.test(document.body.innerText)")
                    assert control.is_socket()
                    snapshot(case + "-stats")
                    start = time.monotonic()
                    if case == "corrupt":
                        press("F2")
                    else:
                        click(view, "#run")
                    wait(lambda: not control.exists(), f"{case} stop", seconds=3)
                    elapsed = time.monotonic() - start
                    ready(view, "document.querySelector('#run kbd')?.textContent === 'F1'")
                    assert win.proc.poll() is None
                    print(f"{case} statistics: stopped in {elapsed:.3f}s, controller alive", flush=True)
                finally:
                    if lock is not None:
                        lock.close()
        finally:
            conn.close()
    close(win)
    win = launch("--setup")
    page = setup(win)
    assert "Открыть NLMacro" in js(page, "document.querySelector('.primary').textContent")
    click(page, ".primary")
    macro(win)
    close(win)
    print("Second launch and explicit --setup passed", flush=True)
    launcher = ui.release.install_dir() / "nlmacro"
    if wayland:
        test_sway_menu(launcher)
    else:
        test_menu(bundle, launcher)


def test_sway_menu(launcher):
    """Verify both real actions have the same native Wayland surface."""
    import gi
    from gi.repository import Gio
    try:
        gi.require_version("GioUnix", "2.0")
    except ValueError:
        desktop_type = Gio.DesktopAppInfo
    else:
        from gi.repository import GioUnix
        desktop_type = GioUnix.DesktopAppInfo
    entry = desktop_type.new("nlmacro-016-beta2.desktop")
    assert entry and entry.get_action_name("Setup") == "NL Setup"
    context = Gio.AppLaunchContext()
    for key in ("APPIMAGE", "APPDIR", "NLMACRO_BUNDLE_DIR"):
        context.unsetenv(key)

    def find(title):
        deadline = time.monotonic() + 16
        while time.monotonic() < deadline:
            nodes = [json.loads(subprocess.check_output(["swaymsg", "-r", "-t", "get_tree"]))]
            while nodes:
                node = nodes.pop()
                if (node.get("name") or "").startswith(title):
                    assert node["shell"] == "xdg_shell"
                    return node["id"]
                nodes.extend(node.get("nodes", []) + node.get("floating_nodes", []))
            time.sleep(.08)
        raise AssertionError(f"No Wayland window with title {title}")

    assert entry.launch([], context)
    window = find(f"NLMacro {VERSION}")
    try:
        entry.launch_action("Setup", context)
        assert find("NL Setup") == window
    finally:
        subprocess.run(["swaymsg", "-q", f"[con_id={window}]", "kill"], check=True)
    deadline = time.monotonic() + 12
    while list(launcher.parent.glob(".run.*")):
        assert time.monotonic() < deadline, "The installed process did not close"
        time.sleep(.05)
    print("GIO menu launch and NL Setup action reused one native Wayland window", flush=True)


def test_menu(bundle, launcher):
    """Run the actual installed shortcut and send its setup action to the same GApplication."""
    sys.path.append(str(bundle / "usr/lib/nlmacro"))
    from Xlib import X, display, protocol
    d = display.Display()
    root = d.screen().root
    atom = d.intern_atom("_NET_WM_NAME")

    def find(prefix):
        deadline = time.monotonic() + 16
        while time.monotonic() < deadline:
            assert proc.poll() is None, proc.returncode
            for window in root.query_tree().children:
                name = window.get_full_property(atom, X.AnyPropertyType)
                if name and name.value.decode("utf-8", "replace").startswith(prefix):
                    return window
            time.sleep(.05)
        raise AssertionError(f"No {prefix} window")

    env = os.environ.copy()
    for key in ("APPIMAGE", "APPDIR", "NLMACRO_BUNDLE_DIR"):
        env.pop(key, None)
    def wm_close(window):
        window.send_event(protocol.event.ClientMessage(
            window=window, client_type=d.intern_atom("WM_PROTOCOLS"),
            data=(32, [d.intern_atom("WM_DELETE_WINDOW"), X.CurrentTime, 0, 0, 0])))
        d.sync()
        assert proc.wait(timeout=12) == 0

    # The sandbox has no /dev/fuse. Run the file as a file manager would.
    proc = subprocess.Popen([os.environ["APPIMAGE"]], env=env)
    try:
        window = find(f"NLMacro {VERSION}")
        time.sleep(1.7)
        assert find(f"NLMacro {VERSION}").id == window.id
        wm_close(window)
        print("Direct AppImage opening without FUSE passed", flush=True)
        proc = subprocess.Popen([launcher, "gui"], env=env)
        window = find(f"NLMacro {VERSION}")
        subprocess.run([launcher, "--setup"], check=True, timeout=16, env=env)
        assert find("NL Setup").id == window.id
        wm_close(window)
        assert not list(launcher.parent.glob(".run.*"))
        print("Real launcher and desktop setup action reused one window", flush=True)
    finally:
        d.close()
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)


def worker():
    assert Path.home() == Path("/lab/home") and Path.cwd() == Path("/lab")
    assert os.path.ismount("/tmp") and not Path("/dev/uinput").exists()
    image = Path(os.environ["APPIMAGE"])
    subprocess.run([image, "--appimage-extract"], check=True, stdout=subprocess.DEVNULL)
    if os.environ["GDK_BACKEND"] == "wayland":
        session = Path("/lab/session")
        config = Path("/lab/sway.conf")
        config.write_text('xwayland force\noutput * mode 1280x850\n'
                          'exec printenv DISPLAY WAYLAND_DISPLAY SWAYSOCK > /lab/session\n')
        (Path.home() / ".Xauthority").touch(mode=0o600)
        server = subprocess.Popen(["sway", "-c", str(config)])
        try:
            for _ in range(250):
                if session.exists() and len(session.read_text().splitlines()) == 3:
                    break
                assert server.poll() is None
                time.sleep(.04)
            display, wayland, ipc = session.read_text().splitlines()
            assert (Path("/lab/run") / wayland).is_socket() and Path(ipc).is_socket()
            os.environ.update(DISPLAY=display, WAYLAND_DISPLAY=wayland, SWAYSOCK=ipc)
            exercise()
        finally:
            server.terminate()
            server.wait(timeout=5)
        return
    server = subprocess.Popen(["/opt/Xvfb", ":91", "-screen", "0", "1080x850x24", "-noreset", "-nolisten", "tcp"])
    try:
        for _ in range(120):
            if Path("/tmp/.X11-unix/X91").exists():
                break
            assert server.poll() is None
            time.sleep(.025)
        exercise()
    finally:
        server.terminate()
        server.wait(timeout=5)


def verify(image, screenshots, sway=False, previous=None):
    xvfb = os.getenv("NLMACRO_XVFB") or shutil.which("Xvfb")
    if not sway and not xvfb:
        raise RuntimeError("Set NLMACRO_XVFB to an executable Xvfb server")
    with tempfile.TemporaryDirectory(prefix="nlm-test-window-") as directory:
        root = Path(directory)
        (root / "home").mkdir()
        (root / "run").mkdir(mode=0o700)
        env = dict(PATH="/usr/bin", HOME="/lab/home", LANG="C.UTF-8", XDG_RUNTIME_DIR="/lab/run",
                   DISPLAY=":91", XDG_SESSION_TYPE="x11", XDG_CURRENT_DESKTOP="XFCE",
                   GDK_BACKEND="x11", GSK_RENDERER="cairo", WEBKIT_DISABLE_DMABUF_RENDERER="1",
                   APPIMAGE="/opt/NLMacro AppImage", APPDIR="/lab/squashfs-root",
                   NLMACRO_BUNDLE_DIR="/lab/squashfs-root", NLMACRO_WINDOW_TEST="1")
        expected = image.name.removeprefix("NLMacro-").removesuffix("-x86_64.AppImage")
        assert expected in ("0.1.6-beta-6", "0.2.2")
        env["NLMACRO_EXPECTED_VERSION"] = expected
        if screenshots:
            env["NL_CAPTURE"] = "1"
        overlay = []
        if previous:
            overlay += ["--ro-bind", previous.resolve(strict=True), "/opt/previous.AppImage"]
        if sway:
            env.pop("DISPLAY")
            env.update(GDK_BACKEND="wayland", XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="sway",
                       WLR_BACKENDS="headless", WLR_RENDERER="pixman", WLR_LIBINPUT_NO_DEVICES="1")
            if tools := os.getenv("NLMACRO_WM_TOOLS"):
                env.update(PATH="/opt/tools/bin:/usr/bin", LD_LIBRARY_PATH="/opt/tools/lib")
                overlay += ["--ro-bind", Path(tools).resolve(), "/opt/tools"]
        else:
            overlay += ["--ro-bind", Path(xvfb).resolve(), "/opt/Xvfb"]
        if Path("/usr/share/glvnd/egl_vendor.d/10_nvidia.json").exists():
            overlay += ["--ro-bind", "/dev/null", "/usr/share/glvnd/egl_vendor.d/10_nvidia.json"]
        command = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session",
                   "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc",
                   "--ro-bind", "/bin", "/bin", "--ro-bind", "/lib", "/lib", "--ro-bind", "/lib64", "/lib64",
                   "--dev", "/dev", "--proc", "/proc", "--ro-bind", "/sys", "/sys",
                   "--tmpfs", "/tmp", "--tmpfs", "/run",
                   "--perms", "01777", "--dir", "/tmp/.X11-unix", *overlay,
                   "--ro-bind", image.resolve(), env["APPIMAGE"],
                   "--ro-bind", Path(__file__).resolve(), "/opt/test.py", "--bind", root, "/lab",
                   "--chdir", "/lab", "--", "dbus-run-session", "--", "/usr/bin/python3", "-I", "-B",
                   "/opt/test.py", "--worker"]
        try:
            subprocess.run(command, env=env, timeout=100, check=True)
        finally:
            if screenshots:
                screenshots.mkdir(exist_ok=True, parents=True)
                for shot in root.glob("*.png"):
                    shutil.copyfile(shot, screenshots / shot.name)


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        worker()
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("image", type=Path)
        parser.add_argument("--previous", type=Path)
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--screenshots", type=Path)
        mode.add_argument("--sway", action="store_true")
        arguments = parser.parse_args()
        verify(arguments.image, arguments.screenshots, arguments.sway, arguments.previous)
