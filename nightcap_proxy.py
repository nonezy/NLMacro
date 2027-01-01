"""Run a Roblox Flatpak in a Linux namespace backed by a loopback SOCKS5 proxy."""
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time
from localization import tr
from runtime_paths import resource

TUN = "mmacro-tun"
DNS = "8.8.8.8"
PROXY_VARIABLES = ("http_proxy", "https_proxy", "all_proxy", "no_proxy")


def parse_port(value):
    if not re.fullmatch(r"[0-9]{1,5}", value.strip()) or not 1 <= int(value) <= 65535:
        raise ValueError(tr("Укажи порт SOCKS5 от 1 до 65535."))
    return int(value)


def check_udp(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=3) as connection, connection.makefile("rb") as reply:
            connection.sendall(b"\x05\x01\x00")
            if reply.read(2) != b"\x05\x00":
                raise ValueError(tr("Нужен локальный SOCKS5 без авторизации."))
            connection.sendall(b"\x05\x03\x00\x01\x00\x00\x00\x00\x00\x00")
            header = reply.read(4)
            if len(header) != 4 or header[:3] != b"\x05\x00\x00":
                raise ValueError(tr("Локальный SOCKS5 не принимает игровой UDP (UDP ASSOCIATE)."))
            # The association only exists with a full relay address and
            # a non-zero UDP port, even when the status byte was success.
            size = {1: 4, 4: 16}.get(header[3], 0)
            if header[3] == 3:
                size = int.from_bytes(reply.read(1), "big")
            relay = reply.read(size + 2)
            if not size or len(relay) != size + 2 or relay[-2:] == b"\x00\x00":
                raise ValueError(tr("Локальный SOCKS5 не принимает игровой UDP (UDP ASSOCIATE)."))
    except OSError as error:
        raise ValueError(tr("Локальный SOCKS5 на 127.0.0.1:{port} не ответил.", port=port)) from error


def terminate(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def run(port, command, env, *, client="Nightcap"):
    local_binary = resource(".bin/tun2proxy-bin")
    binary = shutil.which("tun2proxy-bin") or (str(local_binary) if local_binary.is_file() else None)
    if binary is None:
        raise ValueError(tr("Для режима SOCKS5 нужен tun2proxy-bin. См. инструкцию в README."))
    check_udp(port)
    # Host loopback HTTP proxies are unreachable inside the isolated network.
    env = {name: value for name, value in env.items() if name.lower() not in PROXY_VARIABLES}
    unset_proxy = [f"--unset-env={name}" for key in PROXY_VARIABLES for name in (key, key.upper())]
    command = [*command[:-1], *unset_proxy, command[-1]]
    tunnel = player = None
    with tempfile.TemporaryDirectory(prefix="mmacro-game-proxy-") as directory:
        pidfile = Path(directory) / "namespace.pid"
        resolv = Path(directory) / "resolv.conf"
        resolv.write_text(f"nameserver {DNS}\n", encoding="ascii")
        resolver_dir = Path(directory) / "resolver"
        resolver_dir.mkdir()
        for name in ("resolv.conf", "stub-resolv.conf"):
            (resolver_dir / name).write_bytes(resolv.read_bytes())
        try:
            tunnel = subprocess.Popen(
                [binary, "--unshare", "--tun", TUN, "--dns", "virtual", "--udp-timeout", "60",
                 "--unshare-pidfile", str(pidfile), "--proxy", f"socks5://127.0.0.1:{port}"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
            )
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline and tunnel.poll() is None:
                try:
                    pid = int(pidfile.read_text())
                except (FileNotFoundError, ValueError):
                    time.sleep(0.1)
                    continue
                namespace = ["nsenter", "--preserve-credentials", "--user", "--net", "--mount",
                             "--target", str(pid)]
                probe = subprocess.run(
                    [*namespace, "--", "ip", "link", "show", "dev", TUN],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2, env=env,
                )
                if probe.returncode == 0:
                    break
                time.sleep(0.1)
            else:
                raise ValueError(tr("Не удалось создать виртуальную сеть для {client}.", client=client))

            monitor = Path(env.get("XDG_RUNTIME_DIR") or "/run/user/invalid") / ".flatpak-helper/monitor/resolv.conf"
            commands = [
                ["ip", "link", "set", "lo", "up"],
                ["ip", "link", "set", TUN, "up"],
                ["ip", "addr", "replace", "10.77.0.2/24", "dev", TUN],
                ["ip", "route", "replace", "default", "dev", TUN],
            ]
            # Flatpak can expose systemd-resolved's Unix socket, bypassing the tunnel.
            if Path("/run/systemd/resolve").is_dir():
                commands.append(["mount", "--bind", str(resolver_dir), "/run/systemd/resolve"])
            commands.append(["mount", "--bind", str(resolv), "/etc/resolv.conf"])
            if monitor.is_file():
                commands.append(["mount", "--bind", str(resolv), str(monitor)])
            for arguments in commands:
                subprocess.run([*namespace, "--keep-caps", "--", *arguments], check=True, timeout=3, env=env)

            # Flatpak may use its session helper's resolver instead of /etc/resolv.conf.
            check = subprocess.run(
                [*namespace, "--", "flatpak", "run", "--share=network", "--command=cat", command[-1], "/etc/resolv.conf"],
                check=True, timeout=8, capture_output=True, text=True, env=env,
            )
            if f"nameserver {DNS}" not in check.stdout.splitlines():
                raise ValueError(tr("Не удалось направить DNS внутри {client} через SOCKS5.", client=client))
            if tunnel.poll() is not None:
                raise ValueError(tr("Туннель SOCKS5 завершился до запуска {client}.", client=client))
            player = subprocess.Popen(
                [*namespace, "--", *command], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, env=env,
            )
            print(tr("{client} запущен через SOCKS5 на порту {port}.", client=client, port=port), flush=True)
            while player.poll() is None:
                if tunnel.poll() is not None:
                    raise ValueError(tr("Туннель SOCKS5 закрыт. Прокси-сеанс {client} завершён.", client=client))
                time.sleep(0.4)
            if player.returncode:
                raise ValueError(tr("{client} завершился с ошибкой. Проверь прокси и журнал {client}.", client=client))
            return 0
        finally:
            terminate(player)
            terminate(tunnel)
