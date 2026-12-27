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

## [NLMacro 0.1.5-hotfix](https://github.com/nonezy/NLMacro/releases/tag/v0.1.5-hotfix)

This stable update fixes fishing and inventory detection at **2496×1664**, adds a new desktop interface and lets you [set the speed of six actions separately](#pc-speed). Your existing settings and profiles stay in place.

## AppImage for Linux x86-64

Save [NLMacro-0.1.5-hotfix-x86_64.AppImage](https://github.com/nonezy/NLMacro/releases/download/v0.1.5-hotfix/NLMacro-0.1.5-hotfix-x86_64.AppImage) and its [SHA-256](https://github.com/nonezy/NLMacro/releases/download/v0.1.5-hotfix/NLMacro-0.1.5-hotfix-x86_64.AppImage.sha256) file in the same folder. Open a terminal there to verify and run the AppImage.

```sh
sha256sum -c NLMacro-0.1.5-hotfix-x86_64.AppImage.sha256 &&
chmod +x NLMacro-0.1.5-hotfix-x86_64.AppImage &&
./NLMacro-0.1.5-hotfix-x86_64.AppImage --appimage-extract-and-run gui
```

To add NLMacro to your application menu, run `./NLMacro-0.1.5-hotfix-x86_64.AppImage --appimage-extract-and-run --install`. Use `--doctor` in place of `--install` to check the bundled components, host tools and devices. The AppImage includes Python, Tkinter, OpenCV, OCR models and tun2proxy. The `--appimage-extract-and-run` option works without FUSE.

Install Nightcap or Sober separately through Flatpak. Foreground input requires write access to `/dev/uinput`. See [Device permissions](#device-permissions) for setup commands.

### Desktop interface

The new window shows the current session, schedule and recent events under **Session**. Open **Macro** to configure actions or **Connection** to choose a client, desktop environment and keyboard layout.

The AppImage includes the Tk controller. The new window uses the system’s `/usr/bin/python3` with PyGObject and either GTK 4 with WebKitGTK 6.0 or GTK 3 with WebKit2 4.1. If these components are unavailable, NLMacro opens the classic Tk window automatically. To use Tk for one launch, run `NLMACRO_UI=tk ./NLMacro-0.1.5-hotfix-x86_64.AppImage --appimage-extract-and-run gui`.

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

This setup is only needed to launch Nightcap or Sober through SOCKS5. If the device is missing, load the module and enable it at boot. [Linux TUN/TAP documentation](https://docs.kernel.org/networking/tuntap.html) · [Loading kernel modules at boot](https://www.freedesktop.org/software/systemd/man/latest/modules-load.d.html)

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

You need Sober or Nightcap, write access to `/dev/uinput` for foreground control, system Python with Tkinter, and either `uv` or Python 3.12 with `venv`. On CachyOS and Arch, system Tkinter requires the `tk` package.

```sh
./setup --desktop
./mmacro
```

Select **English** in the language menu. In the classic Tk window, choose **Макрос → Язык / Language → English** and reopen NLMacro. The saved language also applies to the command-line tools. Use `NLMACRO_LANG=en ./mmacro` for one run in English.

Under **Connection** (or **Macro** in Tk), **Desktop environment** selects the capture and input backend. Hyprland 0.56 or newer requires `grim`. KDE Plasma Wayland and labwc require XWayland. Use English in-game and an English keyboard layout. Keep Sol’s RNG focused unless you use [background mode](#background-mode).

### Window resolutions

NLMacro uses the **Roblox window size**. It ships 53 reference sizes, including 1280×720, 1920×1080, 2560×1440, 3840×2160 and 3440×1440. For other sizes it scales a nearby reference and refines the controls using the image.

At **2496×1664**, NLMacro automatically uses separate measurements for the fishing panel, bite indicator, reeling bars and result window. It checks the title and close button on both **Fish Caught!** and **Fishing Failed** and checks the target again after moving the pointer. The inventory icon sits below **Quests**. The update applies when the game window itself is 2496×1664, regardless of the monitor’s resolution.

Coverage varies by window size and action. If detection is unreliable, try a 1920×1080 game window at 100% display scaling and run `./mmacro check`.

### PC speed

Set **Connection → PC speed** to adjust pointer movement and menu delays. In the classic Tk window, the slider is under **Macro**. Start at the default 1.0× and try 0.8× if menus lag.

Open **Macro → Action speeds** to set separate values for equipping and removing auras, Memory Match, Quest Board checks, fishing, selling at Captain Flarg and biome controllers. Each action defaults to **Use PC speed**. Choose a value from **0.5× to 2.0×** in 0.1 steps to override it. For example, set selling to 0.8× if the shop loads slowly and leave the other five actions at the general speed.

Save the settings before the next session. Speeds are shared across profiles. Route durations, Anti-AFK intervals and visit schedules stay the same. A minimum wait gives buttons time to appear even at 2.0×.

To override the general speed for one run, use `./mmacro run --profile "Evening" --pc-speed 0.8`. Actions with their own speed keep it.

### Background mode

On Wayland, run Nightcap or Sober inside its own window and use other apps at the same time. Install the client via Flatpak. The host needs Xwayland with XTEST. This mode connects directly without SOCKS5.

1. Close any running Sober or Nightcap. Under **Connection**, choose the client, turn on **Play in a separate window** and select **Window size**. In Tk, open **Background**. With a specific resolution such as **2496×1664**, the game fills the window from the top left. The window may be smaller to fit the available area. **Auto** keeps the game's size and position if the entire game is visible.
2. To pass a direct Sol’s RNG link with `privateServerLinkCode` from **Notifications**, check the box. NLMacro can also pass a Share Server link to Sober. The client handles the link.
   With a Share Server link in Nightcap, leave the box unchecked. Open Sol’s RNG, choose **Servers → Your private servers → Join**, wait for the game to load and click **Play** in-game.
3. Click **Open Nightcap** or **Open Sober**. Check that Sol’s RNG has loaded on the right server and click **Start**. In Tk, use **Open game**, then **Done** and **Start**. The macro stays in the background game while you use other windows.
4. **Stop** ends the macro session and leaves the game open. To quit, click **Close game**. In Tk, this button is under **BG**. Closing Xwayland or NLMacro also exits this client.

NLMacro verifies the private Xwayland process and uses XTEST inside it. Background mode works without `/dev/uinput` permissions. The app’s **Diagnostics** show the active display. The `--doctor` command still checks permissions for foreground control.

Keep the game window open. Minimizing it can pause rendering. On Hyprland the launcher tries to float its own window. If it stays tiled, float it before starting the macro. Restart the macro if the game changes size.

### How it works

In foreground mode, NLMacro recognizes parts of the game UI from window screenshots and sends mouse and keyboard input through Linux `uinput`. Gameplay input stops when the game loses focus. Biome detection reads `BloxstrapRPC` log entries. In Nightcap, merchant detection reads `ExpChat` entries. Both sources also work in monitor-only sessions.

Before a board visit, when fishing or when using controllers, NLMacro claims any available reward and closes **Daily Rewards**. If the window covered Flarg’s prompt, NLMacro checks for **Captain Flarg / Talk** again at the pier and presses **E** only to sell fish. Otherwise, it uses the prompt as a waypoint and continues to the water. An Anti-AFK-only session skips rewards.

Fishing waits for the panel to return after a cutscene, rechecks **Fish** before clicking and tracks the moving close button on a catch result. Only a message about inventory space triggers a full-bag sale. At Captain Flarg, NLMacro checks the **Sell Confirm** title and the **Sell** button. A partial sale counts the groups sold and preserves the catch counter.

After closing Collection, the macro zooms out before walking to the water, the quest board or Memory Match. This can reduce obstruction from aura effects.

If the **Captain Flarg / Talk** prompt reappears after a failed cast or the fishing panel stays missing past the timeout, NLMacro repeats the route from spawn. The retry preserves the catch count and does not trigger a sale on its own. NLMacro allows up to two route retries before the next confirmed catch.

Each controller attempt clicks **Use** once and waits for a biome change. If the item is on cooldown, the session log shows `item_use_cooldown`. An unconfirmed attempt is retried after five minutes.

## Launch the game and run the macro

- **Open Nightcap** starts the Nightcap Flatpak with [ExpChat diagnostics](#nightcap-with-expchat-diagnostics).
- **Open Sober** opens the Roblox private server link saved under **Notifications → Private server**.
- For a proxy connection, pick a client under **Connection**, turn off **Play in a separate window**, enable **Use SOCKS5** and enter the **SOCKS5 port**. In Tk, use **Nightcap via proxy** or **Sober via proxy**. Run a local SOCKS5 proxy on the same computer, with UDP support and no authentication. Close any running copy of the game client before using a proxy launch button.

Enter Sol’s RNG, click **Start**, then switch back to the game window. Turn off fishing, both controllers, both Quest Board actions, Memory Match and Anti-AFK to monitor events without gameplay input.

### Reconnecting

On a disconnect or automatic teleport, NLMacro pauses input and waits up to two minutes for Roblox to rejoin. In foreground mode, keep the original window focused. NLMacro checks the same client log for an accepted connection and a fresh in-game presence update. Fishing, quests, Memory Match and controllers also require one of these checks.

- With a valid **Private server** link configured in the app, the original JobId confirms a return to the same instance.
- Otherwise, NLMacro expands the player list if needed and checks for a single visible player repeatedly over three seconds. If it sees another player, it skips that instance. **A solo roster cannot prove that the private server is the original one.**

If the log file changes or the wait expires, the session stops. After verification, fishing restarts at spawn with the catch counters intact. Anti-AFK on its own restarts its timer after loading and skips the roster check.

## Discord notifications

On the **Notifications** tab, enable **Send to Discord** and enter one or two distinct webhook URLs. Click **Check** next to each URL to verify access without posting a message. Choose your events, save the settings and restart the macro session. Clear a field to remove that destination.

Both webhooks receive the selected events independently. **Webhook 1** includes the optional private server link when a biome starts or a merchant arrives. **Webhook 2** receives the same events without the link, even when the first field is empty. Controller alerts require a confirmed biome change after use.

Open **Game events and reports** to choose notifications for quest acceptance and rewards, Memory Match results, or successful rejoins. Enable **Session summary on stop** to receive a final report. For optional progress updates, select 15, 30, 60 or 120 minutes. Each report covers the whole current session. All these options are off by default.

These new messages only include confirmed events, known quest names and numeric totals. Both webhooks receive them without the server link. Reports work with local recording off. Turn on recording to include FP earned. Forcing the process to quit can prevent the final report from reaching Discord.

Settings are stored in `desktop.json` in `${XDG_CONFIG_HOME:-$HOME/.config}/mmacro-linux`. Keep this file private because it contains your webhook URLs and server link.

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

When a selected merchant arrives, look for **Merchant arrived** in the NLMacro session log. Enable Discord notifications and configure a webhook if you also want alerts there. For monitoring only, turn off fishing, both controllers, both Quest Board actions, Memory Match and Anti-AFK before clicking **Start**.

In Sober, **Fallback: read open chat (OCR)** is experimental and has not been fully tested in-game. It needs the visible English game chat and the game window in the foreground.

## Session

Select **Session** before starting. The panel shows the current action and occupied slots as of the last successful board check. The timer at the top tracks time since start. Below, you can see time in the current biome, the last five known biomes and catches per hour including travel time.

Countdowns show scheduled visits to the Quest Board, Memory Match and controller checks. **Queued** means the timer is up. The macro may need to finish a cast or wait out a protected biome first. A reward badge can bring the board visit forward. A dash means the timer has not started yet or the feature is off.

If the catch result was unreadable, it counts as an **Unconfirmed catch**. Lost and confirmed catches have separate totals. Only confirmed catches advance the sale counter. A full bag still triggers a sale at any point.

This panel works even with local recording off. FP readings require recording. Values stay visible after stopping until you start a new session. In foreground mode, keep the game focused.

## Statistics

Open **Statistics → Custom dates**, fill in both **YYYY-MM-DD** fields, then press Enter or **Refresh**. Both local dates are inclusive. Use the same date twice for a single day. For sessions that cross midnight, the report includes only time and events inside the selected range.

In **Biomes**, choose **Most frequent first**, **Least frequent first** or **Not seen**. The last view lists known biomes without sightings during the selected period. It stays empty when there are no recorded sessions.

```sh
./mmacro stats --from 2026-12-01 --to 2026-12-14 --biomes least
./mmacro stats --period month --biomes missing
```

For each sale at Flarg, the macro compares the shop's fish points (FP) with the bottom-left game counter. Both must match twice in a row before and after the sale. **Earned at Flarg, FP** totals verified gains only. Hidden, rounded or conflicting values count under **Sales with unknown FP**. A missing reading never triggers a repeat sale. Turning off statistics also skips the points check.

Open **Statistics** to see the last session, last hour, today, last 7 or 30 days, or all time. Today starts at local midnight. Day ranges count back from the current time. Click **Refresh** to read the latest values. In foreground mode, keep the game focused.

Totals include catches, failed catches, fish groups sold, board checks, quests accepted, rewards claimed, Memory Match games and pairs, successful controller uses, rejoins and merchant sightings. Catch rate appears after one minute and includes the full run time. The **Biomes** tab counts sightings, including the first known biome of each session, and shows the five most recent biomes with the newest on the left.

Recording is on by default for `run` and sessions started from the app. The local database at `${XDG_STATE_HOME:-$HOME/.local/state}/mmacro-linux/stats.sqlite3` stores timestamps, counters and known biome and merchant names. It excludes chat text, server links, profile names and webhooks. Uncheck the box at the bottom to disable recording for future sessions across all profiles. Existing records stay available.

Use `./mmacro stats --period today` or specify `last`, `hour`, `week`, `month` or `all`. Add `--no-stats` to skip recording for a single `run`. The `stats` and `monitor` commands do not start a new recorded session.

## Profiles

Under **Profiles**, choose a quick preset or click **Create profile**, enter a name and click **Save**. In Tk, the name field is already visible. To recall a saved profile, select it and click **Load**. Review the form and click **Save settings** or **Start** to apply it. Profile controls are disabled during a session.

| Preset | Enabled actions |
|---|---|
| Monitor | Event monitoring only |
| Anti-AFK | Jump at the chosen interval |
| Fishing | Fishing, your sale rules and Anti-AFK |
| Quests | Accept selected quest types and enable Anti-AFK |
| Memory Match | Check the timer, play available games and enable Anti-AFK |

Quick presets disable both controllers and automatic quest reward collection. They preserve quest types, VIP route, biome protection and limits. Save your own combination to keep reward collection on. You can save up to 30 profiles with names up to 30 characters in `profiles.json` next to `desktop.json`. Language, desktop mode, webhooks, server link, proxy and notification settings stay shared.

Run `./mmacro run --profile "Evening"` with your own profile name. The command uses gameplay settings only and sends no Discord messages. You can add overrides such as `--no-items` or `--sell-limit 2`.

## Biome protection

Under **Biomes**, select where **Biome Randomizer** and **Strange Controller** should wait. For example, select Starfall to keep it until it ends naturally. No extra biomes are selected by default. Rare biomes such as Lost Forest and Glitched, as well as unknown names, are always protected.

If a protected biome starts before **Use**, the macro closes Inventory and keeps the item ready. When the biome changes, it checks again. If a successful use triggers a protected biome, the cooldown still counts. Fishing, quests and Memory Match continue.

Repeat the command-line option for each biome, for example `./mmacro run --hold-biome starfall --hold-biome sand-storm`. Use `--no-items` to disable both controllers entirely.

## Fish sales

Enable fishing under **Macro** and check the following settings.

- **Connection → Keyboard layout** (**Macro** in Tk). If the search box shows `Biome Randomiyer`, select **QWERTZ** and save. The default is QWERTY. This only affects foreground item searches. Use `--keyboard-layout QWERTZ` for one run.
- **Unequip aura once per session** is on by default. The macro tries once when preparing to fish, including across respawns and reconnects. Uncheck it or use `--keep-aura` to skip this step.
- **Sell fish on startup** is on by default. Turn it off to pass Flarg without opening the shop on the first trip.
- **Catches before selling** sets the interval after the first cast. The default is 25. Set it to zero to sell only when the bag is full after that.
- **Fish types per visit** limits each sale to 1–100 types. NLMacro sells the entire stack of each of the first types in the shop. Zero keeps the default of selling all types.

NLMacro checks for an active **Sell All** button before selecting fish. It counts a sale only after the confirmation clears and the shop removes the selected fish's name.

This limit applies to initial and full-bag visits too. Fishing stops if the bag is still full after a confirmed sale. Reconnecting preserves the catch count and any pending sale.

NLMacro checks the bite icon and both bars in a single frame. When reeling by color, it reads both bars together.

## Quest Board

Both switches on the **Quests** tab are off by default. Enable either or both.

- **Automatically accept quests** fills up to three slots. Aura Hunt, Biome Breakthrough and Meditation are preselected. Check **Fishing** here to include fishing quests.
- **Claim rewards for all completed board quests** only presses a lit yellow **Claim Rewards** button. The type filter only applies to new quests.

Select **Clovers** (*A symbol of luck*) and **Jester** (*Finding a person*) independently. In older profiles, both checkboxes inherit the previous combined setting. Use `--quest-board clovers` or `--quest-board jester` from the terminal. The old `--quest-board other` option still selects both.

Auto-accept clicks **Dismiss** on new offers from unchecked categories and on excluded titles. Before clicking, NLMacro verifies the title, green **Accept** and red **Dismiss** buttons. It leaves active quests and unknown offers alone and keeps selected offers when all three slots are full. Reward collection alone never dismisses offers.

Click **Exclusions**, choose a category and check the titles to dismiss. For example, enable **Fishing** and exclude **Minnow Rookie**. Numbers after `#` are ignored, while **Delivery IV** and **Delivery V** are distinct. **Reset all** clears exclusions across all categories. Click **Apply**, then save your settings or profile. Add `--skip-quest "Minnow Rookie"` to `run --quest-board fishing` and repeat the option for more titles. Command line exclusions add to any saved in the selected profile.

Check **VIP route** on the **Macro** tab. Use English in-game. In foreground mode, keep the game focused. NLMacro walks from spawn at startup and once an hour. When reward collection is on, a new red dot on Quests also triggers a visit. Incomplete checks retry after 15 minutes. Consider enabling Anti-AFK for long sessions without fishing.

After clicking the arrow, NLMacro waits for the quest title to change. If the same card stays visible, it checks the card and retries the arrow once. A full board check requires a return to the first card.

A board visit waits for the current cast to end. Fishing resumes with the previous catch count. Acceptance requires a green **Accept** button followed by **Claim Rewards** on the same quest. After clicking **Dismiss**, NLMacro waits for a different card. If the change cannot be verified, it stops the visit without repeating the click. It spends no items on quests and never switches servers to complete them.

## Memory Match

On the **Macro** tab, enable **Memory Match every 12 hours** and check the VIP route setting. It defaults to off. Keep the game in English. At startup NLMacro walks to the stand. If the game is on cooldown, it reads the remaining time, closes the window and checks again a minute after the timer expires.

When available, the macro presses **Start Memory Match**. Each pair attempt uses one of ten in-game chances. NLMacro remembers revealed cards, compares their artwork, tint and quantity, and logs confirmed matches. In foreground mode, keep the game focused until the round ends.

If you stop with chances left, finish the round by hand before restarting. Leaving the game forfeits the remaining chances. If the results already show **Close**, NLMacro closes the board on restart and checks the cooldown. The previous round stays out of the new session’s statistics.

## Diagnostics

Save your desktop mode. Click **Diagnostics** in NLMacro and switch to the game within five seconds. Return to NLMacro to view the result. **Copy report** copies only the check result to your clipboard. You choose where to share it.

The report lists the version, desktop mode, access to `/dev/uinput`, game client and window size. **In game** shows the active client’s Player log. **Monitoring** shows the newest available log, including wrapper logs. These sources can differ.

Log age is in seconds. **Biome RPC**, **Join** and **Merchant** count biome updates, Sol’s RNG joins and merchant announcements in the last 2 MiB of each log. Only complete lines up to 64 KiB count. Early events may fall outside this sample. The same event can appear in both logs.

Run `./mmacro diagnostics --wait 5` for the same report. Omit `--wait` for an immediate check. Diagnostics takes no screenshots, sends no input and omits chat text, file paths, links, window titles and server identifiers.

## Terminal commands

On the **Macro** tab, fishing and auto-sell, **Biome Randomizer**, **Strange Controller**, **Memory Match** and **Anti-AFK** each have their own switch. Turn them and both actions on the **Quests** tab off to monitor biomes and receive configured alerts without game input.

**Anti-AFK** is off by default. Set the jump interval in whole seconds (minimum 1, default 60). While fishing, jumps wait for a safe moment at spawn or before the next cast. Missed intervals do not queue up.

| Command | Action |
|---|---|
| `./mmacro --version` | Print the installed version |
| `./mmacro diagnostics` | Report the active client and log counts |
| `./mmacro check` | Check window capture, input setup, and OCR |
| `./mmacro run` | Start the macro |
| `./mmacro run --no-initial-sale --sell-every 10 --sell-limit 2` | Skip the initial sale and sell up to two fish types after ten catches or when full |
| `./mmacro run --no-fishing --no-items --memory-match` | Visit Memory Match and play if available |
| `./mmacro run --no-fishing --no-items --quest-board fishing meditation --claim-quests` | Accept fishing and meditation quests and collect completed rewards |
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
