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

## NLMacro 0.2.1 Stable

[Get the 0.2.1 release](https://github.com/nonezy/NLMacro/releases/tag/v0.2.1) for Linux x86-64. The AppImage includes NLMacro and NL Setup. This version supports **Nightcap only**.

> **Sober support has ended and won’t return.** Some features the macro relies on are unreliable in Sober. Please use Nightcap.

## What’s new in 0.2.1

- **Biome Selector.** During XMAS, enable **Biomes → Winter mode · start from SNOWY**, remove the SNOWY hold and take SNOWY out of the target list. Turn winter mode off after the event. This patch fixes confirmation detection and cooldown timing.
- **Quests.** Delivery checks the item and recipient for II, IV and V. Complete I and III manually. Resonance rechecks the quest number.
- **Auto Heavenly.** A visible Lucky Potion addition to an incomplete Heavenly recipe at Stella now stops the macro before payment.
- **Auras.** The catalog now has 484 entries, including seven new winter auras. We updated rarity estimates for AURORA.

## AppImage for Linux x86-64

Save the [AppImage](https://github.com/nonezy/NLMacro/releases/download/v0.2.1/NLMacro-0.2.1-x86_64.AppImage) and its [SHA-256 checksum](https://github.com/nonezy/NLMacro/releases/download/v0.2.1/NLMacro-0.2.1-x86_64.AppImage.sha256) in the same folder. Close any running copy of NLMacro, then open a terminal in that folder and run the commands as your regular user.

```sh
sha256sum --check NLMacro-0.2.1-x86_64.AppImage.sha256 &&
chmod +x NLMacro-0.2.1-x86_64.AppImage &&
./NLMacro-0.2.1-x86_64.AppImage
```

The desktop interface needs system Python 3.11 or later with PyGObject and either GTK 4 with WebKitGTK 6.0 or GTK 3 with WebKitGTK 4.1. The AppImage bundles the macro’s Python runtime and OCR models. It extracts automatically if FUSE is unavailable.

## Install or update

- **First install** — Choose **Install and open** in NL Setup, or **Run without installing** to try it first. Installation works offline without `sudo`.
- **Upgrading from 0.2.0 or Beta 2–6** — Choose **Update and open**. Your profiles, calibration, scenarios, session history and spending permissions carry over. Review these permissions before starting a session. Versions 0.1.5 and Beta 1 stay installed separately.
- **Rollback** — After a compatible update from 0.2.0, Beta 5 or Beta 6, close all sessions and windows. With the default installation path, run `~/.local/share/nlmacro-016-beta2/nlmacro --setup --rollback`. This restores the previous app and keeps your current data. Early Beta 5 builds may be unable to open branching scenarios.

After installation, launch **NLMacro 0.2.1** from your application menu. To reopen the installer, stop the session and choose **Connection → NL Setup**.

## First session

1. Select **Open Nightcap**, join Sol’s RNG and set the game interface to English.
2. Choose **Profiles → Monitoring** and click **Start**. This preset reads game events without sending keyboard or mouse input.
3. Check **Session** and **Log**, then click **Stop**. Test fishing and selling one at a time. Watch a complete cycle at your usual window size.

With the NLMacro window in focus, press **F1** to start or **F2** to stop.

## Nightcap and desktop environments

NLMacro looks for the Nightcap Flatpak first, then the native `nightcap` or `mocktail` command. **Background play, SOCKS5 proxy support and Auto Rejoin require the Flatpak.**

Leave **Connection → Desktop environment** set to **Auto**. If the game is already running on Wayland, close it and reopen it through NLMacro. Choose **Diagnostics** and switch to the game window to test the connection.

- **X11** uses XTEST for input and Xephyr for background play.
- **Wayland** uses XWayland. The Tk controller needs a working X11 display through `DISPLAY`.
- **Hyprland** uses `hyprctl`, `grim` and `/dev/uinput` by default. To use XWayland instead, select it in the desktop settings and restart Nightcap.

## Device permissions

Run `./NLMacro-0.2.1-x86_64.AppImage --doctor` as your regular user to check device access. X11 and XWayland can use XTEST alone. Native Hyprland input needs write access to `/dev/uinput`. The SOCKS5 proxy also needs read and write access to `/dev/net/tun`.

If a required device is unavailable, see the [device permission setup commands](https://github.com/nonezy/NLMacro/blob/v0.1.5-hotfix/README.en.md#device-permissions).

## Limitations

Check **Session** for enabled features marked **In development**. Try a short supervised run before leaving a scenario overnight.

- Merchant trips, Grail routes and Biome Selector are experimental. ExpChat does not identify the sender, so a copied announcement can trigger a merchant trip.
- Verify your inventory and balance after purchases or crafting. Auto Heavenly can spend **6,250 FP** on 250 Lucky Potions even if the game never crafts a Heavenly Potion.
- A Discord **Stop** reply confirms receipt of the request. Check the session status and stop the macro locally if the connection drops.

## Documentation and source

- [Release notes](RELEASE-021.md), [feature guide](BETA-016.md) and [NL Setup guide](installer/README.md) are in Russian.
- [Source archive and SHA-256](https://github.com/nonezy/NLMacro/releases/tag/v0.2.1) · [AppImage build instructions](packaging/README.md). Use `--release` for the stable build.
- See [NOTICE](NOTICE) for credits and [LICENSE](LICENSE) for the GPL-3.0 license.
- [Archived 0.1.5 hotfix guide](https://github.com/nonezy/NLMacro/blob/v0.1.5-hotfix/README.en.md)
