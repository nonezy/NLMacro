# NLMacro — Nonezyy Linux Macro

[Инструкция на русском](README.md)

NLMacro ports [MMacro 1.2.4](https://github.com/ManasAarohi1/MMacro/tree/df6393c) to Linux. It automates fishing and sales in Sol’s RNG, uses Biome Randomizer and Strange Controller, and can send Discord alerts for biomes, merchants, and successful controller uses.

## AppImage for Linux x86-64

Download `NLMacro-x86_64.AppImage` from [GitHub Releases](https://github.com/nonezy/NLMacro/releases):

```sh
chmod +x NLMacro-x86_64.AppImage
./NLMacro-x86_64.AppImage --appimage-extract-and-run --doctor
./NLMacro-x86_64.AppImage --appimage-extract-and-run
```

Add `--install` to install the AppImage and register it in the application menu for your user. Python, Tkinter, OpenCV, OCR models, and tun2proxy are bundled. The host still needs Nightcap or Sober through Flatpak and write access to `/dev/uinput` for gameplay input. Run `--doctor` to check the available tools and devices. `--appimage-extract-and-run` also works when FUSE is unavailable.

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

## Launch the game and run the macro

- **Open Nightcap** starts the Nightcap Flatpak with merchant diagnostics. Nightcap logs merchant announcements even when the game chat is closed.
- **Open Sober** opens the Roblox private server link saved under **Notifications → Private server**.
- **Nightcap via proxy** and **Sober via proxy** use the entered **SOCKS5 port**. Run a local SOCKS5 proxy on the same computer, with UDP support and no authentication. Close any running copy of the game client before using a proxy launch button.

Enter Sol’s RNG, click **Start**, then switch back to the game window. You can turn off both fishing and controller automation to monitor events without gameplay input.

## Discord notifications

Enter a Discord webhook URL on the **Notifications** tab, enable **Send notifications**, and select the events you want to receive. **Test webhook** checks access without sending a message. The optional private server link is included in alerts for biome starts and merchant arrivals. Controller alerts require a confirmed biome change after use.

**Fallback: read open chat (OCR)** detects merchant announcements from the visible English game chat when the game is in the foreground.

## Terminal commands

| Command | Action |
|---|---|
| `./mmacro check` | Check window capture, input setup, and OCR |
| `./mmacro run` | Start the macro |
| `./mmacro stop` | Stop the macro |
| `./mmacro monitor` | Watch biomes and merchants in client logs |
| `./mmacro nightcap --proxy 2080` | Start Nightcap through local SOCKS5 on port 2080 |
| `./mmacro sober --proxy 2080` | Start Sober through local SOCKS5 on port 2080 |

Use `./mmacro --help` for the other command-line options. The session log is at `${XDG_STATE_HOME:-~/.local/state}/mmacro-linux/mmacro.log`.

The original MMacro and this port use the GPL-3.0 license. See [LICENSE](LICENSE) and [NOTICE](NOTICE). See [packaging/README.md](packaging/README.md) to build the AppImage.
