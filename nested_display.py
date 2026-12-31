"""One private Xwayland or Xephyr display for a foreground game inside a regular window."""
import json
import os
from pathlib import Path
import secrets
import select
import shutil
import socket
import struct
import subprocess
import tempfile
import time

from localization import tr
from nightcap_launch import CHAT_TRACE, NIGHTCAP_APP_ID, X11_FLAGS
import private_server
from performance_mode import flatpak_args
from runtime_paths import launcher_command
from desktop_environment import background_server, detect_desktop

SIZES = ("Auto", "1280x720", "1600x900", "1920x1080")
CLIENTS = {"nightcap": NIGHTCAP_APP_ID}
PID_KEY = "NLMACRO_WINDOW_PID"
CLIENT_KEY = "NLMACRO_WINDOW_CLIENT"
SIZE_KEY = "NLMACRO_WINDOW_SIZE"


def viewport(width, height):
    """Keep the original aspect ratio inside the available display area."""
    unit = min(width // 16, height // 9)
    if unit < 40:
        raise RuntimeError(tr("Фоновое окно слишком мало для игры."))
    w, h = 16 * unit, 9 * unit
    return (width - w) // 2, (height - h) // 2, w, h


def _float_on_hyprland(server, size):
    """Keep the new display from shrinking when the user opens a tiled app."""
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or not shutil.which("hyprctl"):
        return

    def query(command):
        return json.loads(subprocess.check_output(["hyprctl", "-j", command], timeout=1,
                                                  stderr=subprocess.DEVNULL))

    def dispatch(action, args=""):
        if server.poll() is None:
            command = f'hl.dsp.window.{action}({{window="pid:{int(server.pid)}"{args}}})'
            subprocess.run(["hyprctl", "dispatch", command], timeout=1, check=True, capture_output=True)

    try:
        end = time.monotonic() + 2
        while time.monotonic() < end and server.poll() is None:
            window = next((w for w in query("clients")
                           if w.get("pid") == server.pid and w.get("mapped") and not w.get("xwayland")
                           and w.get("class") == "org.freedesktop.Xwayland"), None)
            if window:
                break
            time.sleep(.06)
        else:
            return
        if not window.get("floating"):
            dispatch("float", ', action="on"')
        if size == "Auto":
            return
        # Tiling can replace -geometry before the display becomes floating.
        width, height = map(int, size.split("x"))
        monitor = next((m for m in query("monitors") if m["id"] == window["monitor"]), None)
        if monitor:
            w, h = int(monitor["width"] / monitor["scale"]), int(monitor["height"] / monitor["scale"])
            if monitor.get("transform", 0) % 2:
                w, h = h, w
            left, top, right, bottom = monitor.get("reserved", (0, 0, 0, 0))
            _, _, width, height = viewport(min(width, w-left-right), min(height, h-top-bottom))
        if not window.get("floating") or window.get("size") != [width, height]:
            dispatch("resize", f", x={width}, y={height}, relative=false")
            dispatch("center")
    except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError, subprocess.SubprocessError):
        # Older compositors can still use a manually floated window.
        return


def _authority(cookie, number=None):
    """Server accepts this cookie. Give clients a record for the assigned local display only."""
    address = socket.gethostname().encode() if number is not None else b""
    fields = (address, number or b"", b"MIT-MAGIC-COOKIE-1", cookie)
    return struct.pack(">H", 256 if address else 65535) + b"".join(
        struct.pack(">H", len(part)) + part for part in fields)


def _display_start():
    """Avoid the host name even when its socket has a compositor suffix."""
    host = os.environ.get("DISPLAY", "").rsplit(":", 1)[-1].split(".")[0]
    number = int(host) + 1 if host.isascii() and host.isdigit() else 1
    while any(os.path.lexists(path) for path in (
            f"/tmp/.X11-unix/X{number}", f"/tmp/.X11-unix/X{number}_", f"/tmp/.X{number}-lock")):
        number += 1
    return ":%d" % number


def _number(pipe):
    # Xwayland can write the number and newline separately. Closing the pipe
    # before the newline can abort the server during startup.
    deadline = time.monotonic() + 8
    line = b""
    while len(line) <= 5:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([pipe], [], [], remaining)[0]:
            break
        chunk = os.read(pipe, 32)
        if not chunk:
            break
        line += chunk
        if line.endswith(b"\n") and len(line) <= 6 and line[:-1].isdigit():
            return line[:-1]
        if not line.isdigit():
            break
    raise RuntimeError(tr("Не удалось открыть отдельный дисплей для игры."))


def _finish(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)


class GameWindow:
    def __init__(self, *, fps=0):
        self.fps = fps
        self.directory = self.server = self.player = None
        self.environment = None

    def open(self, client, size):
        if client not in CLIENTS or size not in SIZES or self.server:
            raise ValueError(tr("Проверь клиент и размер фонового окна."))
        server = background_server()
        if server == "Xephyr":
            if not os.environ.get("DISPLAY") or not shutil.which(server):
                raise RuntimeError(tr("Для фонового окна в X11 нужен Xephyr."))
            options = ["-screen", "1280x720" if size == "Auto" else size, "-no-host-grab"]
        else:
            if not os.environ.get("WAYLAND_DISPLAY") or not shutil.which(server):
                raise RuntimeError(tr("Для фонового окна нужны Wayland и Xwayland."))
            options = ["-decorate"] if size == "Auto" else ["-geometry", size, "-decorate"]
        self.directory = tempfile.TemporaryDirectory(prefix="nlmacro-display-", dir=os.environ.get("XDG_RUNTIME_DIR"))
        try:
            path = Path(self.directory.name)
            cookie = secrets.token_bytes(16)
            server_file = path / "server"
            server_file.write_bytes(_authority(cookie))
            server_file.chmod(0o600)
            reader, writer = os.pipe()
            try:
                try:
                    self.server = subprocess.Popen(
                        [server, _display_start(), "-displayfd", str(writer), "-nolisten", "tcp", "-auth", str(server_file),
                         *options, "-noreset"],
                        pass_fds=(writer,), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
                finally:
                    os.close(writer)
                number = _number(reader)
            finally:
                os.close(reader)
            display = ":" + number.decode("ascii")
            if display == os.environ.get("DISPLAY", "").split(".")[0] or self.server.poll() is not None:
                raise RuntimeError(tr("Не удалось открыть отдельный дисплей для игры."))
            if server == "Xwayland" and detect_desktop() == "hyprland":
                _float_on_hyprland(self.server, size)
            authority = path / "client"
            authority.write_bytes(_authority(cookie, number))
            authority.chmod(0o600)
            env = dict(os.environ, DISPLAY=display, XAUTHORITY=str(authority), XDG_SESSION_TYPE="x11",
                       NLMACRO_WINDOW_SERVER=server)
            for key in ("WAYLAND_DISPLAY", "WAYLAND_SOCKET", "HYPRLAND_INSTANCE_SIGNATURE", "SWAYSOCK",
                        "NIRI_SOCKET", "WAYFIRE_SOCKET", "I3SOCK", "BSPWM_SOCKET"):
                env.pop(key, None)
            env.update({PID_KEY: str(self.server.pid), CLIENT_KEY: client, SIZE_KEY: size})
            self.environment = env
            return dict(env)
        except BaseException:
            self.close()
            raise

    def launch(self, client, size, link=None):
        if client not in CLIENTS or size not in SIZES or self.server:
            raise ValueError(tr("Проверь клиент и размер фонового окна."))
        uri = private_server.game_uri(link, client) if link is not None else None
        if not shutil.which("flatpak"):
            raise RuntimeError(tr("Для запуска нужен Flatpak."))
        installed = subprocess.run(["flatpak", "info", CLIENTS[client]], capture_output=True, timeout=5)
        if installed.returncode:
            raise RuntimeError(tr("Выбранный клиент не установлен через Flatpak."))
        running = subprocess.run(["flatpak", "ps", "--columns=application"], capture_output=True, text=True,
                                 timeout=5, check=True)
        if set(running.stdout.splitlines()).intersection(CLIENTS.values()):
            raise RuntimeError(tr("Закрой открытый Nightcap перед запуском фонового окна."))
        args = ["flatpak", "run", *X11_FLAGS]
        args.append("--env=MOCKTAIL_CLIENT_SETTINGS_OVERRIDES_JSON=" + json.dumps(CHAT_TRACE, separators=(",", ":")))
        args.extend(flatpak_args(CLIENTS[client], self.fps))
        args.append(CLIENTS[client])
        if uri:
            args.append(uri)
        env = self.open(client, size)
        try:
            self.player = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                self.player.wait(timeout=1)
            except subprocess.TimeoutExpired:
                if self.running():
                    # The GUI has the host's Xauthority. Use the runner's private
                    # environment to lay out the game before the user joins.
                    try:
                        subprocess.run(launcher_command("--fit-background"), env=env, timeout=10,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    except (OSError, subprocess.TimeoutExpired):
                        pass  # A late window is checked again when arming.
                if self.running():
                    return
            raise RuntimeError(tr("Игра закрылась при запуске фонового окна."))
        except BaseException:
            self.close()
            raise

    def running(self):
        return (self.server is not None and self.server.poll() is None
                and self.player is not None and self.player.poll() is None)

    def close(self):
        try:
            _finish(self.server)
        finally:
            if self.player is not None and self.player.poll() is None:
                try:
                    self.player.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    _finish(self.player)
            self.server = None
            self.player = None
            self.environment = None
            if self.directory:
                self.directory.cleanup()
                self.directory = None
