<h1 align="center"><img src="docs/nl.png" width="34" height="34" alt="" align="absmiddle"> &nbsp;NLMacro</h1>

<p align="center">A Linux macro for Sol’s RNG with automatic fishing, biome alerts and merchant notifications.</p>

<p align="center">
  <a href="https://github.com/nonezy/NLMacro/releases"><img alt="NLMacro AppImage downloads" src="https://raw.githubusercontent.com/nonezy/nonezy/main/downloads.svg"></a>
  <a href="https://github.com/nonezy/NLMacro/releases/latest"><img alt="Stable release" src="https://img.shields.io/github/v/release/nonezy/NLMacro?color=7452ba"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/nonezy/NLMacro?color=3567a6"></a>
</p>

<div align="center">

[Инструкция на русском](README.md) · [Join the NLMacro Discord](https://discord.gg/NHNFegSCQz)

</div>

**NLMacro** is a free, independently developed Linux macro for **Sol’s RNG**. It works with **Sober** and **Nightcap**. Run a fishing session, automate fish sales at Captain Flarg, or use monitor-only mode to get Discord alerts while you play.

## Choose a build

| Build | What you can do |
| --- | --- |
| [Stable · 0.1.4.1](https://github.com/nonezy/NLMacro/releases/latest) | Automate fishing and sales, schedule Biome Randomizer and Strange Controller use, and track biomes and merchants. |
| [Beta · 0.1.5-beta.26](https://github.com/nonezy/NLMacro/blob/beta/BETA.md#english) | Try Quest Board automation, Memory Match, session statistics, and a separate Xwayland window for background play on Wayland. |

**This guide covers the stable build.** Keep the game in the foreground during automation. The beta installs separately, so you can test it without replacing the stable app.

**First run** · Use the English game UI and keyboard layout. If clicks miss, try a 1920×1080 game window at 100% scaling. Run `--doctor` before troubleshooting device permissions.

[Device permissions](#device-permissions) · [Discord notifications](#discord-notifications) · [Terminal commands](#terminal-commands)

## AppImage for Linux x86-64

Download `NLMacro-x86_64.AppImage` from [GitHub Releases](https://github.com/nonezy/NLMacro/releases/latest):

```sh
chmod +x NLMacro-x86_64.AppImage
./NLMacro-x86_64.AppImage --appimage-extract-and-run --doctor
./NLMacro-x86_64.AppImage --appimage-extract-and-run
```

Add `--install` to install the AppImage and register it in the application menu for your user. Python, Tkinter, OpenCV, OCR models, and tun2proxy are bundled. The host still needs Nightcap or Sober through Flatpak and write access to `/dev/uinput` for gameplay input. Run `--doctor` to check available tools and devices. `--appimage-extract-and-run` also works when FUSE is unavailable. See [Device permissions](#device-permissions) for setup commands.

## Device permissions

Open a terminal as your regular user. If `--doctor` reports `OK` for the device you need, skip its setup. Use `sudo` for the system setup commands and launch NLMacro from your regular desktop session.

### Keyboard and mouse — `/dev/uinput`

This device lets NLMacro send key presses and pointer movement. The commands below load the module now and at boot, and give users in the `nlmacro` group access. [Linux kernel documentation](https://docs.kernel.org/input/uinput.html) · [udev rules](https://www.freedesktop.org/software/systemd/man/latest/udev.html)

```sh
sudo modprobe uinput
printf '%s\n' uinput | sudo tee /etc/modules-load.d/nlmacro-uinput.conf
getent group nlmacro >/dev/null || sudo groupadd --system nlmacro
sudo usermod -aG nlmacro "$(id -un)"
printf '%s\n' 'SUBSYSTEM=="misc", KERNEL=="uinput", GROUP="nlmacro", MODE="0660"' \
  | sudo tee /etc/udev/rules.d/99-nlmacro-uinput.rules
sudo udevadm control --reload
sudo udevadm trigger --action=add --subsystem-match=misc --sysname-match=uinput
```

Log out of the desktop and back in to apply the group membership. Check access without `sudo`:

```sh
test -w /dev/uinput && echo "uinput: OK"
```

### SOCKS5 tunnel — `/dev/net/tun`

This setup is only needed for **Nightcap via proxy** or **Sober via proxy**. If the device is missing, load the module and enable it at boot. [Linux TUN/TAP documentation](https://docs.kernel.org/networking/tuntap.html) · [Loading kernel modules at boot](https://www.freedesktop.org/software/systemd/man/latest/modules-load.d.html)

```sh
sudo modprobe tun
printf '%s\n' tun | sudo tee /etc/modules-load.d/nlmacro-tun.conf
test -r /dev/net/tun && test -w /dev/net/tun && echo "TUN: OK"
```

If the device exists and you still do not see `TUN: OK`, grant access to the `nlmacro` group:

```sh
getent group nlmacro >/dev/null || sudo groupadd --system nlmacro
sudo usermod -aG nlmacro "$(id -un)"
printf '%s\n' 'SUBSYSTEM=="misc", KERNEL=="tun", GROUP="nlmacro", MODE="0660"' \
  | sudo tee /etc/udev/rules.d/99-nlmacro-tun.rules
sudo udevadm control --reload
sudo udevadm trigger --action=add --subsystem-match=misc --sysname-match=tun
```

Log out and back in, then run the check again. The tunnel also needs unprivileged user namespaces. Run `unshare --user --map-root-user --net --mount true` without `sudo` to test them. If it reports `Operation not permitted`, consult your distribution’s documentation.

## Run from source and switch to English

You need Sober or Nightcap, write access to `/dev/uinput`, system Python with Tkinter, and either `uv` or Python 3.12 with `venv`. On CachyOS and Arch, system Tkinter requires the `tk` package.

```sh
./setup --desktop
./mmacro
```

In the **Макрос** tab, choose **English** under **Язык / Language**, then reopen NLMacro. The saved language also applies to the command-line tools. Use `NLMACRO_LANG=en ./mmacro` for one run in English.

The **Desktop environment** setting selects the capture and input backend. Hyprland 0.56 or newer requires `grim`. KDE Plasma Wayland and labwc require XWayland. Keep Sol’s RNG in the foreground while automating the game, and use the English in-game language and keyboard layout.

### Window resolutions

Detection works with the Roblox **window size**. NLMacro ships 53 reference sizes, including 1280×720, 1920×1080, 2560×1440, 3840×2160, and 3440×1440. For other sizes, it scales the nearest reference and uses screen recognition to refine positions. A reference size does not mean every gameplay workflow was tested at that size. If detection is unreliable, try a 1920×1080 game window at 100% display scaling and run `./mmacro check`.

### How it works

NLMacro recognizes parts of the game UI from window screenshots and sends mouse and keyboard input through Linux `uinput`. Gameplay input stops when the game loses focus. Biome detection reads `BloxstrapRPC` log entries. In Nightcap, merchant detection reads `ExpChat` entries. Both sources also work in monitor-only sessions.

When fishing or using controllers, NLMacro claims any available reward and closes **Daily Rewards**. If the window covered Flarg’s prompt, NLMacro checks for **Captain Flarg / Talk** again at the pier and presses **E** only after recognizing it. An Anti-AFK-only session skips rewards.

Fishing waits for the panel to return after a cutscene, rechecks **Fish** before clicking and tracks the moving close button on a catch result. Only a message about inventory space triggers a full-bag sale. At Captain Flarg, NLMacro checks the **Sell Confirm** title and the **Sell** button. A partial sale counts the groups sold and preserves the catch counter.

If the **Captain Flarg / Talk** prompt reappears after a failed cast or the fishing panel stays missing past the timeout, NLMacro repeats the route from spawn. The retry preserves the catch count and does not trigger a sale on its own. NLMacro allows up to two route retries before the next confirmed catch.

Each controller attempt clicks **Use** once and waits for a biome change. If the item is on cooldown, the session log shows `item_use_cooldown`. An unconfirmed attempt is retried after five minutes.

## Launch the game and run the macro

- **Open Nightcap** starts the Nightcap Flatpak with [ExpChat diagnostics](#nightcap-with-expchat-diagnostics).
- **Open Sober** opens the Roblox private server link saved under **Notifications → Private server**.
- **Nightcap via proxy** and **Sober via proxy** use the entered **SOCKS5 port**. Run a local SOCKS5 proxy on the same computer, with UDP support and no authentication. Close any running copy of the game client before using a proxy launch button.

Enter Sol’s RNG, click **Start**, then switch back to the game window. Turn off fishing, both controllers and Anti-AFK to monitor events without gameplay input.

### Reconnecting

On a disconnect or automatic teleport, NLMacro pauses input and waits up to two minutes for Roblox to rejoin. Keep the original window in the foreground. NLMacro checks the same client log for an accepted connection and a fresh in-game presence update. Fishing and controllers also require one of these checks.

- With a valid **Private server** link configured in the app, the original JobId confirms a return to the same instance.
- Otherwise, NLMacro expands the player list if needed and checks for a single visible player repeatedly over three seconds. If it sees another player, it skips that instance. **A solo roster cannot prove that the private server is the original one.**

If the log file changes or the wait expires, the session stops. After verification, fishing restarts at spawn with the catch counters intact. Anti-AFK on its own restarts its timer after loading and skips the roster check.

## Discord notifications

Enter a Discord webhook URL on the **Notifications** tab, enable **Send notifications**, and select the events you want to receive. **Test webhook** checks access without sending a message. The optional private server link is included in alerts for biome starts and merchant arrivals. Controller alerts require a confirmed biome change after use.

### Nightcap with ExpChat diagnostics

**Merchant detection is verified only in Nightcap.** `ExpChat` records merchant announcements in the Nightcap log even when the game chat is closed.

1. Close Nightcap if you already started it from the desktop menu.
2. Open NLMacro and click **Open Nightcap**. If you use SOCKS5, click **Nightcap via proxy**. Both buttons enable `ExpChat` for that launch.
3. Join Sol’s RNG. Select the merchants you want under **Notifications**, then click **Start** in NLMacro. Start monitoring before a merchant arrives, since the macro skips earlier events.

To start the Nightcap Flatpak manually, close any running Nightcap window and run this command in a terminal:

```sh
flatpak run \
  --env='MOCKTAIL_CLIENT_SETTINGS_OVERRIDES_JSON={"FStringDebugLuaLogLevel":"trace","FStringDebugLuaLogPattern":"ExpChat/mountClientApp"}' \
  io.github.CoderDayton.nightcap
```

Repeat the command each time you want diagnostics in a manual launch. On KDE Plasma and labwc, use the NLMacro launch buttons for fishing and gameplay input. They also configure XWayland.

When a selected merchant arrives, look for **Merchant arrived** in the NLMacro session log. Enable Discord notifications and configure a webhook if you also want alerts there. For monitoring only, turn off fishing, both controllers and Anti-AFK before clicking **Start**.

In Sober, **Fallback: read open chat (OCR)** is experimental and has not been fully tested in-game. It needs the visible English game chat and the game window in the foreground.

## Terminal commands

On the **Macro** tab, fishing and auto-sell, **Biome Randomizer**, **Strange Controller** and **Anti-AFK** each have their own switch. Turn all four off to monitor biomes and receive configured alerts without game input.

**Anti-AFK** is off by default. Set the jump interval in whole seconds (minimum 1, default 60). While fishing, jumps wait for a safe moment at spawn or before the next cast. Missed intervals do not queue up.

| Command | Action |
|---|---|
| `./mmacro --version` | Print the installed version |
| `./mmacro check` | Check window capture, input setup, and OCR |
| `./mmacro run` | Start the macro |
| `./mmacro run --no-fishing --no-items` | Monitor without game input |
| `./mmacro run --no-biome-randomizer` | Disable Biome Randomizer |
| `./mmacro run --no-strange-controller` | Disable Strange Controller |
| `./mmacro stop` | Stop the macro |
| `./mmacro monitor` | Watch biomes and merchants in client logs |
| `./mmacro nightcap --proxy 2080` | Start Nightcap through local SOCKS5 on port 2080 |
| `./mmacro sober --proxy 2080` | Start Sober through local SOCKS5 on port 2080 |

Use `./mmacro --help` for the other command-line options. The session log is at `${XDG_STATE_HOME:-~/.local/state}/mmacro-linux/mmacro.log`.

## License and credits

NLMacro is distributed under [GPL-3.0](LICENSE). It incorporates automation and recognition code from [MMacro 1.2.4](https://github.com/ManasAarohi1/MMacro/tree/df6393c). See [NOTICE](NOTICE) for contributors, source projects and attribution.

See [packaging/README.md](packaging/README.md) to build the AppImage.
